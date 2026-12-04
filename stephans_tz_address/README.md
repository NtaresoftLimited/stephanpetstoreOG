# Stephan's Tanzania Addresses (`stephans_tz_address`)

Odoo 20 data module. It depends only on `base_address_extended`.

- **Regions:** the 31 regions of Tanzania as `res.country.state`, using codes `01`–`31` (ISO 3166-2:TZ). Dar es Salaam is `02`.
- **Cities (`res.city`):**
  - Dar es Salaam's districts: Kinondoni, Ilala, Temeke, Ubungo and Kigamboni.
  - Their areas, named `"Area, District"` (e.g. `Masaki, Kinondoni`, `Sinza, Ubungo`, `Kariakoo, Ilala`). Searching either the area or the district finds them.
  - The districts / main towns of every other region, so no region's city list is ever empty. The portal checkout requires a city once `enforce_cities` is on.
- **City dropdown:** `enforce_cities` is set on Tanzania, so City becomes a searchable dropdown in contact forms, the POS "Create Partner" form and portal/checkout addresses.
- **Defaults:** new contacts default to **Tanzania / Dar es Salaam** (`ir.default` on `res.partner.country_id` / `state_id`). The website checkout (`stephans_website_theme`) also defaults new addresses to Tanzania / Dar es Salaam.

## Master list: `data/tanzania_locations.json`

`data/tanzania_locations.json` is the master list of regions, districts/towns and Dar es Salaam areas.
On every install/upgrade, `data/tz_locations_seed.xml` calls `res.city._stephans_seed_tz_locations()`, which:

- creates any region (matched by code) or city/area (matched by name within its region, case-insensitive) that is missing;
- **never** renames or deletes anything, so areas added or renamed in Contacts → Configuration → Cities are kept.

To add an area permanently, add it to the JSON (Dar es Salaam: under its district's `areas`; other regions: `cities`) and upgrade the module:

```bash
odoo-bin -c /etc/odoo/odoo20_stephans.conf -d stephans_odoo20 -u stephans_tz_address --stop-after-init
```

The original XML records (`data/res_country_data.xml`, `noupdate="1"`) are kept for their XML IDs (e.g. `stephans_tz_address.state_tz_02`).
