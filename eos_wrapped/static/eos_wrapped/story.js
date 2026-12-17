// Plays the story on the first visit of a review page, and on every visit with ?story=1; "Play story" replays it.
document.addEventListener("DOMContentLoaded", () => {
    const story = document.getElementById("eos-wrapped-story");
    if (!story) {
        return;
    }
    const slides = bootstrap.Carousel.getOrCreateInstance(story.querySelector(".carousel"));
    // a replay starts at the beginning, not where the last one was skipped
    story.addEventListener("show.bs.modal", () => {
        slides.to(0);
        answer(null);
    });

    // the large number of a slide counts up while the slide moves in
    const still = window.matchMedia("(prefers-reduced-motion: reduce)");
    let finishCount = () => {};
    story.addEventListener("slide.bs.carousel", (event) => {
        finishCount();
        const number = event.relatedTarget.querySelector(".eos-wrapped-story-count");
        // the skill gain can be negative: shown as it is
        if (!number || still.matches || !/^[\d.]+$/.test(number.textContent)) {
            return;
        }
        const text = number.textContent;
        const value = Number(text.replaceAll(".", ""));
        const start = performance.now();
        let frame;
        finishCount = () => {
            cancelAnimationFrame(frame);
            number.textContent = text;
            finishCount = () => {};
        };
        const step = (now) => {
            const progress = Math.max(0, now - start) / 1400;
            if (progress >= 1) {
                finishCount();
                return;
            }
            const shown = Math.round(value * (1 - (1 - progress) ** 3));
            number.textContent = String(shown).replace(/\B(?=(\d{3})+$)/g, ".");
            frame = requestAnimationFrame(step);
        };
        step(start);
    });

    // any choice brings the solution; null clears the quiz for a replay
    const choices = story.querySelectorAll(".eos-wrapped-story-choice");
    const answer = (chosen) => {
        if (!choices.length) {
            return;
        }
        const right = chosen !== null && "right" in chosen.dataset;
        for (const choice of choices) {
            choice.disabled = chosen !== null;
            choice.classList.toggle("eos-wrapped-story-picked-right", chosen !== null && "right" in choice.dataset);
            choice.classList.toggle("eos-wrapped-story-picked-wrong", choice === chosen && !right);
        }
        story.querySelector(".eos-wrapped-story-right").hidden = !right;
        story.querySelector(".eos-wrapped-story-wrong").hidden = chosen === null || right;
        story.querySelector(".eos-wrapped-story-solution").hidden = chosen === null;
        if (chosen) {
            story.focus(); // a disabled button drops the focus, and the arrow keys with it
        }
    };
    for (const choice of choices) {
        choice.addEventListener("click", () => answer(choice));
    }

    // the carousel hears arrow keys only while it has the focus, and the modal keeps it
    story.addEventListener("keydown", (event) => {
        if (event.defaultPrevented) {
            return; // the carousel had the focus and slid already
        }
        if (event.key === "ArrowRight") {
            slides.next();
        } else if (event.key === "ArrowLeft") {
            slides.prev();
        }
    });
    // the carousel ignores the wheel; one touchpad swipe fires dozens of wheel events,
    // so a gesture (events less than 300 ms apart) turns at most one slide
    let gestureEnd = 0;
    let atStart, atEnd, turned;
    story.addEventListener("wheel", (event) => {
        if (event.timeStamp > gestureEnd) {
            // a long slide scrolls first; only a gesture that starts at its edge turns it
            const page = story.querySelector(".carousel-item.active .eos-wrapped-story-slide");
            atStart = page.scrollTop <= 0;
            atEnd = page.scrollTop + page.clientHeight >= page.scrollHeight - 1;
            turned = false;
        }
        gestureEnd = event.timeStamp + 300;
        if (turned) {
            event.preventDefault(); // the rest of the swipe must not scroll the new slide
            return;
        }
        // slides never scroll sideways, so a sideways swipe always turns
        const sideways = Math.abs(event.deltaX) > Math.abs(event.deltaY);
        const delta = sideways ? event.deltaX : event.deltaY;
        if (delta > 0 && (sideways || atEnd)) {
            slides.next();
        } else if (delta < 0 && (sideways || atStart)) {
            slides.prev();
        } else {
            return;
        }
        turned = true;
        event.preventDefault();
    });

    const key = `eos_wrapped_story:${location.pathname}`;
    let play = new URLSearchParams(location.search).get("story") === "1";
    try {
        const firstVisit = !localStorage.getItem(key);
        localStorage.setItem(key, "1");
        play ||= firstVisit;
    } catch {
        // storage blocked (private mode): only the button and ?story=1 play it
    }
    if (play) {
        bootstrap.Modal.getOrCreateInstance(story).show();
    }
});
