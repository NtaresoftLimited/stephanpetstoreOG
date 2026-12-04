# -*- coding: utf-8 -*-
import json
import logging

from odoo import api, models
from odoo.tools import file_open

_logger = logging.getLogger(__name__)

TZ_LOCATIONS_FILE = "stephans_tz_address/data/tanzania_locations.json"


class ResCity(models.Model):
    _inherit = "res.city"

    @api.model
    def _stephans_tz_location_names(self, region):
        """City names for one region of tanzania_locations.json.

        Dar es Salaam lists its districts first, then each area as "Area, District"
        (same naming as the original XML records, so nothing is duplicated).
        """
        names = list(region.get("cities") or [])
        for district in region.get("districts") or []:
            names.append(district["name"])
        for district in region.get("districts") or []:
            names.extend(f"{area}, {district['name']}" for area in district.get("areas") or [])
        return names

    @api.model
    def _stephans_seed_tz_locations(self):
        """Create the Tanzania regions and cities listed in tanzania_locations.json that are missing.

        Idempotent: existing regions (matched by code) and cities (matched by name within the
        region, case-insensitive) are left untouched, so manual renames/additions survive upgrades.
        """
        with file_open(TZ_LOCATIONS_FILE, "r") as handle:
            data = json.load(handle)

        country = self.env["res.country"].search([("code", "=", data.get("country_code", "TZ"))], limit=1)
        if not country:
            _logger.warning("Tanzania (TZ) country not found; skipping location seed.")
            return

        if "zip_applicability" in country._fields and country.zip_applicability != "not_applicable":
            country.sudo().zip_applicability = "not_applicable"

        State = self.env["res.country.state"].sudo()
        City = self.sudo()
        created_states = created_cities = 0

        for region in data.get("regions", []):
            state = State.search([("country_id", "=", country.id), ("code", "=", region["code"])], limit=1)
            if not state:
                state = State.create({"country_id": country.id, "code": region["code"], "name": region["name"]})
                created_states += 1

            existing = {name.strip().lower() for name in City.search([("state_id", "=", state.id)]).mapped("name")}
            to_create = []
            for name in self._stephans_tz_location_names(region):
                key = name.strip().lower()
                if key in existing:
                    continue
                existing.add(key)
                to_create.append({"name": name.strip(), "country_id": country.id, "state_id": state.id})
            if to_create:
                City.create(to_create)
                created_cities += len(to_create)

        _logger.info(
            "Tanzania locations seeded from %s: %s new region(s), %s new city/area record(s).",
            TZ_LOCATIONS_FILE, created_states, created_cities,
        )
