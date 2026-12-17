// Bootstrap's tooltips, as a plain title attribute never shows on touch
document.addEventListener("DOMContentLoaded", () => {
    for (const element of document.querySelectorAll('[data-bs-toggle="tooltip"]')) {
        new bootstrap.Tooltip(element);
    }
});
