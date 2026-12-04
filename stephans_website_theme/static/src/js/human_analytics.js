/**
 * Stephan's Pet Store — JS-Verified Human Analytics Beacon
 *
 * Fires only in real JavaScript-executing browsers (ignoring headless/webdriver
 * bots and HTML-only scrapers) to track genuine pageviews, product views,
 * search queries, and key CTA clicks (WhatsApp, Call, Directions, Cart, Grooming, Ask Sky).
 */
(function () {
    "use strict";

    if (typeof window === "undefined" || typeof document === "undefined") {
        return;
    }
    if (navigator.webdriver) {
        return;
    }
    var path = window.location.pathname || "/";
    if (path.indexOf("/web") === 0 || path.indexOf("/odoo") === 0) {
        return;
    }

    var ENDPOINT = "/stephans/api/track";
    var UTM_KEYS = ["utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term"];

    function getAttribution() {
        var current = {};
        try {
            var params = new URLSearchParams(window.location.search || "");
            UTM_KEYS.forEach(function (key) {
                var value = (params.get(key) || "").trim().slice(0, 120);
                if (value) current[key] = value;
            });
            if (Object.keys(current).length) {
                current.landing_path = (window.location.pathname || "/").slice(0, 255);
                if (!window.localStorage.getItem("sp_utm_first")) {
                    window.localStorage.setItem("sp_utm_first", JSON.stringify(current));
                }
                window.localStorage.setItem("sp_utm_last", JSON.stringify(current));
            }
            var saved = JSON.parse(window.localStorage.getItem("sp_utm_last") || "{}");
            return saved && typeof saved === "object" ? saved : {};
        } catch (_e) {
            return current;
        }
    }

    function getSessionId() {
        try {
            var key = "sp_human_sid";
            var existing = window.sessionStorage.getItem(key);
            if (existing) {
                return existing;
            }
            var sid =
                Date.now().toString(36) +
                "-" +
                Math.random().toString(36).slice(2, 10);
            window.sessionStorage.setItem(key, sid);
            return sid;
        } catch (_e) {
            return "";
        }
    }

    function getDeviceType() {
        return window.innerWidth <= 768 ? "mobile" : "desktop";
    }

    function getSearchQuery() {
        try {
            var params = new URLSearchParams(window.location.search || "");
            var q = (params.get("search") || "").trim();
            return q ? q.slice(0, 120) : "";
        } catch (_e) {
            return "";
        }
    }

    function getProductTemplateId() {
        try {
            var el = document.querySelector(
                'input[name="product_template_id"], [data-product-template-id]'
            );
            if (!el) return null;
            var val = el.value || el.getAttribute("data-product-template-id");
            var parsed = parseInt(val, 10);
            return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
        } catch (_e) {
            return null;
        }
    }

    function sendEvent(payload) {
        if (window.innerWidth === 0 && window.innerHeight === 0) {
            return;
        }
        payload.js_ok = 1;
        payload.wd = navigator.webdriver ? 1 : 0;
        payload.sid = getSessionId();
        payload.device = getDeviceType();
        payload.path = (window.location.pathname || "/").slice(0, 255);
        payload.title = (document.title || "").slice(0, 180);
        payload.ref = (document.referrer || "").slice(0, 500);
        var attribution = getAttribution();
        Object.keys(attribution).forEach(function (key) {
            payload[key] = attribution[key];
        });

        var body = JSON.stringify(payload);
        try {
            if (navigator.sendBeacon) {
                var blob = new Blob([body], { type: "application/json" });
                navigator.sendBeacon(ENDPOINT, blob);
                return;
            }
        } catch (_e) {
            // fallback to fetch
        }
        try {
            window.fetch(ENDPOINT, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: body,
                keepalive: true,
                credentials: "same-origin",
            }).catch(function () {});
        } catch (_e2) {}
    }

    function sendPageview() {
        var q = getSearchQuery();
        var pid = getProductTemplateId();
        var xmasEl = document.querySelector("[data-xmas-category]");
        var petCat = xmasEl ? xmasEl.getAttribute("data-xmas-category") : "";
        if (petCat === "hub") petCat = "";

        sendEvent({
            event_type: q ? "search" : "pageview",
            q: q || undefined,
            product_id: pid || undefined,
            pet_category: petCat || undefined,
        });

        if (xmasEl || path.indexOf("/christmas/") === 0 || path.indexOf("/shop/category") === 0) {
            sendEvent({
                event_type: "view_category",
                pet_category: petCat || undefined,
            });
        }
        if (pid && path.indexOf("/christmas") !== 0) {
            sendEvent({
                event_type: "view_content",
                product_id: pid,
            });
        }
        if (path.indexOf("/shop/checkout") === 0 || path.indexOf("/shop/payment") === 0) {
            sendEvent({ event_type: "initiate_checkout" });
        }
        var purchaseEl = document.getElementById("sp-meta-purchase");
        if (purchaseEl) {
            var oid = parseInt(purchaseEl.getAttribute("data-order-id") || "0", 10);
            if (oid > 0 && !window.sessionStorage.getItem("sp_ha_purchase_" + oid)) {
                window.sessionStorage.setItem("sp_ha_purchase_" + oid, "1");
                sendEvent({ event_type: "purchase", order_id: oid });
            }
        }
    }

    // Fire after short idle delay so non-JS scrapers never trigger and LCP is unaffected
    if (document.readyState === "complete") {
        window.setTimeout(sendPageview, 350);
    } else {
        window.addEventListener(
            "load",
            function () {
                window.setTimeout(sendPageview, 350);
            },
            { once: true }
        );
    }

    // Capture-phase listener for key CTA clicks
    var lastClickTs = 0;
    document.addEventListener(
        "click",
        function (ev) {
            var now = Date.now();
            if (now - lastClickTs < 400) return;
            var target = ev.target && ev.target.closest ? ev.target.closest("a, button") : null;
            if (!target) return;

            var href = (target.getAttribute("href") || "").toLowerCase();
            var id = (target.id || "").toLowerCase();
            var cls = (typeof target.className === "string" ? target.className : "").toLowerCase();
            var label = (target.innerText || target.getAttribute("aria-label") || "").trim().replace(/\s+/g, " ").slice(0, 120);

            var cta = null;
            if (href.indexOf("wa.me") !== -1 || href.indexOf("whatsapp.com") !== -1) {
                cta = "whatsapp";
            } else if (href.indexOf("tel:") === 0) {
                cta = "call";
            } else if (href.indexOf("maps.google") !== -1 || href.indexOf("goo.gl/maps") !== -1 || href.indexOf("maps.app.goo.gl") !== -1) {
                cta = "directions";
            } else if (id === "add_to_cart" || cls.indexOf("js_check_product") !== -1 || cls.indexOf("sp-add-to-cart") !== -1 || target.hasAttribute("data-sp-cart-add")) {
                cta = "add_to_cart";
            } else if (id.indexOf("sky") !== -1 || cls.indexOf("sp-sky") !== -1 || cls.indexOf("lucy-fab") !== -1) {
                cta = "ask_sky";
            } else if (href.indexOf("/grooming") !== -1 || id.indexOf("grooming") !== -1) {
                cta = "grooming";
            } else if (href.indexOf("/shop/checkout") !== -1) {
                cta = "checkout";
            }

            if (cta) {
                lastClickTs = now;
                var cardEl = target.closest("[data-product-template-id]");
                var clickPid = cardEl ? parseInt(cardEl.getAttribute("data-product-template-id") || "0", 10) : 0;
                sendEvent({
                    event_type: "click",
                    cta: cta,
                    label: label,
                    product_id: (clickPid > 0 ? clickPid : getProductTemplateId()) || undefined,
                });
                if (cta === "add_to_cart") {
                    sendEvent({
                        event_type: "add_to_cart",
                        product_id: (clickPid > 0 ? clickPid : getProductTemplateId()) || undefined,
                    });
                } else if (cta === "checkout") {
                    sendEvent({ event_type: "initiate_checkout" });
                }
            } else if (href.indexOf("/web/login/whatsapp") !== -1) {
                sendEvent({ event_type: "complete_registration" });
            }
        },
        true
    );

    document.addEventListener("sp:grooming:booked", function () {
        sendEvent({ event_type: "schedule" });
    });
})();
