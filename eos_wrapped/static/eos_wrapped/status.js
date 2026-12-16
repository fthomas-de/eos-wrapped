// Keeps the progress of a zKillboard run current: fetches the page again and swaps the card in.
document.addEventListener("DOMContentLoaded", () => {
    const timer = setInterval(async () => {
        if (document.hidden) {
            return;
        }
        let page;
        try {
            const response = await fetch(location.href);
            if (!response.ok) {
                return;
            }
            page = new DOMParser().parseFromString(await response.text(), "text/html");
        } catch {
            return; // server not reachable: the next round tries again
        }
        const running = page.getElementById("eos-wrapped-progress");
        // the end of the run changes the other cards too (errors, characters missing)
        const id = running ? "eos-wrapped-zkill" : "eos-wrapped-status";
        const fresh = page.getElementById(id);
        if (fresh) {
            document.getElementById(id).replaceWith(fresh);
        }
        // no card at all: logged out
        if (!running) {
            clearInterval(timer);
        }
    }, 15000); // the position moves once per batch, about once a minute
});
