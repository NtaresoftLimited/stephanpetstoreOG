from datetime import datetime, time, timedelta

import pytz

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, ValidationError


class LucyDashboard(models.AbstractModel):
    _name = "lucy.dashboard"
    _description = "LuCy Dashboard Service"

    def _require_admin(self):
        if not self.env.is_admin() and not self.env.user.has_group("base.group_system"):
            raise AccessError(_("LuCy is restricted to administrators."))

    def _date_range(self, options):
        today = fields.Date.context_today(self)
        start = fields.Date.to_date(options.get("date_start")) if options.get("date_start") else today - timedelta(days=6)
        end = fields.Date.to_date(options.get("date_end")) if options.get("date_end") else today
        if end < start:
            raise ValidationError(_("The end date must be on or after the start date."))
        if (end - start).days > 92:
            raise ValidationError(_("Choose a date range of 93 days or fewer."))
        return start, end

    def _utc_range(self, start, end):
        timezone = pytz.timezone(self.env.user.tz or "UTC")
        start_local = timezone.localize(datetime.combine(start, time.min))
        end_local = timezone.localize(datetime.combine(end + timedelta(days=1), time.min))
        return (
            start_local.astimezone(pytz.UTC).replace(tzinfo=None),
            end_local.astimezone(pytz.UTC).replace(tzinfo=None),
        )

    @api.model
    def get_dashboard_data(self, options=None):
        self._require_admin()
        options = options or {}
        start, end = self._date_range(options)
        utc_start, utc_end = self._utc_range(start, end)

        sky = self.env["sale.order"].sudo().get_sky_dashboard_data({
            "date_start": start.isoformat(),
            "date_end": end.isoformat(),
            "config_id": int(options.get("config_id") or 0),
        })

        website_domain = [
            ("date_order", ">=", utc_start),
            ("date_order", "<", utc_end),
            "|",
            ("website_id", "!=", False),
            ("lucy_order_channel", "=", "nextjs"),
        ]
        website_orders = self.env["sale.order"].sudo().search(website_domain, order="date_order desc, id desc")
        website_days = {}
        cursor = start
        while cursor <= end:
            website_days[cursor.isoformat()] = {
                "date": cursor.isoformat(),
                "label": cursor.strftime("%a %d"),
                "orders": 0,
                "revenue": 0.0,
            }
            cursor += timedelta(days=1)
        for order in website_orders:
            local_day = fields.Datetime.context_timestamp(self, order.date_order).date().isoformat()
            if local_day in website_days:
                website_days[local_day]["orders"] += 1
                if order.state in ("sale", "done"):
                    website_days[local_day]["revenue"] += order.amount_total
        active_website_orders = website_orders.filtered(lambda order: order.state != "cancel")
        website_revenue = sum(
            active_website_orders.filtered(lambda order: order.state in ("sale", "done")).mapped("amount_total")
        )
        def is_paid(order):
            posted_invoices = order.invoice_ids.filtered(lambda invoice: invoice.state == "posted")
            return bool(posted_invoices) and all(
                invoice.payment_state in ("in_payment", "paid") for invoice in posted_invoices
            )

        website_paid = website_orders.filtered(is_paid)
        website_delivered = website_orders.filtered(
            lambda order: order.picking_ids and all(picking.state == "done" for picking in order.picking_ids)
        )
        website_processing = website_orders.filtered(
            lambda order: order.state in ("sale", "done")
            and order not in website_delivered
            and (
                not order.picking_ids
                or any(picking.state not in ("done", "cancel") for picking in order.picking_ids)
            )
        )

        website_grooming_domain = [
            ("appointment_date", ">=", utc_start),
            ("appointment_date", "<", utc_end),
            ("booking_source", "in", ("odoo_website", "nextjs", "portal")),
        ]
        website_grooming = self.env["grooming.appointment"].sudo().search(
            website_grooming_domain, order="appointment_date desc, id desc"
        )

        Product = self.env["product.product"].sudo()
        product_domain = [("active", "=", True)]
        if "is_storable" in Product._fields:
            product_domain.append(("is_storable", "=", True))
        out_of_stock = Product.search_count(product_domain + [("qty_available", "<=", 0)])
        storable_products = Product.search_count(product_domain)
        low_stock = min(int(sky.get("low_stock", 0)), storable_products)
        low_only = max(low_stock - out_of_stock, 0)
        healthy_stock = max(storable_products - low_stock, 0)
        inventory_value = 0.0
        if "stock.valuation.layer" in self.env:
            valuation = self.env["stock.valuation.layer"].sudo()._read_group(
                [("company_id", "=", self.env.company.id)], [], ["value:sum"]
            )
            inventory_value = (valuation[0][0] or 0.0) if valuation else 0.0

        all_period_grooming = self.env["grooming.appointment"].sudo().search([
            ("appointment_date", ">=", utc_start),
            ("appointment_date", "<", utc_end),
            ("state", "=", "completed"),
            ("appt_payment_status", "=", "paid"),
        ])
        standalone_grooming = all_period_grooming.filtered(
            lambda appointment: not appointment.pos_order_id and not appointment.sale_order_id
        )
        standalone_grooming_revenue = sum(standalone_grooming.mapped("total_price"))
        consolidated_revenue = sky["weekly"]["net_sales"] + website_revenue + standalone_grooming_revenue

        # Catalog intelligence uses the same canonical category trees consumed
        # by the Next.js storefront. It is read-only and never rewrites products.
        Category = self.env["product.category"].sudo()
        Template = self.env["product.template"].sudo()
        all_categories = Category.search([])
        roots_by_name = {
            (category.name or "").strip().upper(): category
            for category in all_categories.filtered(lambda category: not category.parent_id)
        }
        catalog_definitions = [
            ("dogs", "Dogs", "🐶", "DOGS"),
            ("cats", "Cats", "🐱", "CATS"),
            ("birds", "Birds", "🐦", "BIRDS"),
            ("small_animals", "Small Animals", "🐰", "SMALL ANIMALS"),
        ]
        catalog_groups = []
        for key, label, icon, root_name in catalog_definitions:
            root = roots_by_name.get(root_name)
            category_ids = Category.search([("id", "child_of", root.id)]).ids if root else []
            template_domain = [
                ("active", "=", True),
                ("sale_ok", "=", True),
                ("categ_id", "in", category_ids or [0]),
            ]
            templates = Template.search(template_domain)
            template_ids = templates.ids
            variants = templates.mapped("product_variant_ids")
            variant_ids = variants.ids
            pos_lines = self.env["pos.order.line"].sudo().search([
                ("order_id.date_order", ">=", utc_start),
                ("order_id.date_order", "<", utc_end),
                ("order_id.state", "in", ("paid", "done", "invoiced")),
                ("product_id", "in", variant_ids or [0]),
            ])
            website_lines = website_orders.mapped("order_line").filtered(
                lambda line: line.product_id.product_tmpl_id.id in template_ids
                and line.order_id.state in ("sale", "done")
            )
            product_sales = {}
            for line in pos_lines:
                template_id = line.product_id.product_tmpl_id.id
                values = product_sales.setdefault(template_id, {"units": 0.0, "revenue": 0.0})
                values["units"] += line.qty
                values["revenue"] += line.price_subtotal_incl
            for line in website_lines:
                template_id = line.product_id.product_tmpl_id.id
                values = product_sales.setdefault(template_id, {"units": 0.0, "revenue": 0.0})
                values["units"] += line.product_uom_qty
                values["revenue"] += line.price_total

            stock_units = sum(variants.mapped("qty_available"))
            out_count = Template.search_count(template_domain + [("qty_available", "<=", 0)])
            low_count = Template.search_count(template_domain + [
                ("qty_available", ">", 0), ("qty_available", "<=", 5)
            ])
            healthy_count = max(len(templates) - low_count - out_count, 0)
            published_field = "website_published" if "website_published" in Template._fields else "is_published"
            published_count = Template.search_count(
                template_domain + [(published_field, "=", True)]
            ) if published_field in Template._fields else 0
            with_images = Template.search_count(template_domain + [("image_128", "!=", False)])
            missing_images = len(templates) - with_images
            zero_price = Template.search_count(template_domain + [("list_price", "<=", 0)])
            missing_description = Template.search_count(template_domain + [
                ("description_sale", "=", False), ("description", "=", False)
            ])
            top_products = sorted(
                templates,
                key=lambda product: product_sales.get(product.id, {}).get("revenue", 0.0),
                reverse=True,
            )[:6]
            catalog_groups.append({
                "key": key,
                "name": label,
                "icon": icon,
                "root_category_id": root.id if root else 0,
                "category_ids": category_ids,
                "products": len(templates),
                "published": published_count,
                "with_images": with_images,
                "missing_images": missing_images,
                "zero_price": zero_price,
                "missing_description": missing_description,
                "stock_units": stock_units,
                "healthy": healthy_count,
                "low_stock": low_count,
                "out_of_stock": out_count,
                "inventory_value": sum(
                    max(product.qty_available, 0.0) * product.standard_price for product in templates
                ),
                "pos_revenue": sum(pos_lines.mapped("price_subtotal_incl")),
                "website_revenue": sum(website_lines.mapped("price_total")),
                "units_sold": sum(pos_lines.mapped("qty")) + sum(website_lines.mapped("product_uom_qty")),
                "top_products": [{
                    "id": product.id,
                    "name": product.display_name,
                    "price": product.list_price,
                    "stock": product.qty_available,
                    "units": product_sales.get(product.id, {}).get("units", 0.0),
                    "revenue": product_sales.get(product.id, {}).get("revenue", 0.0),
                    "image": f"/web/image/product.template/{product.id}/image_128",
                } for product in top_products],
            })

        return {
            "date_start": start.isoformat(),
            "date_end": end.isoformat(),
            "utc_start": fields.Datetime.to_string(utc_start),
            "utc_end": fields.Datetime.to_string(utc_end),
            "currency": self.env.company.currency_id.symbol or self.env.company.currency_id.name,
            "sky": sky,
            "overview": {
                "consolidated_revenue": consolidated_revenue,
                "standalone_grooming_revenue": standalone_grooming_revenue,
                "channels": [
                    {"name": "Point of Sale", "value": sky["weekly"]["net_sales"], "color": "#4e2a15"},
                    {"name": "Website", "value": website_revenue, "color": "#c77e35"},
                    {"name": "Grooming", "value": standalone_grooming_revenue, "color": "#8da17e"},
                ],
            },
            "website": {
                "orders": len(website_orders),
                "revenue": website_revenue,
                "average_order": website_revenue / len(active_website_orders) if active_website_orders else 0.0,
                "draft": len(website_orders.filtered(lambda order: order.state in ("draft", "sent"))),
                "confirmed": len(website_orders.filtered(lambda order: order.state in ("sale", "done"))),
                "payment_pending": len(website_orders.filtered(
                    lambda order: order.state in ("sale", "done") and order not in website_paid
                )),
                "paid": len(website_paid),
                "processing": len(website_processing),
                "delivered": len(website_delivered),
                "cancelled": len(website_orders.filtered(lambda order: order.state == "cancel")),
                "days": list(website_days.values()),
                "recent": [{
                    "id": order.id,
                    "name": order.name,
                    "customer": order.partner_id.display_name,
                    "date": fields.Datetime.context_timestamp(self, order.date_order).strftime("%d %b %Y, %H:%M"),
                    "state": order.state,
                    "amount": order.amount_total,
                } for order in website_orders[:6]],
            },
            "grooming": {
                "website_bookings": len(website_grooming),
                "pending": len(website_grooming.filtered(lambda appointment: appointment.state == "pending")),
                "confirmed": len(website_grooming.filtered(lambda appointment: appointment.state == "confirmed")),
                "in_progress": len(website_grooming.filtered(
                    lambda appointment: appointment.state in ("checked_in", "in_progress", "halfway")
                )),
                "completed": len(website_grooming.filtered(lambda appointment: appointment.state == "completed")),
                "cancelled": len(website_grooming.filtered(lambda appointment: appointment.state == "cancelled")),
                "recent": [{
                    "id": appointment.id,
                    "reference": appointment.name,
                    "customer": appointment.partner_id.display_name,
                    "pet": appointment.pet_name,
                    "date": fields.Datetime.context_timestamp(self, appointment.appointment_date).strftime("%d %b %Y, %H:%M"),
                    "state": appointment.state,
                } for appointment in website_grooming[:6]],
            },
            "inventory": {
                "active_products": sky.get("products", 0),
                "low_stock": sky.get("low_stock", 0),
                "out_of_stock": out_of_stock,
                "inventory_value": inventory_value,
                "pending_replenishments": sky.get("pending_replenishments", 0),
                "storable_products": storable_products,
                "healthy_stock": healthy_stock,
                "low_only": low_only,
            },
            "catalog": catalog_groups,
            "campaign": self._get_christmas_campaign_data(utc_start, utc_end),
            "ai_enrichment": self._get_ai_enrichment_data(),
        }

    def _get_christmas_campaign_data(self, utc_start, utc_end):
        """Christmas social funnel joined to attributed Odoo website orders."""
        Event = self.env["stephans.human.event"].sudo()
        events = Event.search([
            ("is_internal_user", "=", False),
            ("utm_campaign", "=", "christmas_2026"),
            ("create_date", ">=", fields.Datetime.to_string(utc_start)),
            ("create_date", "<", fields.Datetime.to_string(utc_end)),
        ])
        Order = self.env["sale.order"].sudo()
        orders = Order.search([
            ("date_order", ">=", fields.Datetime.to_string(utc_start)),
            ("date_order", "<", fields.Datetime.to_string(utc_end)),
            "|",
            ("first_utm_campaign", "=", "christmas_2026"),
            ("last_utm_campaign", "=", "christmas_2026"),
        ])
        confirmed = orders.filtered(lambda order: order.state in ("sale", "done"))
        sessions = set(events.mapped("session_key"))
        product_sessions = set(events.filtered(lambda event: bool(event.product_id)).mapped("session_key"))
        add_cart_sessions = set(events.filtered(
            lambda event: event.event_type == "click" and event.cta_target == "add_to_cart"
        ).mapped("session_key"))
        checkout_sessions = set(events.filtered(
            lambda event: event.event_type == "click" and event.cta_target == "checkout"
        ).mapped("session_key"))
        whatsapp_sessions = set(events.filtered(
            lambda event: event.event_type == "click" and event.cta_target == "whatsapp"
        ).mapped("session_key"))

        def category_key(value):
            value = (value or "").lower()
            if "small" in value:
                return "Small Animals"
            if "cat" in value:
                return "Cats"
            if "dog" in value:
                return "Dogs"
            return "Campaign Hub"

        sources = {}
        session_source = {}
        for event in events.sorted(key=lambda row: (row.create_date, row.id)):
            source = (event.utm_source or "direct").lower()
            session_source[event.session_key] = source
        for session, source in session_source.items():
            sources.setdefault(source, {"source": source.title(), "sessions": 0, "orders": 0, "revenue": 0.0})
            sources[source]["sessions"] += 1
        for order in confirmed:
            source = (order.last_utm_source or order.first_utm_source or "direct").lower()
            sources.setdefault(source, {"source": source.title(), "sessions": 0, "orders": 0, "revenue": 0.0})
            sources[source]["orders"] += 1
            sources[source]["revenue"] += order.amount_total

        categories = {}
        for session in sessions:
            session_events = events.filtered(lambda event: event.session_key == session)
            label = category_key(session_events[-1].utm_content if session_events else "")
            categories.setdefault(label, {"category": label, "sessions": 0, "orders": 0, "revenue": 0.0})
            categories[label]["sessions"] += 1
        for order in confirmed:
            label = category_key(order.last_utm_content or order.first_utm_content)
            categories.setdefault(label, {"category": label, "sessions": 0, "orders": 0, "revenue": 0.0})
            categories[label]["orders"] += 1
            categories[label]["revenue"] += order.amount_total

        revenue = sum(confirmed.mapped("amount_total"))
        return {
            "campaign": "christmas_2026",
            "sessions": len(sessions),
            "product_view_sessions": len(product_sessions),
            "add_to_cart_sessions": len(add_cart_sessions),
            "checkout_sessions": len(checkout_sessions),
            "whatsapp_sessions": len(whatsapp_sessions),
            "orders": len(confirmed),
            "all_attributed_orders": len(orders),
            "revenue": revenue,
            "average_order": revenue / len(confirmed) if confirmed else 0.0,
            "conversion_rate": round((len(confirmed) / len(sessions)) * 100, 2) if sessions else 0.0,
            "sources": sorted(sources.values(), key=lambda row: (-row["revenue"], -row["sessions"])),
            "categories": sorted(categories.values(), key=lambda row: (-row["revenue"], -row["sessions"])),
            "links": {
                "website": "https://www.stephanspetstore.co.tz/christmas",
                "instagram": "https://instagram.com/stephans_ps",
                "facebook": "https://facebook.com/stephanspetstore",
            },
        }

    def _get_ai_enrichment_data(self):
        ir_config = self.env["ir.config_parameter"].sudo()
        ai_provider = ir_config.get_param("stephans_product_ai_enrich.ai_provider") or "gemini"
        gemini_model = ir_config.get_param("stephans_product_ai_enrich.gemini_model") or "gemini-3.5-flash"
        openai_model = ir_config.get_param("stephans_product_ai_enrich.openai_model") or "gpt-4o-mini"
        active_model = gemini_model if ai_provider == "gemini" else openai_model

        cron = self.env["ir.cron"].sudo().search([
            "|",
            ("name", "ilike", "enrich"),
            ("code", "ilike", "cron_auto_enrich_products"),
        ], limit=1)

        nextcall_str = "Scheduled"
        if cron and cron.nextcall:
            try:
                nextcall_str = fields.Datetime.context_timestamp(self, cron.nextcall).strftime("%H:%M, %d %b")
            except Exception:
                nextcall_str = fields.Datetime.to_string(cron.nextcall)

        cron_info = {
            "active": cron.active if cron else False,
            "nextcall": nextcall_str,
            "interval": f"{cron.interval_number} {cron.interval_type}" if cron else "30 minutes",
            "provider": "Google Gemini" if ai_provider == "gemini" else "OpenAI",
            "model": active_model,
        }

        # Track Tier 1 Flagship Brands
        track_brands = [
            {"key": "bioline", "label": "Bioline", "tier": "Tier 1 Flagship"},
            {"key": "summit", "label": "Summit 10", "tier": "Tier 1 Flagship"},
            {"key": "tropidog", "label": "TropiDog", "tier": "Tier 1 Flagship"},
            {"key": "tropicat", "label": "TropiCat", "tier": "Tier 1 Flagship"},
        ]

        enrichment_rows = []
        total_flagship_prods = 0
        total_flagship_enriched = 0
        total_flagship_pending = 0

        for b in track_brands:
            prods = self.env["product.template"].sudo().search([
                ("active", "=", True),
                ("name", "ilike", b["key"]),
            ])
            total = len(prods)
            enriched = len(prods.filtered(lambda p: getattr(p, "x_ai_enriched", False)))
            pending = total - enriched
            total_flagship_prods += total
            total_flagship_enriched += enriched
            total_flagship_pending += pending

            if total == 0:
                advice = "No products loaded in catalog yet."
                status_color = "secondary"
            elif pending == 0:
                advice = "100% Complete. Rich specs and feeding guides generated."
                status_color = "success"
            elif enriched > 0:
                advice = f"Processing. Active auto-enrich batch running via {cron_info['provider']}."
                status_color = "primary"
            else:
                advice = f"Queued for processing. Scheduled at {cron_info['nextcall']}."
                status_color = "warning"

            enrichment_rows.append({
                "brand": b["label"],
                "key": b["key"],
                "tier": b["tier"],
                "total": total,
                "enriched": enriched,
                "pending": pending,
                "pct": round((enriched / total * 100)) if total else 0,
                "advice": advice,
                "status_color": status_color,
            })

        # Tier 2 Remaining Catalog Products
        all_prods = self.env["product.template"].sudo().search([("active", "=", True)])
        other_prods = all_prods.filtered(
            lambda p: not any(b["key"] in (p.name or "").lower() for b in track_brands)
        )
        other_total = len(other_prods)
        other_enriched = len(other_prods.filtered(lambda p: getattr(p, "x_ai_enriched", False)))
        other_pending = other_total - other_enriched

        enrichment_rows.append({
            "brand": "Other Brands & Essentials",
            "key": "others",
            "tier": "Tier 2 Standard",
            "total": other_total,
            "enriched": other_enriched,
            "pending": other_pending,
            "pct": round((other_enriched / other_total * 100)) if other_total else 0,
            "advice": "Auto-enriches following Tier 1 completion." if other_pending else "Fully up to date.",
            "status_color": "info" if other_pending else "success",
        })

        grand_total = total_flagship_prods + other_total
        grand_enriched = total_flagship_enriched + other_enriched
        grand_pending = total_flagship_pending + other_pending

        return {
            "cron": cron_info,
            "brands": enrichment_rows,
            "summary": {
                "total": grand_total,
                "enriched": grand_enriched,
                "pending": grand_pending,
                "pct": round((grand_enriched / grand_total * 100)) if grand_total else 0,
            }
        }

    @api.model
    def trigger_ai_enrich_batch(self, limit=10):
        self._require_admin()
        product_template = self.env["product.template"]
        if hasattr(product_template, "cron_auto_enrich_products"):
            product_template.cron_auto_enrich_products(limit=limit)
        return True

    @api.model
    def get_catalog_audit_data(self):
        """Live Catalog, Vet-Medicine & Pricing Audit across published products."""
        self._require_admin()
        Product = self.env["product.template"].sudo()
        pfields = Product._fields
        has_vet_flag = "x_is_vet_medicine" in pfields
        has_brand = "product_brand_id" in pfields or "brand_id" in pfields
        has_ecom_desc = "description_ecommerce" in pfields

        products = Product.search([
            ("active", "=", True),
            ("sale_ok", "=", True),
            ("is_published", "=", True),
        ], order="id desc")

        vet_keywords = ("deworm", "flea", "tick", "milbemax", "bravecto", "nexgard", "drontal", "frontline", "advantix", "medicine", "anthelmint")
        pack_keywords = ("tablet", "chew", "pipette", "pack", "box", "pcs", "ml", "mg", "kg", "g", "l ", "litre", "liter")

        items = []
        healthy_count = 0
        missing_cost_count = 0
        low_margin_count = 0
        vet_safety_count = 0
        listing_gaps_count = 0
        missing_image_count = 0

        for p in products:
            name = (p.name or "").strip()
            name_l = name.lower()
            cat_name = (p.categ_id.complete_name or "").lower() if p.categ_id else ""
            desc_raw = ((getattr(p, "description_ecommerce", "") if has_ecom_desc else "") or p.description_sale or "")
            desc_l = str(desc_raw).lower()

            is_vet_candidate = bool(
                (has_vet_flag and getattr(p, "x_is_vet_medicine", False))
                or any(k in name_l or k in cat_name for k in vet_keywords)
            )

            issues = []
            severity = 0  # higher = more urgent

            # 1. Vet-Medicine & Safety Compliance
            vet_gap = False
            if is_vet_candidate:
                if has_vet_flag and not getattr(p, "x_is_vet_medicine", False):
                    issues.append({"code": "vet_flag", "label": "Missing Vet Flag", "tone": "danger"})
                    vet_gap = True
                if not any(k in name_l for k in pack_keywords):
                    issues.append({"code": "vet_pack", "label": "Verify Pack / Strength", "tone": "danger"})
                    vet_gap = True
                if "veterinar" not in desc_l and "vet " not in desc_l:
                    issues.append({"code": "vet_disclaimer", "label": "No Vet Disclaimer", "tone": "danger"})
                    vet_gap = True
                if vet_gap:
                    vet_safety_count += 1
                    severity += 100

            # 2. Pricing & Margin Readiness
            price = float(p.list_price or 0.0)
            cost = float(p.standard_price or 0.0)
            margin_pct = None
            has_cost_gap = False
            has_margin_gap = False
            if cost <= 0:
                issues.append({"code": "missing_cost", "label": "No Cost Price", "tone": "warning"})
                missing_cost_count += 1
                has_cost_gap = True
                severity += 40
            elif price > 0:
                margin_pct = round(((price - cost) / price) * 100.0, 1)
                if margin_pct < 15.0:
                    issues.append({"code": "low_margin", "label": f"Low Margin ({margin_pct}%)", "tone": "danger"})
                    low_margin_count += 1
                    has_margin_gap = True
                    severity += 60

            # 3. Catalog & SEO Completeness
            has_listing_gap = False
            brand_val = (getattr(p, "product_brand_id", False) or getattr(p, "brand_id", False)) if has_brand else True
            if has_brand and not brand_val:
                issues.append({"code": "missing_brand", "label": "No Brand", "tone": "neutral"})
                has_listing_gap = True
            if "public_categ_ids" in pfields and not p.public_categ_ids:
                issues.append({"code": "missing_public_cat", "label": "No Public Category", "tone": "neutral"})
                has_listing_gap = True
            if not p.barcode:
                issues.append({"code": "missing_barcode", "label": "No Barcode", "tone": "neutral"})
                has_listing_gap = True
            if len(desc_l.strip()) < 40:
                issues.append({"code": "missing_desc", "label": "No eCommerce Desc", "tone": "info"})
                has_listing_gap = True
            if not (p.website_meta_title and p.website_meta_description):
                issues.append({"code": "missing_seo", "label": "No SEO Meta", "tone": "info"})
                has_listing_gap = True
            if has_listing_gap:
                listing_gaps_count += 1
                severity += 10

            # 4. Image Check
            has_img_gap = False
            if not p.image_128:
                issues.append({"code": "missing_image", "label": "No Image", "tone": "danger"})
                missing_image_count += 1
                has_img_gap = True
                severity += 50

            if not issues:
                healthy_count += 1
                continue

            stock = float(p.qty_available or 0.0)
            if stock > 0:
                severity += 15  # Prioritize in-stock items customers can buy now

            items.append({
                "id": p.id,
                "name": name,
                "sku": p.default_code or "",
                "price": price,
                "cost": cost,
                "margin_pct": margin_pct,
                "stock": round(stock, 1),
                "is_vet": is_vet_candidate,
                "vet_gap": vet_gap,
                "has_cost_gap": has_cost_gap,
                "has_margin_gap": has_margin_gap,
                "has_listing_gap": has_listing_gap,
                "has_img_gap": has_img_gap,
                "issues": issues,
                "issue_count": len(issues),
                "severity": severity,
            })

        items.sort(key=lambda r: (-r["severity"], -r["issue_count"], -r["stock"], r["id"]))
        total_pub = len(products)
        return {
            "summary": {
                "total_published": total_pub,
                "healthy_count": healthy_count,
                "health_pct": round((healthy_count / total_pub) * 100) if total_pub else 100,
                "flagged_count": len(items),
                "missing_cost_count": missing_cost_count,
                "low_margin_count": low_margin_count,
                "vet_safety_count": vet_safety_count,
                "listing_gaps_count": listing_gaps_count,
                "missing_image_count": missing_image_count,
            },
            "items": items[:250],
        }

    @api.model
    def get_human_traffic_data(self, options=None):
        """Return JS-verified human traffic, searched products, countries, and CTA clicks.

        Excludes non-JS stealth scrapers (which never fire `/stephans/api/track`)
        and internal backend staff (`is_internal_user=True`).
        """
        self._require_admin()
        options = options or {}
        start, end = self._date_range(options)
        utc_start, utc_end = self._utc_range(start, end)

        Event = self.env["stephans.human.event"].sudo()
        events = Event.search([
            ("is_internal_user", "=", False),
            ("create_date", ">=", fields.Datetime.to_string(utc_start)),
            ("create_date", "<", fields.Datetime.to_string(utc_end)),
        ])

        odoo_visitors = self.env["website.visitor"].sudo().search_count([
            ("last_connection_datetime", ">=", fields.Datetime.to_string(utc_start)),
            ("last_connection_datetime", "<", fields.Datetime.to_string(utc_end)),
        ])

        all_sessions = set()
        tz_sessions = set()
        mobile_sessions = set()
        pageviews = 0
        search_count = 0
        cta_clicks_total = 0

        country_sessions = {}
        country_views = {}
        country_names = {}
        page_views = {}
        page_sessions = {}
        prod_views = {}
        prod_sessions = {}
        prod_names = {}
        search_counts = {}
        search_tz_counts = {}
        cta_counts = {}
        cta_labels = {}
        ref_counts = {}

        for ev in events:
            sid = ev.session_key or f"e-{ev.id}"
            cc = (ev.country_code or "XX").upper()
            cname = ev.country_name or cc
            all_sessions.add(sid)
            if cc == "TZ":
                tz_sessions.add(sid)
            if ev.device_type == "mobile":
                mobile_sessions.add(sid)

            country_names[cc] = cname
            country_sessions.setdefault(cc, set()).add(sid)

            if ev.event_type in ("pageview", "search"):
                pageviews += 1
                country_views[cc] = country_views.get(cc, 0) + 1
                p = ev.path or "/"
                page_views[p] = page_views.get(p, 0) + 1
                page_sessions.setdefault(p, set()).add(sid)

                ref = ev.referrer_host or "Direct"
                ref_counts[ref] = ref_counts.get(ref, 0) + 1

                if ev.product_id:
                    pid = ev.product_id.id
                    prod_names[pid] = ev.product_id.display_name
                    prod_views[pid] = prod_views.get(pid, 0) + 1
                    prod_sessions.setdefault(pid, set()).add(sid)

            if ev.search_query:
                search_count += 1
                q = ev.search_query.strip().lower()
                search_counts[q] = search_counts.get(q, 0) + 1
                if cc == "TZ":
                    search_tz_counts[q] = search_tz_counts.get(q, 0) + 1

            if ev.event_type == "click" and ev.cta_target:
                cta_clicks_total += 1
                t = ev.cta_target
                cta_counts[t] = cta_counts.get(t, 0) + 1
                if ev.cta_label:
                    cta_labels.setdefault(t, {})
                    cta_labels[t][ev.cta_label] = cta_labels[t].get(ev.cta_label, 0) + 1

        total_sess = len(all_sessions)
        tz_sess = len(tz_sessions)
        mob_sess = len(mobile_sessions)

        countries = [
            {
                "code": cc,
                "name": country_names.get(cc, cc),
                "sessions": len(sids),
                "pageviews": country_views.get(cc, 0),
            }
            for cc, sids in sorted(country_sessions.items(), key=lambda kv: (-len(kv[1]), -country_views.get(kv[0], 0)))[:12]
        ]

        top_pages = [
            {
                "path": p,
                "views": cnt,
                "sessions": len(page_sessions.get(p, set())),
            }
            for p, cnt in sorted(page_views.items(), key=lambda kv: -kv[1])[:15]
        ]

        top_products = [
            {
                "id": pid,
                "name": prod_names.get(pid, f"Product #{pid}"),
                "views": cnt,
                "sessions": len(prod_sessions.get(pid, set())),
            }
            for pid, cnt in sorted(prod_views.items(), key=lambda kv: -kv[1])[:15]
        ]

        top_searches = [
            {
                "query": q,
                "count": cnt,
                "tz_count": search_tz_counts.get(q, 0),
            }
            for q, cnt in sorted(search_counts.items(), key=lambda kv: (-kv[1], -search_tz_counts.get(kv[0], 0)))[:15]
        ]

        cta_pretty = {
            "whatsapp": "WhatsApp",
            "call": "Phone Call",
            "directions": "Store Directions",
            "add_to_cart": "Add to Cart",
            "grooming": "Grooming",
            "ask_sky": "Ask Sky Chat",
            "checkout": "Checkout",
        }
        cta_rows = [
            {
                "key": k,
                "label": cta_pretty.get(k, k.replace("_", " ").title()),
                "clicks": cnt,
                "top_label": max(cta_labels.get(k, {}).items(), key=lambda x: x[1])[0] if cta_labels.get(k) else "",
            }
            for k, cnt in sorted(cta_counts.items(), key=lambda kv: -kv[1])
        ]

        referrers = [
            {"host": host, "count": cnt}
            for host, cnt in sorted(ref_counts.items(), key=lambda kv: -kv[1])[:10]
        ]

        return {
            "date_start": fields.Date.to_string(start),
            "date_end": fields.Date.to_string(end),
            "summary": {
                "unique_sessions": total_sess,
                "pageviews": pageviews,
                "tanzania_sessions": tz_sess,
                "tanzania_pct": round((tz_sess / total_sess) * 100) if total_sess else 0,
                "mobile_pct": round((mob_sess / total_sess) * 100) if total_sess else 0,
                "search_count": search_count,
                "cta_clicks": cta_clicks_total,
                "odoo_visitors": odoo_visitors,
            },
            "countries": countries,
            "top_pages": top_pages,
            "top_products": top_products,
            "top_searches": top_searches,
            "cta_clicks": cta_rows,
            "referrers": referrers,
        }

    @api.model
    def set_christmas_ad_spend(self, amount):
        self._require_admin()
        try:
            spend = max(0.0, float(amount or 0.0))
        except (TypeError, ValueError):
            spend = 0.0
        self.env["ir.config_parameter"].sudo().set_param("stephans.xmas_ad_spend", str(spend))
        return spend

    @staticmethod
    def _classify_creative_format(content):
        c = (content or "").lower()
        if "carousel" in c:
            return "Carousel"
        if "story" in c:
            return "Story"
        if "highlight" in c:
            return "Highlight"
        if "bio" in c:
            return "Profile Bio"
        return "Other"

    @staticmethod
    def _classify_pet_category(path=None, content=None, explicit=None):
        if explicit in ("dogs", "cats", "small-animals"):
            return explicit
        text = f"{path or ''} {content or ''}".lower()
        if "small-animal" in text or "small_animal" in text:
            return "small-animals"
        if "cat" in text:
            return "cats"
        if "dog" in text:
            return "dogs"
        return "other"

    @api.model
    def get_christmas_campaign_data(self, options=None):
        """Christmas 2026 Social Performance panel data (excludes bots & internal staff)."""
        self._require_admin()
        options = options or {}
        start, end = self._date_range(options)
        utc_start, utc_end = self._utc_range(start, end)
        utc_start_str = fields.Datetime.to_string(utc_start)
        utc_end_str = fields.Datetime.to_string(utc_end)

        icp = self.env["ir.config_parameter"].sudo()
        ad_spend = float(icp.get_param("stephans.xmas_ad_spend") or 0.0)
        pixel_id = (icp.get_param("stephans.meta_pixel_id") or "").strip()

        # 1. Human events for Christmas 2026 (bots & internal users excluded)
        Event = self.env["stephans.human.event"].sudo()
        all_events = Event.search([
            ("is_internal_user", "=", False),
            ("create_date", ">=", utc_start_str),
            ("create_date", "<", utc_end_str),
        ])
        xmas_sessions = set()
        for ev in all_events:
            is_xmas = (
                (ev.utm_campaign or "").lower() == "christmas_2026"
                or (ev.path or "").startswith("/christmas")
                or (ev.landing_path or "").startswith("/christmas")
            )
            if is_xmas and ev.session_key:
                xmas_sessions.add(ev.session_key)

        social_click_sessions = set()
        category_sessions = set()
        product_view_sessions = set()
        atc_sessions = set()
        checkout_sessions = set()
        whatsapp_sessions = set()
        product_view_counts = {}
        device_sessions = {"mobile": set(), "desktop": set()}
        cat_sessions = {"dogs": set(), "cats": set(), "small-animals": set()}
        format_sessions = {}
        creative_sessions = {}

        for ev in all_events:
            sid = ev.session_key or f"e-{ev.id}"
            if sid not in xmas_sessions:
                continue
            src = (ev.utm_source or "").lower()
            if src in ("instagram", "facebook") or (ev.utm_campaign or "").lower() == "christmas_2026":
                social_click_sessions.add(sid)
            if ev.event_type == "view_category" or (ev.path or "").startswith("/christmas/"):
                category_sessions.add(sid)
            if ev.event_type == "view_content" or ev.product_id:
                product_view_sessions.add(sid)
                if ev.product_id:
                    pid = ev.product_id.id
                    product_view_counts[pid] = product_view_counts.get(pid, 0) + 1
            if ev.event_type == "add_to_cart" or (ev.event_type == "click" and ev.cta_target == "add_to_cart"):
                atc_sessions.add(sid)
            if ev.event_type == "initiate_checkout" or (ev.event_type == "click" and ev.cta_target == "checkout"):
                checkout_sessions.add(sid)
            if ev.event_type == "click" and ev.cta_target == "whatsapp":
                whatsapp_sessions.add(sid)

            dev = "mobile" if ev.device_type == "mobile" else "desktop"
            device_sessions[dev].add(sid)

            pcat = self._classify_pet_category(ev.path, ev.utm_content, ev.pet_category)
            if pcat in cat_sessions:
                cat_sessions[pcat].add(sid)

            fmt = self._classify_creative_format(ev.utm_content)
            format_sessions.setdefault(fmt, set()).add(sid)

            if ev.utm_content:
                creative_sessions.setdefault(ev.utm_content, set()).add(sid)

        # 2. Odoo Sale Orders attributed to Christmas 2026
        SaleOrder = self.env["sale.order"].sudo()
        orders = SaleOrder.search([
            ("date_order", ">=", utc_start_str),
            ("date_order", "<", utc_end_str),
            ("state", "!=", "cancel"),
            "|", "|",
            ("first_utm_campaign", "=", "christmas_2026"),
            ("last_utm_campaign", "=", "christmas_2026"),
            ("first_landing_path", "ilike", "/christmas"),
        ], order="date_order desc, id desc")

        def is_paid_order(order):
            if order.state not in ("sale", "done"):
                return False
            posted = order.invoice_ids.filtered(lambda inv: inv.state == "posted")
            if posted and all(inv.payment_state in ("in_payment", "paid") for inv in posted):
                return True
            return bool(order.transaction_ids.filtered(lambda tx: tx.state == "done"))

        paid_orders = orders.filtered(is_paid_order)

        # Returning vs new customer check (prior confirmed orders before this order)
        partner_ids = paid_orders.mapped("partner_id").ids
        prior_counts = {}
        if partner_ids:
            for pid in set(partner_ids):
                prior_counts[pid] = SaleOrder.search_count([
                    ("partner_id", "=", pid),
                    ("state", "in", ("sale", "done")),
                    ("date_order", "<", utc_start_str),
                ])

        instagram_rev = 0.0
        facebook_rev = 0.0
        organic_rev = 0.0
        paid_social_rev = 0.0
        total_rev = 0.0
        gross_profit = 0.0
        new_customers = 0
        returning_customers = 0

        by_platform = {}
        by_medium = {}
        by_category = {
            "dogs": {"label": "Dogs", "orders": 0, "revenue": 0.0, "sessions": len(cat_sessions["dogs"])},
            "cats": {"label": "Cats", "orders": 0, "revenue": 0.0, "sessions": len(cat_sessions["cats"])},
            "small-animals": {"label": "Small Animals", "orders": 0, "revenue": 0.0, "sessions": len(cat_sessions["small-animals"])},
        }
        by_format = {}
        by_creative = {}
        by_product = {}
        by_fulfilment = {
            "masaki_collection": {"label": "Masaki Collection", "orders": 0, "revenue": 0.0},
            "mikocheni_collection": {"label": "Mikocheni Collection", "orders": 0, "revenue": 0.0},
            "delivery": {"label": "Delivery", "orders": 0, "revenue": 0.0},
        }

        for order in paid_orders:
            rev = float(order.amount_total or 0.0)
            gp = float(getattr(order, "campaign_gross_profit", 0.0) or 0.0)
            total_rev += rev
            gross_profit += gp

            src = (order.last_utm_source or order.first_utm_source or "direct").lower()
            med = (order.last_utm_medium or order.first_utm_medium or "organic_social").lower()
            content = order.last_utm_content or order.first_utm_content or "untagged"

            if "instagram" in src:
                instagram_rev += rev
                pkey = "Instagram"
            elif "facebook" in src:
                facebook_rev += rev
                pkey = "Facebook"
            else:
                pkey = src.title()

            if "paid" in med:
                paid_social_rev += rev
                mkey = "Paid Social"
            else:
                organic_rev += rev
                mkey = "Organic Social"

            by_platform.setdefault(pkey, {"label": pkey, "orders": 0, "revenue": 0.0})
            by_platform[pkey]["orders"] += 1
            by_platform[pkey]["revenue"] += rev

            by_medium.setdefault(mkey, {"label": mkey, "orders": 0, "revenue": 0.0})
            by_medium[mkey]["orders"] += 1
            by_medium[mkey]["revenue"] += rev

            pcat = self._classify_pet_category(
                order.last_landing_path or order.first_landing_path,
                content,
                getattr(order, "campaign_pet_category", None),
            )
            if pcat in by_category:
                by_category[pcat]["orders"] += 1
                by_category[pcat]["revenue"] += rev

            fmt = self._classify_creative_format(content)
            by_format.setdefault(fmt, {"label": fmt, "orders": 0, "revenue": 0.0, "sessions": len(format_sessions.get(fmt, set()))})
            by_format[fmt]["orders"] += 1
            by_format[fmt]["revenue"] += rev

            by_creative.setdefault(content, {"creative": content, "orders": 0, "revenue": 0.0, "sessions": len(creative_sessions.get(content, set()))})
            by_creative[content]["orders"] += 1
            by_creative[content]["revenue"] += rev

            fchan = getattr(order, "campaign_fulfilment_channel", "delivery") or "delivery"
            if fchan in by_fulfilment:
                by_fulfilment[fchan]["orders"] += 1
                by_fulfilment[fchan]["revenue"] += rev

            if order.partner_id and prior_counts.get(order.partner_id.id, 0) > 0:
                returning_customers += 1
            else:
                new_customers += 1

            for line in order.order_line:
                if getattr(line, "is_delivery", False) or not line.product_id:
                    continue
                tmpl = line.product_id.product_tmpl_id
                row = by_product.setdefault(tmpl.id, {
                    "id": tmpl.id,
                    "name": tmpl.display_name,
                    "qty": 0.0,
                    "revenue": 0.0,
                    "views": product_view_counts.get(tmpl.id, 0),
                })
                row["qty"] += float(line.product_uom_qty or 0.0)
                row["revenue"] += float(line.price_subtotal or 0.0)

        # Ensure format rows include sessions even when 0 orders yet
        for fmt, sids in format_sessions.items():
            by_format.setdefault(fmt, {"label": fmt, "orders": 0, "revenue": 0.0, "sessions": len(sids)})
        for content, sids in creative_sessions.items():
            by_creative.setdefault(content, {"creative": content, "orders": 0, "revenue": 0.0, "sessions": len(sids)})

        order_count = len(paid_orders)
        aov = (total_rev / order_count) if order_count else 0.0
        roas = (paid_social_rev / ad_spend) if ad_spend > 0 else 0.0
        cpp = (ad_spend / order_count) if (ad_spend > 0 and order_count > 0) else 0.0

        # 3. Stock alerts for Christmas products nearing sell-out
        xmas_products = self.env["product.template"].sudo().search([
            ("active", "=", True),
            ("sale_ok", "=", True),
            ("xmas_campaign_eligible", "=", True),
        ], order="qty_available asc", limit=20)
        low_stock_alerts = [
            {
                "id": p.id,
                "name": p.display_name,
                "category": p.xmas_category or "-",
                "qty": int(p.qty_available or 0),
            }
            for p in xmas_products if (p.qty_available or 0) <= 5
        ]

        # 4. Trackable Social Links Matrix (Section 2)
        base_url = "https://www.stephanspetstore.co.tz"
        tracked_links = []
        link_specs = [
            ("Instagram Organic", "Dogs Carousel", "/christmas/dogs", "instagram", "organic_social", "dogs_carousel"),
            ("Instagram Organic", "Cats Carousel", "/christmas/cats", "instagram", "organic_social", "cats_carousel"),
            ("Instagram Organic", "Small Animals Carousel", "/christmas/small-animals", "instagram", "organic_social", "small_animals_carousel"),
            ("Instagram Organic", "Launch Story", "/christmas", "instagram", "organic_social", "launch_story"),
            ("Instagram Organic", "Dogs Story", "/christmas/dogs", "instagram", "organic_social", "dogs_story"),
            ("Instagram Organic", "Cats Story", "/christmas/cats", "instagram", "organic_social", "cats_story"),
            ("Instagram Organic", "Small Animals Story", "/christmas/small-animals", "instagram", "organic_social", "small_animals_story"),
            ("Instagram Organic", "Profile Bio", "/christmas", "instagram", "organic_social", "profile_bio"),
            ("Instagram Organic", "Christmas Highlight", "/christmas", "instagram", "organic_social", "christmas_highlight"),
            ("Facebook Organic", "Dogs Carousel", "/christmas/dogs", "facebook", "organic_social", "dogs_carousel"),
            ("Facebook Organic", "Cats Carousel", "/christmas/cats", "facebook", "organic_social", "cats_carousel"),
            ("Facebook Organic", "Small Animals Carousel", "/christmas/small-animals", "facebook", "organic_social", "small_animals_carousel"),
            ("Instagram Paid", "Dogs Carousel Ad", "/christmas/dogs", "instagram", "paid_social", "dogs_carousel_ad"),
            ("Instagram Paid", "Cats Carousel Ad", "/christmas/cats", "instagram", "paid_social", "cats_carousel_ad"),
            ("Instagram Paid", "Small Animals Carousel Ad", "/christmas/small-animals", "instagram", "paid_social", "small_animals_carousel_ad"),
            ("Facebook Paid", "Dogs Carousel Ad", "/christmas/dogs", "facebook", "paid_social", "dogs_carousel_ad"),
        ]
        for channel, label, path, src, med, content in link_specs:
            tracked_links.append({
                "channel": channel,
                "label": label,
                "url": f"{base_url}{path}?utm_source={src}&utm_medium={med}&utm_campaign=christmas_2026&utm_content={content}",
            })

        return {
            "date_start": fields.Date.to_string(start),
            "date_end": fields.Date.to_string(end),
            "config": {
                "pixel_configured": bool(pixel_id),
                "pixel_id": pixel_id,
                "ad_spend": ad_spend,
            },
            "executive": {
                "instagram_revenue": instagram_rev,
                "facebook_revenue": facebook_rev,
                "organic_revenue": organic_rev,
                "paid_revenue": paid_social_rev,
                "total_revenue": total_rev,
                "gross_profit": gross_profit,
                "orders": order_count,
                "aov": aov,
                "ad_spend": ad_spend,
                "roas": round(roas, 2),
                "cost_per_purchase": cpp,
                "new_customers": new_customers,
                "returning_customers": returning_customers,
                "whatsapp_sessions": len(whatsapp_sessions),
            },
            "funnel": [
                {"stage": "Social link clicks", "measurement": "Visits", "count": len(social_click_sessions)},
                {"stage": "Category-page visitors", "measurement": "Qualified sessions", "count": len(category_sessions)},
                {"stage": "Product viewers", "measurement": "Product interest", "count": len(product_view_sessions)},
                {"stage": "Add-to-cart users", "measurement": "Purchase intent", "count": len(atc_sessions)},
                {"stage": "Checkout starters", "measurement": "Strong intent", "count": len(checkout_sessions)},
                {"stage": "Paid orders", "measurement": "Conversions", "count": order_count},
            ],
            "breakdowns": {
                "categories": list(by_category.values()),
                "formats": sorted(by_format.values(), key=lambda r: (-r["revenue"], -r["sessions"])),
                "platforms": sorted(by_platform.values(), key=lambda r: -r["revenue"]),
                "mediums": sorted(by_medium.values(), key=lambda r: -r["revenue"]),
                "creatives": sorted(by_creative.values(), key=lambda r: (-r["revenue"], -r["sessions"]))[:20],
                "products": sorted(by_product.values(), key=lambda r: (-r["revenue"], -r["views"]))[:20],
                "devices": [
                    {"label": "Mobile", "sessions": len(device_sessions["mobile"])},
                    {"label": "Desktop", "sessions": len(device_sessions["desktop"])},
                ],
                "customers": [
                    {"label": "New Customers", "orders": new_customers},
                    {"label": "Returning Customers", "orders": returning_customers},
                ],
                "fulfilment": list(by_fulfilment.values()),
            },
            "low_stock_alerts": low_stock_alerts,
            "tracked_links": tracked_links,
        }
