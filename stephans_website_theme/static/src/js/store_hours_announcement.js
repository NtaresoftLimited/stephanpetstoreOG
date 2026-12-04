(function () {
    "use strict";

    const STORAGE_KEY = "stephans_holiday_hours_2026_seen_v1";
    const DISMISS_DAYS = 7;
    const SHOW_DELAY_MS = 40000;    // wait 40 seconds before showing
    const SHOW_DURATION_MS = 10000; // stay visible for 10 seconds

    function shouldOpen() {
        if (new URLSearchParams(window.location.search).get("store_hours_preview") === "1") return true;
        try {
            const seenAt = Number(window.localStorage.getItem(STORAGE_KEY) || 0);
            return !seenAt || Date.now() - seenAt > DISMISS_DAYS * 86400000;
        } catch (_error) {
            return true;
        }
    }

    function rememberDismissal() {
        try { window.localStorage.setItem(STORAGE_KEY, String(Date.now())); } catch (_error) { /* noop */ }
    }

    function initializeAnnouncement() {
        const modal = document.getElementById("sp-hours-announcement");
        if (!modal || !shouldOpen()) return;
        const panel = modal.querySelector(".sp-hours-announcement__panel");
        const closeButton = modal.querySelector(".sp-hours-announcement__close");
        const today = modal.querySelector("[data-sp-hours-today]");
        const status = modal.querySelector("[data-sp-hours-status]");
        const localDate = new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Dar_es_Salaam", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
        const specialHours = {
            "2026-12-09": ["Open today", "9:00 AM–6:00 PM"],
            "2026-12-24": ["Open today", "9:00 AM–6:00 PM"],
            "2026-12-25": ["Branches closed today", "Shop online anytime"],
            "2026-12-26": ["Branches closed today", "Shop online anytime"],
            "2026-12-27": ["Branches closed today", "Shop online anytime"],
            "2026-12-31": ["Branches closed today", "Shop online anytime"],
            "2027-01-01": ["Branches closed today", "Shop online anytime"],
            "2027-01-02": ["Normal hours resume today", "Both branches"]
        };
        if (specialHours[localDate]) {
            if (status) status.textContent = specialHours[localDate][0];
            if (today) today.textContent = specialHours[localDate][1];
        }

        function close() {
            rememberDismissal();
            modal.classList.remove("is-open");
            modal.setAttribute("aria-hidden", "true");
            document.documentElement.classList.remove("sp-hours-announcement-lock");
        }

        modal.querySelectorAll("[data-sp-hours-close]").forEach((element) => element.addEventListener("click", close));
        modal.addEventListener("keydown", (event) => {
            if (event.key === "Escape") close();
            if (event.key === "Tab") {
                const focusable = Array.from(panel.querySelectorAll('a[href],button:not([disabled])'));
                if (!focusable.length) return;
                const first = focusable[0];
                const last = focusable[focusable.length - 1];
                if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
                else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
            }
        });

        window.setTimeout(() => {
            // Mark as seen as soon as it appears so it never comes back on other pages/reloads.
            rememberDismissal();
            modal.classList.add("is-open");
            modal.setAttribute("aria-hidden", "false");
            document.documentElement.classList.add("sp-hours-announcement-lock");
            closeButton.focus();
            window.setTimeout(close, SHOW_DURATION_MS);
        }, SHOW_DELAY_MS);
    }

    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", initializeAnnouncement, { once: true });
    else initializeAnnouncement();
})();
