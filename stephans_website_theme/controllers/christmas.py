# -*- coding: utf-8 -*-
"""Christmas 2026 campaign hub, pet-category landing pages, and Meta Commerce feed."""

import re
import urllib.parse
from markupsafe import escape

from odoo import http
from odoo.http import request


_VET_MED_RE = re.compile(
    r"\b(bravecto|nexgard|simparica|frontline|advocate|drontal|milbemax|panacur|"
    r"ivermectin|antibiotic|vaccine|anthelmintic|dewormer|deworming|veterinary\s+medicine|"
    r"prescription|antiparasitic|acaricide)\b",
    re.I,
)

CAMPAIGN = {
    "dogs": {
        "name": "Dogs",
        "root": "DOGS",
        "eyebrow": "Christmas for dogs",
        "title": "Christmas gifts selected for dogs",
        "intro": "Festive treats, durable toys and thoughtful essentials selected for dogs—available online and at Masaki and Mikocheni while stocks last.",
        "accent": "burgundy",
        "carousel_tag": "dogs_carousel",
    },
    "cats": {
        "name": "Cats",
        "root": "CATS",
        "eyebrow": "Christmas for cats",
        "title": "Christmas gifts selected for cats",
        "intro": "Purr-worthy treats, enrichment toys and everyday feline care selected for cats—available online and at Masaki and Mikocheni while stocks last.",
        "accent": "green",
        "carousel_tag": "cats_carousel",
    },
    "small-animals": {
        "name": "Small Animals",
        "root": "SMALL ANIMALS",
        "eyebrow": "Christmas for small animals",
        "title": "Christmas gifts for small animals",
        "intro": "Species-appropriate treats, habitats and enrichment selected for rabbits, guinea pigs, birds and small companions.",
        "accent": "gold",
        "carousel_tag": "small_animals_carousel",
    },
}

HOLIDAY_HOURS = [
    {"date": "Wed 9 Dec", "label": "Independence & Republic Day", "hours": "9:00 AM – 6:00 PM", "closed": False},
    {"date": "Thu 24 Dec", "label": "Christmas Eve", "hours": "9:00 AM – 6:00 PM", "closed": False},
    {"date": "Fri 25 – Sun 27 Dec", "label": "Christmas Day, Boxing Day & Sunday", "hours": "Closed", "closed": True},
    {"date": "Thu 31 Dec – Fri 1 Jan", "label": "New Year's Eve & New Year's Day", "hours": "Closed", "closed": True},
]


