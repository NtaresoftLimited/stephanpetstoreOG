(function () {
    "use strict";

    const PRICES = {
        dog: {
            standard: { small: 60000, medium: 60000, large: 60000 },
            super_premium: { small: 80000, medium: 90000, large: 100000 },
        },
        cat: {
            standard: { kitten: 60000, adult: 70000, senior: 80000 },
            super_premium: { kitten: 80000, adult: 90000, senior: 100000 },
        },
        small_animal: {
            super_premium: { hamster: 100000, junior_rabbit: 100000, adult_rabbit: 150000, guinea_pig: 100000 },
        },
    };

    const BREED_SIZES = {
        dog: [
            ["small", "Small Breeds"], ["medium", "Medium Breeds"], ["large", "Large Breeds"],
        ],
        cat: [
            ["kitten", "Kitten - (2 - 12 Months)"], ["adult", "Adult Cat - (1+ Year)"], ["senior", "Senior Cat - (5+ Years)"],
        ],
        small_animal: [
            ["hamster", "Hamster"], ["junior_rabbit", "Junior Rabbit (0 - 6 months)"],
            ["adult_rabbit", "Adult Rabbit (6 months +)"], ["guinea_pig", "Guinea Pig"],
        ],
    };

    const SERVICES = {
        standard: ["Warm Deep Clean Bath", "Blow Dry", "Ear Care", "Full Coat Brush Out", "Sanitary Trim (Private Area & Belly)"],
        super_premium: ["Warm Deep Clean Bath", "Blow Dry", "Ear Care", "Nail Care", "Dental Care", "De-shedding", "Full Hair Cut or Styling", "Flea & Tick Treatment", "Paw Balm Treatment", "Finishing Touches"],
    };

    const $ = (selector, root) => (root || document).querySelector(selector);
    const $$ = (selector, root) => Array.from((root || document).querySelectorAll(selector));
    const money = (amount) => "TZS " + Number(amount || 0).toLocaleString("en-US");

    function initGrooming(root) {
        if (!root || root.dataset.groomingReady === "true") return;
        root.dataset.groomingReady = "true";

        let prices = PRICES;
        try {
            if (root.dataset.prices) prices = JSON.parse(root.dataset.prices);
        } catch (error) {
            console.warn("Could not read Odoo grooming prices; using safe defaults.", error);
        }
        const detanglingFee = Number(root.dataset.detanglingFee || 30000);

        const tabs = $$(".grooming-tab", root);
        const petType = $("#field-pet-type", root);
        const breed = $("#field-breed-size", root);
        const packageField = $("#field-package", root);
        const form = $("#grooming-form", root);
        const detangling = $("#field-detangling", root);
        const status = $("#grooming-form-status", root);
        const submitButton = $("#btn-submit", root);
        if (!tabs.length || !petType || !breed || !packageField) return;

        const petSelect = $("[data-grooming-pet-select]", root);
        if (petSelect) {
            const trigger = $(".grooming-pet-select__trigger", petSelect);
            const menu = $(".grooming-pet-select__menu", petSelect);
            const valueBox = $(".grooming-pet-select__value", petSelect);
            const options = $$("[role='option']", menu);

            const closePetMenu = (returnFocus) => {
                menu.hidden = true;
                trigger.setAttribute("aria-expanded", "false");
                petSelect.classList.remove("is-open");
                if (returnFocus) trigger.focus();
            };
            const choosePet = (option) => {
                petType.value = option.dataset.value;
                valueBox.querySelector("img").src = option.dataset.icon;
                valueBox.querySelector("span").textContent = option.dataset.label;
                options.forEach((item) => item.setAttribute("aria-selected", item === option ? "true" : "false"));
                closePetMenu(true);
                petType.dispatchEvent(new Event("change", { bubbles: true }));
            };
            const syncPetVisual = () => {
                const option = options.find((item) => item.dataset.value === petType.value);
                if (!option) return;
                valueBox.querySelector("img").src = option.dataset.icon;
                valueBox.querySelector("span").textContent = option.dataset.label;
                options.forEach((item) => item.setAttribute("aria-selected", item === option ? "true" : "false"));
            };

            trigger.addEventListener("click", () => {
                const opening = menu.hidden;
                menu.hidden = !opening;
                trigger.setAttribute("aria-expanded", opening ? "true" : "false");
                petSelect.classList.toggle("is-open", opening);
                if (opening) (options.find((item) => item.getAttribute("aria-selected") === "true") || options[0]).focus();
            });
            options.forEach((option) => option.addEventListener("click", () => choosePet(option)));
            petType.addEventListener("change", syncPetVisual);
            menu.addEventListener("keydown", (event) => {
                const index = options.indexOf(document.activeElement);
                if (event.key === "ArrowDown" || event.key === "ArrowUp") {
                    event.preventDefault();
                    const step = event.key === "ArrowDown" ? 1 : -1;
                    options[(index + step + options.length) % options.length].focus();
                } else if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    if (index >= 0) choosePet(options[index]);
                } else if (event.key === "Escape" || event.key === "Tab") {
                    closePetMenu(event.key === "Escape");
                }
            });
            document.addEventListener("click", (event) => {
                if (!petSelect.contains(event.target)) closePetMenu(false);
            });
        }

        function updateDetails() {
            const pkg = packageField.value;
            const size = breed.value;
            const type = petType.value;
            const included = $("#included-box", root);
            const includedTitle = $("#included-title", root);
            const includedServices = $("#included-services", root);
            const total = $("#total-box", root);

            if (pkg && SERVICES[pkg]) {
                included.style.display = "block";
                includedTitle.textContent = "What's included in your " + (pkg === "standard" ? "Essential" : "Signature") + " Package";
                includedServices.innerHTML = SERVICES[pkg].map((service) =>
                    '<div class="grooming-service-item"><svg class="grooming-check-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"></polyline></svg><span>' + service + "</span></div>"
                ).join("");
            } else if (included) {
                included.style.display = "none";
            }

            const basePrice = prices[type] && prices[type][pkg] && prices[type][pkg][size];
            const pawHint = $("#grooming-paw-points-hint", root);
            const pawHintText = $("#grooming-paw-points-text", root);
            if (basePrice) {
                const detVal = root.querySelector('input[name="detangling_type"]:checked')?.value;
                const detFee = detVal === "intensive" ? 150000 : detVal === "moderate" ? 100000 : 0;
                const price = basePrice + detFee;
                const typeLabel = type === "dog" ? "Dog" : type === "cat" ? "Cat" : "Small Animal";
                const sizeEntry = (BREED_SIZES[type] || []).find((entry) => entry[0] === size);
                $("#total-summary", root).textContent = typeLabel + " • " + (sizeEntry ? sizeEntry[1] : size) + " • " + (pkg === "standard" ? "Essential" : "Signature") + " Package";
                $("#total-amount", root).textContent = money(price);
                total.style.display = "flex";

                if (pawHint && pawHintText) {
                    const estPts = Math.floor(price / 1000);
                    const isAuth = pawHint.dataset.authenticated === "1";
                    pawHint.classList.toggle("is-ok", isAuth);
                    if (isAuth) {
                        pawHintText.innerHTML =
                            "You’ll earn <strong>" + estPts.toLocaleString("en-US") + " Paw Points</strong> when you pay for this grooming visit (100 pts = 5,000 TSh off).";
                    } else {
                        pawHintText.innerHTML =
                            '<a href="/web/login/whatsapp?redirect=%2Fgrooming" data-paw-popup-trigger="1">Log in to earn ' +
                            estPts.toLocaleString("en-US") +
                            " Paw Points</a> on this grooming session (1 point per 1,000 TSh).";
                    }
                    pawHint.style.display = "flex";
                }
            } else {
                if (total) total.style.display = "none";
                if (pawHint) pawHint.style.display = "none";
            }
        }

        window.addEventListener("stephans:paw_points_authenticated", function (ev) {
            const detail = (ev && ev.detail) || {};
            const pawHint = $("#grooming-paw-points-hint", root);
            if (pawHint) pawHint.dataset.authenticated = "1";

            const nameField = $("#field-customer-name", root);
            const phoneField = $("#field-customer-phone", root);
            const emailField = $("#field-customer-email", root);
            if (nameField && !nameField.value && detail.partner_name) nameField.value = detail.partner_name;
            if (phoneField && !phoneField.value && detail.partner_phone) phoneField.value = detail.partner_phone;
            if (emailField && !emailField.value && detail.partner_email) emailField.value = detail.partner_email;

            updateDetails();
        });

        function rebuildOptions(type) {
            breed.replaceChildren(new Option("Breed Size", "", true, true));
            breed.options[0].disabled = true;
            (BREED_SIZES[type] || []).forEach(([value, label]) => breed.add(new Option(label, value)));

            packageField.replaceChildren(new Option("Service Package", "", true, true));
            packageField.options[0].disabled = true;
            if (type !== "small_animal") packageField.add(new Option("Essential", "standard"));
            packageField.add(new Option("Signature", "super_premium"));
            updateDetails();
        }

        function activate(type) {
            if (!prices[type]) return;
            tabs.forEach((tab) => {
                const selected = tab.dataset.tab === type;
                tab.classList.toggle("active", selected);
                tab.setAttribute("aria-selected", String(selected));
                tab.tabIndex = selected ? 0 : -1;
            });

            const grid = $("#packages-grid", root);
            const essential = $("#card-essential", root);
            const signature = $("#card-signature", root);
            const smallAnimal = type === "small_animal";
            grid.classList.toggle("single-col", smallAnimal);
            essential.style.display = smallAnimal ? "none" : "flex";
            signature.style.display = "flex";
            const essentialPrices = Object.values(prices[type]?.standard || {});
            const signaturePrices = Object.values(prices[type]?.super_premium || {});
            $("#price-essential", root).textContent = money(essentialPrices.length ? Math.min(...essentialPrices) : 60000);
            $("#price-signature", root).textContent = money(signaturePrices.length ? Math.min(...signaturePrices) : (smallAnimal ? 100000 : 80000));

            if (petType.value !== type) petType.value = type;
            rebuildOptions(type);
        }

        tabs.forEach((tab, index) => {
            const select = () => activate(tab.dataset.tab);
            tab.addEventListener("click", select);
            tab.addEventListener("pointerenter", (event) => {
                if (event.pointerType === "mouse") select();
            });
            tab.addEventListener("focus", select);
            tab.addEventListener("keydown", (event) => {
                if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
                event.preventDefault();
                const direction = event.key === "ArrowRight" ? 1 : -1;
                tabs[(index + direction + tabs.length) % tabs.length].focus();
            });
        });

        petType.addEventListener("change", () => activate(petType.value));
        breed.addEventListener("change", updateDetails);
        packageField.addEventListener("change", updateDetails);
        detangling?.addEventListener("change", updateDetails);
        root.querySelectorAll('input[name="detangling_type"]').forEach((r) => r.addEventListener("change", updateDetails));

        $$(".grooming-pkg-card", root).forEach((card) => {
            card.tabIndex = 0;
            const choose = () => {
                packageField.value = card.dataset.package;
                updateDetails();
                form.scrollIntoView({ behavior: "smooth", block: "start" });
            };
            card.addEventListener("click", choose);
            card.addEventListener("keydown", (event) => {
                if (event.key === "Enter" || event.key === " ") { event.preventDefault(); choose(); }
            });
        });

        const date = $("#field-date", root);
        const timeField = $("#field-time", root);
        const branchField = $("#field-branch", root);

        const refreshTimeAvailability = async () => {
            if (!date.value) return;
            const selectedDate = new Date(date.value + "T00:00:00");
            const now = new Date();
            const cutoff = new Date(now.getTime() + 15 * 60 * 1000);
            const isToday = selectedDate.toDateString() === now.toDateString();

            // Client-side quick filter for past slots
            Array.from(timeField.options).forEach((option) => {
                if (!option.value) return;
                const [hour, minute] = option.value.split(":").map(Number);
                const slot = new Date(selectedDate);
                slot.setHours(hour, minute, 0, 0);
                option.disabled = selectedDate < new Date(now.getFullYear(), now.getMonth(), now.getDate()) || (isToday && slot < cutoff);
            });

            // Live server-side table scarcity check
            try {
                const b = branchField ? branchField.value : "masaki";
                const p = petType ? petType.value : "dog";
                const s = breed ? breed.value : "medium";
                const pkg = packageField ? packageField.value : "standard";
                const url = `/grooming/slots?date=${encodeURIComponent(date.value)}&branch=${encodeURIComponent(b)}&pet_type=${encodeURIComponent(p)}&pet_category=${encodeURIComponent(s)}&service_key=${encodeURIComponent(pkg)}`;
                const res = await fetch(url, { headers: { "X-Requested-With": "XMLHttpRequest", "Accept": "application/json" } });
                if (res.ok) {
                    const data = await res.json();
                    if (data.ok && Array.isArray(data.slots)) {
                        const slotMap = new Map(data.slots.map(item => [item.value, item]));
                        Array.from(timeField.options).forEach((option) => {
                            if (!option.value) return;
                            const info = slotMap.get(option.value);
                            if (info) {
                                option.textContent = info.label;
                                if (!info.available) {
                                    option.disabled = true;
                                }
                            }
                        });
                    }
                }
            } catch (err) {
                console.warn("Could not fetch live table scarcity:", err);
            }

            if (timeField.selectedOptions[0]?.disabled) timeField.value = "";
        };

        const CLOSED_HOLIDAYS = {
            "2026-12-25": "Christmas Day",
            "2026-12-26": "Boxing Day",
            "2026-12-27": "Sunday",
            "2026-12-31": "New Year's Eve",
            "2027-01-01": "New Year's Day",
        };

        date.addEventListener("change", () => {
            if (date.value && CLOSED_HOLIDAYS[date.value]) {
                window.alert(`Both grooming studios are closed on ${date.value} (${CLOSED_HOLIDAYS[date.value]}). Please select another date.`);
                date.value = "";
                return;
            }
            if (date.value && new Date(date.value + "T12:00:00").getDay() === 0) {
                window.alert("We are closed on Sundays. Please select another day for your pet's grooming.");
                date.value = "";
            }
            refreshTimeAvailability();
        });
        branchField?.addEventListener("change", refreshTimeAvailability);
        petType.addEventListener("change", refreshTimeAvailability);
        breed.addEventListener("change", refreshTimeAvailability);
        packageField.addEventListener("change", refreshTimeAvailability);

        form.addEventListener("submit", async (event) => {
            event.preventDefault();
            if (!form.reportValidity()) return;

            status.classList.remove("is-visible");
            status.textContent = "";
            submitButton.disabled = true;
            submitButton.setAttribute("aria-busy", "true");
            const originalLabel = submitButton.querySelector("span").textContent;
            submitButton.querySelector("span").textContent = "Saving appointment...";

            const type = petType.value;
            const size = breed.value;
            const pkg = packageField.value;
            const sizeEntry = (BREED_SIZES[type] || []).find((entry) => entry[0] === size);
            const typeLabel = type === "dog" ? "Dog" : type === "cat" ? "Cat" : "Small Animal";

            try {
                const response = await fetch("/grooming/book", {
                    method: "POST",
                    body: new FormData(form),
                    headers: { "X-Requested-With": "XMLHttpRequest", "Accept": "application/json" },
                });
                const result = await response.json();
                if (!response.ok || !result.ok) throw new Error(result.error || "The booking could not be saved.");

                const notes = $("#field-notes", root).value.trim();
                const message = [
                    "🐾 *NEW GROOMING BOOKING REQUEST*",
                    "*Odoo Reference:* " + result.reference,
                    "", "*CUSTOMER*",
                    "Name: " + $("#field-customer-name", root).value,
                    "Phone: " + $("#field-customer-phone", root).value,
                    "", "*PET DETAILS*",
                    "Pet: " + $("#field-pet-name", root).value + " (" + typeLabel + ")",
                    "Size / Stage: " + (sizeEntry ? sizeEntry[1] : size),
                    "", "*SERVICE*",
                    "Package: " + (pkg === "standard" ? "Essential" : "Signature"),
                    (() => {
                        const detVal = root.querySelector('input[name="detangling_type"]:checked')?.value;
                        if (detVal === "intensive") return "Detangling: Intensive (+TZS 150,000)";
                        if (detVal === "moderate") return "Detangling: Moderate (+TZS 100,000)";
                        return "Detangling: No";
                    })(),
                    "Date: " + result.date_label,
                    "Time: " + result.time_label,
                    "Total: " + result.total_formatted,
                    notes ? "Notes: " + notes : "",
                ].filter(Boolean).join("\n");
                window.location.href = "https://wa.me/255769324445?text=" + encodeURIComponent(message);
            } catch (error) {
                status.textContent = error.message || "The booking could not be saved. Please try again.";
                status.classList.add("is-visible");
                status.scrollIntoView({ behavior: "smooth", block: "center" });
                submitButton.disabled = false;
                submitButton.removeAttribute("aria-busy");
                submitButton.querySelector("span").textContent = originalLabel;
            }
        });

        activate(petType.value || "dog");
    }

    function boot() {
        $$(".grooming-site").forEach(initGrooming);
    }
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot, { once: true });
    else boot();
    window.addEventListener("pageshow", boot);
})();
