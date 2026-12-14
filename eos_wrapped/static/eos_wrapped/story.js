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
