// Plays the story on the first visit of a review page; "Play story" replays it.
document.addEventListener("DOMContentLoaded", () => {
    const story = document.getElementById("eos-wrapped-story");
    if (!story) {
        return;
    }
    const slides = bootstrap.Carousel.getOrCreateInstance(story.querySelector(".carousel"));
    // a replay starts at the beginning, not where the last one was skipped
    story.addEventListener("show.bs.modal", () => slides.to(0));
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
    try {
        if (localStorage.getItem(key)) {
            return;
        }
        localStorage.setItem(key, "1");
    } catch {
        // storage blocked (private mode): the button still plays it, nothing starts on its own
        return;
    }
    bootstrap.Modal.getOrCreateInstance(story).show();
});