class StephansChristmasController(http.Controller):

    @staticmethod
    def _is_vet_medicine(product):
        if hasattr(product, "xmas_meta_eligible") and not product.xmas_meta_eligible:
            return True
        text = " ".join(filter(None, [
            product.name,
            product.categ_id.complete_name if product.categ_id else "",
        ]))
        return bool(_VET_MED_RE.search(text))

    @staticmethod
    def _branch_stock_map(tmpl_ids):
        """Return {product_tmpl_id: {'masaki': qty, 'mikocheni': qty, 'total': qty}}."""
        result = {pid: {"masaki": 0.0, "mikocheni": 0.0, "total": 0.0} for pid in tmpl_ids}
        if not tmpl_ids:
            return result
        Warehouse = request.env["stock.warehouse"].sudo()
        warehouses = Warehouse.search([])
        loc_branch = {}
        Location = request.env["stock.location"].sudo()
        for wh in warehouses:
            wname = (wh.name or "").lower()
            branch = "masaki" if "masaki" in wname else ("mikocheni" if "mikocheni" in wname else None)
            if branch and wh.lot_stock_id:
                for loc_id in Location.search([("id", "child_of", wh.lot_stock_id.id)]).ids:
                    loc_branch[loc_id] = branch

        quants = request.env["stock.quant"].sudo().search([
            ("product_tmpl_id", "in", tmpl_ids),
            ("location_id.usage", "=", "internal"),
            ("quantity", ">", 0),
        ])
        for q in quants:
            tid = q.product_tmpl_id.id
            qty = max(0.0, (q.quantity or 0.0) - (q.reserved_quantity or 0.0))
            if qty <= 0:
                continue
            result[tid]["total"] += qty
            branch = loc_branch.get(q.location_id.id)
            if branch:
                result[tid][branch] += qty
        return result

    @classmethod
    def _serialize_products(cls, products, category_key, default_dates):
        tmpl_ids = products.ids
        stock_map = cls._branch_stock_map(tmpl_ids)
        items = []
        for p in products:
            variant = p.product_variant_id
            stock = stock_map.get(p.id, {"masaki": 0.0, "mikocheni": 0.0, "total": 0.0})
            list_price = float(p.list_price or 0.0)
            # xmas_promo_price is a merchandising/planning field. Odoo must remain
            # the price authority, so never advertise it until an equivalent
            # website pricelist rule is active and the cart will honour it.
            promo_price = float(getattr(p, "xmas_promo_price", 0.0) or 0.0)
            has_promo = False
            effective_price = list_price
            discount_pct = 0
            wa_text = urllib.parse.quote(
                f"Hello Stephan's, I'd like to order the Christmas offer: {p.name} ({category_key})."
            )
            masaki_in = stock["masaki"] > 0
            mikocheni_in = stock["mikocheni"] > 0
            if masaki_in and mikocheni_in:
                stock_badge = "In stock: Masaki & Mikocheni"
            elif masaki_in:
                stock_badge = "In stock: Masaki"
            elif mikocheni_in:
                stock_badge = "In stock: Mikocheni"
            elif stock["total"] > 0:
                stock_badge = "In stock online"
            else:
                stock_badge = "Available online"

            items.append({
                "id": p.id,
                "variant_id": variant.id if variant else False,
                "name": p.name or "",
                "url": p.website_url or f"/shop/product/{p.id}",
                "image_url": f"/web/image/product.template/{p.id}/image_512",
                "list_price": list_price,
                "promo_price": promo_price,
                "effective_price": effective_price,
                "has_promo": has_promo,
                "discount_pct": discount_pct,
                "campaign_dates": (getattr(p, "xmas_campaign_dates", None) or default_dates),
                "masaki_in": masaki_in,
                "mikocheni_in": mikocheni_in,
                "total_qty": int(stock["total"]),
                "stock_badge": stock_badge,
                "whatsapp_url": f"https://wa.me/255769324445?text={wa_text}",
                "featured": bool(getattr(p, "xmas_featured", False)),
            })
        return items

    @classmethod
    def _products_for_category(cls, category_key, config, limit=16):
        Product = request.env["product.template"].sudo()
        Category = request.env["product.category"].sudo()
        published_field = "website_published" if "website_published" in Product._fields else "is_published"

        base_domain = [
            ("active", "=", True),
            ("sale_ok", "=", True),
            ("list_price", ">", 0),
        ]
        if published_field in Product._fields:
            base_domain.append((published_field, "=", True))

        # 1. Prefer explicitly curated Christmas 2026 products
        curated = Product.search(
            base_domain + [("xmas_campaign_eligible", "=", True), ("xmas_category", "=", category_key)],
            order="xmas_featured desc, xmas_featured_sequence asc, website_sequence asc, id desc",
            limit=limit,
        )
        if curated:
            products = curated
        else:
            # 2. Fallback to in-stock products in the pet category, excluding vet medicines
            root = Category.search([("parent_id", "=", False), ("name", "=ilike", config["root"])], limit=1)
            category_ids = Category.search([("id", "child_of", root.id)]).ids if root else []
            candidates = Product.search(
                base_domain + [("categ_id", "in", category_ids or [0]), ("qty_available", ">", 0)],
                order="website_sequence asc, id desc",
                limit=limit * 2,
            )
            products = candidates.filtered(lambda p: not cls._is_vet_medicine(p))[:limit]

        default_dates = (
            request.env["ir.config_parameter"].sudo().get_param("stephans.xmas_dates")
            or "1–24 Dec 2026"
        )
        serialized = cls._serialize_products(products, category_key, default_dates)
        featured = [item for item in serialized if item["featured"]][:3]
        if len(featured) < 3:
            used_ids = {item["id"] for item in featured}
            for item in serialized:
                if item["id"] not in used_ids:
                    featured.append(item)
                    used_ids.add(item["id"])
                if len(featured) >= 3:
                    break
        featured_ids = {item["id"] for item in featured}
        additional = [item for item in serialized if item["id"] not in featured_ids]
        return featured, additional, default_dates

    @http.route("/christmas", type="http", auth="public", website=True, sitemap=True)
    def christmas_hub(self, **kwargs):
        default_dates = (
            request.env["ir.config_parameter"].sudo().get_param("stephans.xmas_dates")
            or "1–24 Dec 2026"
        )
        categories = []
        for key, config in CAMPAIGN.items():
            featured, _additional, _dates = self._products_for_category(key, config, limit=3)
            values = dict(config, key=key, url=f"/christmas/{key}", products=featured)
            categories.append(values)
        return request.render("stephans_website_theme.christmas_hub", {
            "categories": categories,
            "campaign_name": "Christmas Gifts for Every Pet",
            "campaign_dates": default_dates,
            "holiday_hours": HOLIDAY_HOURS,
            "additional_title": "Christmas Gifts for Every Pet | Stephan's Pet Store",
            "meta_description": "Shop Christmas gifts for dogs, cats and small animals at Stephan's Pet Store Masaki, Mikocheni and online. Same-day Dar es Salaam delivery before 5 PM.",
        })

    @http.route("/christmas/<string:category>", type="http", auth="public", website=True, sitemap=True)
    def christmas_category(self, category, **kwargs):
        config = CAMPAIGN.get(category)
        if not config:
            return request.not_found()
        featured, additional, default_dates = self._products_for_category(category, config, limit=20)
        return request.render("stephans_website_theme.christmas_category", {
            "category": dict(config, key=category),
            "featured_products": featured,
            "additional_products": additional,
            "all_products": featured + additional,
            "campaign_name": "Christmas Gifts for Every Pet",
            "campaign_dates": default_dates,
            "holiday_hours": HOLIDAY_HOURS,
            "additional_title": f"{config['name']} Christmas Gifts | Stephan's Pet Store",
            "meta_description": config["intro"],
        })

    @http.route("/meta-commerce-feed.xml", type="http", auth="public", website=True, csrf=False)
    def meta_commerce_feed(self, **kwargs):
        """Meta Commerce Manager catalogue feed using product.template IDs and excluding vet meds."""
        base_url = "https://www.stephanspetstore.co.tz"
        Product = request.env["product.template"].sudo()
        published_field = "website_published" if "website_published" in Product._fields else "is_published"
        domain = [
            ("sale_ok", "=", True),
            ("active", "=", True),
            ("list_price", ">", 0),
        ]
        if published_field in Product._fields:
            domain.append((published_field, "=", True))
        products = Product.search(domain, order="id asc", limit=2500)

        items_xml = []
        for p in products:
            if self._is_vet_medicine(p):
                continue
            p_name = escape((p.name or "").strip())
            raw_desc = (p.description_sale or "").strip() or (
                f"Buy {(p.name or '').strip()} at Stephan's Pet Store in Masaki and Mikocheni, Dar es Salaam."
            )
            desc = escape(raw_desc[:4900])
            p_link = f"{base_url}{p.website_url}" if p.website_url else f"{base_url}/shop/product/{p.id}"
            img_link = f"{base_url}/web/image/product.template/{p.id}/image_1024"
            availability = "in_stock" if getattr(p, "qty_available", 0.0) > 0 else "out_of_stock"
            price_str = f"{float(p.list_price or 0.0):.2f} TZS"
            sale_price_tag = ""
            brand = ""
            for brand_field in ("product_brand_id", "brand_id"):
                if brand_field in p._fields and p[brand_field]:
                    brand = p[brand_field].display_name or ""
                    break
            brand = escape(brand or "Stephan's Pet Store")

            items_xml.append(
                f"""    <item>
      <g:id>{p.id}</g:id>
      <g:title>{p_name}</g:title>
      <g:description>{desc}</g:description>
      <g:link>{p_link}</g:link>
      <g:image_link>{img_link}</g:image_link>
      <g:availability>{availability}</g:availability>
      <g:price>{price_str}</g:price>{sale_price_tag}
      <g:brand>{brand}</g:brand>
      <g:condition>new</g:condition>
    </item>"""
            )

        xml_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss xmlns:g="http://base.google.com/ns/1.0" version="2.0">
  <channel>
    <title>Stephan's Pet Store - Meta Commerce Feed</title>
    <link>{base_url}</link>
    <description>Validated Meta Commerce product catalogue for Stephan's Pet Store (excludes veterinary medicines).</description>
{chr(10).join(items_xml)}
  </channel>
</rss>"""
        return request.make_response(
            xml_content,
            headers=[
                ("Content-Type", "application/xml; charset=utf-8"),
                ("Cache-Control", "public, max-age=3600"),
            ],
        )
