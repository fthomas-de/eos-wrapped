// who else was on a kill; Bootstrap's tooltip, as a plain title attribute never shows on touch
document.addEventListener("DOMContentLoaded", () => {
    for (const element of document.querySelectorAll('[data-bs-toggle="tooltip"]')) {
        new bootstrap.Tooltip(element);
    }
});
