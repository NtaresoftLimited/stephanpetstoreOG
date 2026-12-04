/**
 * Stephan's Meta Pixel event bridge.
 * Enabled only when stephans.meta_pixel_id is configured in Odoo Settings.
 */
(function () {
    "use strict";
    if (typeof window === "undefined" || typeof document === "undefined" || navigator.webdriver) return;
    var config = document.getElementById("stephans-meta-config");
    var pixelId = config && (config.getAttribute("data-pixel-id") || "").trim();
    if (!pixelId || !/^\d{5,30}$/.test(pixelId)) return;

    if (!window.fbq) {
        var fbq = function () {
            fbq.callMethod ? fbq.callMethod.apply(fbq, arguments) : fbq.queue.push(arguments);
        };
        fbq.push = fbq;
        fbq.loaded = true;
        fbq.version = "2.0";
        fbq.queue = [];
        window.fbq = fbq;
        var script = document.createElement("script");
        script.async = true;
        script.src = "https://connect.facebook.net/en_US/fbevents.js";
        document.head.appendChild(script);
    }
    window.fbq("init", pixelId);
    window.fbq("track", "PageView");

    function productId(el) {
        var target = el && el.closest ? el.closest("[data-product-template-id]") : null;
        if (target) {
            var attr = (target.getAttribute("data-product-template-id") || "").trim();
            if (/^\d+$/.test(attr)) return attr;
        }
        var input = document.querySelector('input[name="product_template_id"], [data-product-template-id]');
        var raw = input && (input.value || input.getAttribute("data-product-template-id"));
        return raw && /^\d+$/.test(raw) ? raw : null;
    }

    function productPrice(el) {
        if (el && el.getAttribute && el.getAttribute("data-price")) {
            var p = parseFloat(el.getAttribute("data-price"));
            if (Number.isFinite(p)) return p;
        }
        var priceEl = document.querySelector(".oe_price .oe_currency_value, .product_price .oe_currency_value");
        var value = priceEl ? parseFloat((priceEl.textContent || "").replace(/[^0-9.]/g, "")) : 0;
        return Number.isFinite(value) ? value : 0;
    }

    var path = window.location.pathname || "/";

    // 1. ViewCategory on Christmas campaign / shop category pages
    var xmasRoot = document.querySelector("[data-xmas-category]");
    if (xmasRoot || path.indexOf("/christmas") === 0 || path.indexOf("/shop/category") === 0) {
        var catName = (xmasRoot && xmasRoot.getAttribute("data-xmas-category")) || path;
        var rawIds = (xmasRoot && xmasRoot.getAttribute("data-xmas-product-ids")) || "";
        var catIds = rawIds ? rawIds.split(",").filter(Boolean) : [];
        window.fbq("trackCustom", "ViewCategory", {
            content_category: catName,
            content_ids: catIds,
            content_type: "product",
            campaign: path.indexOf("/christmas") === 0 ? "christmas_2026" : undefined,
        });
    }

    // 2. ViewContent on product detail pages
    if (path.indexOf("/christmas") !== 0) {
        var pid = productId(null);
        if (pid) {
            window.fbq("track", "ViewContent", {
                content_ids: [pid],
                content_type: "product",
                value: productPrice(null),
                currency: "TZS",
            });
        }
    }

    // 3. InitiateCheckout when entering checkout
    if (path.indexOf("/shop/checkout") === 0 || path.indexOf("/shop/payment") === 0) {
        window.fbq("track", "InitiateCheckout", { currency: "TZS" });
    }

    // 4. Purchase only once after confirmed & paid order
    var purchase = document.getElementById("sp-meta-purchase");
    if (purchase) {
        var orderId = purchase.getAttribute("data-order-id") || "";
        var dedupeKey = "sp_meta_purchase_" + orderId;
        var alreadyTracked = false;
        try {
            alreadyTracked = Boolean(
                window.localStorage.getItem(dedupeKey) || window.sessionStorage.getItem(dedupeKey)
            );
        } catch (_e) {}
        if (orderId && !alreadyTracked) {
            window.fbq(
                "track",
                "Purchase",
                {
                    value: parseFloat(purchase.getAttribute("data-value") || "0") || 0,
                    currency: purchase.getAttribute("data-currency") || "TZS",
                    content_ids: (purchase.getAttribute("data-content-ids") || "").split(",").filter(Boolean),
                    content_type: "product",
                },
                { eventID: "purchase_" + orderId }
            );
            try {
                window.localStorage.setItem(dedupeKey, "1");
                window.sessionStorage.setItem(dedupeKey, "1");
            } catch (_e2) {}
        }
    }

    // 5. Click-based events: AddToCart, InitiateCheckout, Contact + WhatsAppClick, CompleteRegistration, Schedule
    document.addEventListener(
        "click",
        function (event) {
            var target = event.target && event.target.closest && event.target.closest("a, button");
            if (!target) return;
            var href = (target.getAttribute("href") || "").toLowerCase();
            var cls = typeof target.className === "string" ? target.className.toLowerCase() : "";
            var id = (target.id || "").toLowerCase();

            if (
                id === "add_to_cart" ||
                cls.indexOf("js_check_product") !== -1 ||
                cls.indexOf("sp-add-to-cart") !== -1 ||
                target.hasAttribute("data-sp-cart-add")
            ) {
                var currentId = productId(target);
                window.fbq("track", "AddToCart", {
                    content_ids: currentId ? [currentId] : [],
                    content_type: "product",
                    value: productPrice(target),
                    currency: "TZS",
                });
            } else if (href.indexOf("/shop/checkout") !== -1) {
                window.fbq("track", "InitiateCheckout", { currency: "TZS" });
            } else if (href.indexOf("wa.me") !== -1 || href.indexOf("whatsapp.com") !== -1) {
                window.fbq("track", "Contact", { channel: "whatsapp" });
                window.fbq("trackCustom", "WhatsAppClick", { path: path });
            } else if (href.indexOf("/web/login/whatsapp") !== -1 || cls.indexOf("sp-paw-points-join") !== -1) {
                window.fbq("track", "CompleteRegistration", { program: "paw_points" });
            }
        },
        true
    );

    // 6. Grooming booking confirmation -> Schedule
    document.addEventListener("sp:grooming:booked", function () {
        window.fbq("track", "Schedule", { service: "grooming" });
    });
})();
