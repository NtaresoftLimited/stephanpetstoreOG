from collections import defaultdict
from datetime import datetime, timedelta
import logging

from odoo import http
from odoo.http import request
from ..models.shared_cache import (
    get_cached,
    set_cached,
    TTL_HOMEPAGE_SECONDS,
)

_logger = logging.getLogger(__name__)


class StephansWebsiteHome(http.Controller):

    def _format_product(self, product):
        category = product.public_categ_ids[:1].name or (
            product.categ_id.name if product.categ_id and product.categ_id.name != "All" else "Pet Essentials"
        )
        cache_key = product.write_date.strftime("%Y%m%d%H%M%S") if product.write_date else product.id
        return {
            "id": product.id,
            "name": product.name or "",
            "category": category,
            "price_formatted": "Tsh {:,.0f}".format(product.list_price),
            "url": product.website_url or "/shop/{}".format(product.id),
            # Serve 480-512px card derivative instead of heavy image_1024
            "image_url": "/web/image/product.template/{}/image_512?unique={}".format(product.id, cache_key),
        }

    def _get_balanced_product_slides(self, env=None, max_slides=4, force_refresh=False):
        """Return last calendar month's best sellers first (strictly in-stock only).

        Current-month sellers only fill slots when last month has fewer eligible products.
        Groups products into 4-product slides for the homepage carousel.
        Uses cross-worker shared RAM cache (/dev/shm) and direct SQL aggregation (< 5ms).
        """
        if env is None:
            try:
                env = request.env
            except Exception:
                env = None

        cache_key = f"best_sellers_slides_{max_slides}"
        if not force_refresh:
            cached_slides = get_cached("homepage_groups", cache_key, env=env)
            if cached_slides:
                return cached_slides

        if env is None:
            return []

        try:
            now = datetime.now()
            first_of_this_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            last_month_start = (first_of_this_month - timedelta(days=1)).replace(day=1)
            target_count = max_slides * 4

            # Single-pass SQL query:
            # 1. Aggregates net POS + eCommerce quantities in separate calendar periods
            # 2. Aggregates on-hand internal stock quantities (qty_available > 0)
            # 3. Verifies presence of product image attachment (image_1920 / image_512 / image_128)
            # 4. Filters active, published, sale_ok, list_price > 0 products
            fast_best_sellers_sql = """
                WITH sales_by_period AS (
                    SELECT
                        tmpl_id,
                        SUM(CASE WHEN sold_at >= %s AND sold_at < %s THEN qty ELSE 0 END) AS last_month_sold,
                        SUM(CASE WHEN sold_at >= %s AND sold_at < %s THEN qty ELSE 0 END) AS current_month_sold
                    FROM (
                        SELECT pp.product_tmpl_id AS tmpl_id, pol.qty AS qty
                             , po.date_order AS sold_at
                        FROM pos_order_line pol
                        JOIN pos_order po ON po.id = pol.order_id
                        JOIN product_product pp ON pp.id = pol.product_id
                        WHERE po.date_order >= %s
                          AND po.state IN ('paid', 'done', 'invoiced')
                        UNION ALL
                        SELECT pp.product_tmpl_id AS tmpl_id, sol.product_uom_qty AS qty
                             , so.date_order AS sold_at
                        FROM sale_order_line sol
                        JOIN sale_order so ON so.id = sol.order_id
                        JOIN product_product pp ON pp.id = sol.product_id
                        WHERE so.date_order >= %s
                          AND so.state IN ('sale', 'done')
                    ) s
                    GROUP BY tmpl_id
                ),
                stock_agg AS (
                    SELECT pp.product_tmpl_id AS tmpl_id, SUM(sq.quantity) AS qty_on_hand
                    FROM stock_quant sq
                    JOIN stock_location sl ON sl.id = sq.location_id
                    JOIN product_product pp ON pp.id = sq.product_id
                    WHERE sl.usage = 'internal'
                    GROUP BY pp.product_tmpl_id
                    HAVING SUM(sq.quantity) > 0
                ),
                img_check AS (
                    SELECT DISTINCT res_id AS tmpl_id
                    FROM ir_attachment
                    WHERE res_model = 'product.template'
                      AND res_field IN ('image_1920', 'image_1024', 'image_512', 'image_128')
                )
                SELECT pt.id
                FROM product_template pt
                JOIN stock_agg st ON st.tmpl_id = pt.id
                JOIN img_check im ON im.tmpl_id = pt.id
                JOIN sales_by_period sa ON sa.tmpl_id = pt.id
                WHERE pt.active = TRUE
                  AND pt.sale_ok = TRUE
                  AND pt.is_published = TRUE
                  AND pt.list_price > 0
                  AND COALESCE(pt.type, 'consu') != 'service'
                  AND (sa.last_month_sold > 0 OR sa.current_month_sold > 0)
                ORDER BY
                    CASE WHEN sa.last_month_sold > 0 THEN 0 ELSE 1 END,
                    sa.last_month_sold DESC,
                    sa.current_month_sold DESC,
                    st.qty_on_hand DESC,
                    pt.id DESC
                LIMIT %s;
            """
            env.cr.execute(
                fast_best_sellers_sql,
                (
                    last_month_start,
                    first_of_this_month,
                    first_of_this_month,
                    now,
                    last_month_start,
                    last_month_start,
                    target_count,
                ),
            )
            top_ids = [row[0] for row in env.cr.fetchall()]

            # Optional dynamic weekly spotlight (auto-expires after stephans.weekly_spotlight_until)
            icp = env["ir.config_parameter"].sudo()
            raw_spotlight = (icp.get_param("stephans.weekly_spotlight_product_ids") or "").strip()
            until_str = (icp.get_param("stephans.weekly_spotlight_until") or "").strip()
            spotlight_active = bool(raw_spotlight)
            if spotlight_active and until_str:
                try:
                    spotlight_active = now.date() <= datetime.strptime(until_str, "%Y-%m-%d").date()
                except ValueError:
                    spotlight_active = False
            if spotlight_active:
                wanted_ids = [int(x) for x in raw_spotlight.split(",") if x.strip().isdigit()]
                if wanted_ids:
                    ProductTemplate = env["product.template"].sudo()
                    valid_spotlight = []
                    for pid in wanted_ids:
                        p = ProductTemplate.browse(pid).exists()
                        if p and p.active and p.sale_ok and p.is_published and p.list_price > 0 and p.image_128 and p.qty_available > 0:
                            valid_spotlight.append(pid)
                    if valid_spotlight:
                        top_ids = (valid_spotlight + [i for i in top_ids if i not in valid_spotlight])[:target_count]

            ProductTemplate = env["product.template"].sudo()
            selected = list(ProductTemplate.browse(top_ids))

            slides = []
            for i in range(0, len(selected), 4):
                chunk = selected[i:i + 4]
                if len(chunk) == 4:
                    slides.append([self._format_product(p) for p in chunk])

            if slides:
                set_cached(
                    "homepage_groups",
                    cache_key,
                    slides,
                    ttl=TTL_HOMEPAGE_SECONDS,
                    product_ids=top_ids,
                    env=env,
                )

            return slides
        except Exception:
            _logger.exception("Could not build Stephan's live best-seller slides")
            return []

    @staticmethod
    def _grooming_from_prices():
        """Lowest Essential / Signature price across all pets, from the live grooming price list.

        Used by the phone-only grooming card on the homepage. Same source as /grooming.
        """
        try:
            from .grooming import StephansGroomingWebsite
            prices = StephansGroomingWebsite._get_website_prices()
            result = {}
            for key, label in (("standard", "essential"), ("super_premium", "signature")):
                values = [p for species in prices.values() for p in (species.get(key) or {}).values() if p]
                if values:
                    result[label] = f"{min(values):,.0f}"
            return result
        except Exception:
            _logger.exception("Could not read grooming prices for the homepage")
            return {}

    @http.route("/", type="http", auth="public", website=True, sitemap=True)
    def homepage(self, **kwargs):
        if request.httprequest.host.split(':')[0] == 'stephanspetstore.co.tz':
            return request.redirect('https://www.stephanspetstore.co.tz/', code=301, local=False)
        force_refresh = bool(kwargs.get('refresh_cache') or kwargs.get('nocache'))
        return request.render("stephans_website_theme.stephans_preview_page", {
            "product_slides": self._get_balanced_product_slides(max_slides=4, force_refresh=force_refresh),
            "grooming_from": self._grooming_from_prices(),
            "additional_title": "Premium Pet Store & Grooming in Tanzania",
            "meta_description": "Shop premium pet food, accessories and toys, or book professional pet grooming at Stephan's Pet Store in Masaki and Mikocheni, Dar es Salaam.",
        })

    @http.route("/stephans/api/new-arrivals", type="jsonrpc", auth="public", website=True)
    def api_new_arrivals(self, **kwargs):
        force_refresh = bool(kwargs.get('force_refresh'))
        slides = self._get_balanced_product_slides(max_slides=4, force_refresh=force_refresh)
        return {"status": "success", "slides": slides, "rotation_ms": 15000}
