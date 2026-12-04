# Cloudflare → Nginx → Odoo Visitor Country Audit

**Date:** 29 November 2026  
**Scope:** Read-only audit of Cloudflare real-client headers, Nginx trust boundary, Odoo 20 `website.visitor` country persistence, data quality, and dashboard readiness.

## Executive conclusion

The integration is **partially operational but not dashboard-ready**.

- Nginx successfully records diverse real-looking client IPs, `CF-IPCountry`, and `CF-Ray` values for traffic arriving through Cloudflare.
- Odoo does **not** persist those countries: all 494 current `website.visitor` records have an empty `country_id`, including records created after the hook deployment.
- The origin bypass on public port `8079` accepts requests outside Cloudflare and forwards caller-supplied `CF-IPCountry` and `CF-Ray` headers. A harmless audit request supplied `CF-IPCountry: ZZ` and was logged as `[ZZ]` with the forged ray value.
- Public ports `80` and `8079` are allowed from everywhere. Odoo ports `8069` and `8072` listen on all interfaces, although the current firewall does not expose those two ports.
- Current traffic includes obvious crawlers and automation. Raw pageview/country metrics would overstate human demand.

## Verdict by layer

| Layer | Result | Evidence |
|---|---|---|
| Cloudflare → Nginx IP restoration | Pass for proxied traffic | Logs show multiple client IPs/countries and Cloudflare ray IDs instead of only `127.0.0.1`. |
| Nginx header forwarding | Pass, but unsafe on bypass | The vhost forwards `CF-IPCountry`, `CF-Connecting-IP`, and `CF-Ray` unconditionally. |
| Origin isolation | Fail | Port `8079` listens publicly and UFW allows it from anywhere. Port `80` is also public. |
| Header authenticity | Fail on origin path | Direct tagged request returned HTTP 200 and logged the forged country/ray values. |
| Odoo hook deployment | Pass | File exists under the active Odoo 20 add-ons path; module is installed and the override is loaded. |
| Odoo visitor country persistence | Fail | 494/494 visitors are `UNKNOWN`; last 100 are also 100% `UNKNOWN`. |
| Human analytics readiness | Fail | No working Odoo country attribution and no bot/internal-traffic exclusion. |

## High-severity findings

### 1. Public origin bypass permits country-header spoofing

The website server listens on `0.0.0.0:8079`, and UFW allows `8079/tcp` from any IPv4 or IPv6 source. The Nginx vhost uses a wildcard/default server name and forwards incoming Cloudflare headers without first proving that the request arrived through Cloudflare.

Audit request result:

```text
Source IP retained correctly: 197.250.161.64
Forged country accepted in log: [ZZ]
Forged ray accepted in log: ray=codex-audit-direct
HTTP result: 200
```

The real-IP module did not accept the forged `CF-Connecting-IP`, which is good: the logged source remained the actual audit-client IP. However, country and ray remained spoofable because they are logged and proxied independently.

**Required remediation:** bind the tunnel-facing website listener to loopback, or restrict the public origin to approved ingress only. Do not treat `CF-IPCountry` or `CF-Ray` as trusted unless the request came through that trusted ingress.

### 2. Odoo visitor-country storage is completely nonfunctional

Database results:

```text
Total website visitors: 494
Visitors with country: 0
Visitors without country: 494
Last 100 with country: 0
```

The deployed method is loaded from `stephans_website_theme.models.website_visitor`, so this is not simply a missing import or missing module upgrade.

The implementation catches every exception and silently resets the country result:

```python
except Exception:
    cf_country_id = False
```

This prevents logs from revealing the actual failure and makes operational verification difficult.

**Required remediation:** replace the blanket silent exception with narrowly scoped handling plus rate-limited diagnostic logging. Test visitor creation through a real HTTP request and assert the expected `country_id` in the database.

## Medium-severity findings

### 3. Existing visitors are never repaired

The hook only runs during `website.visitor.create()`. It does not update an existing visitor whose country is missing, even when later requests contain a valid trusted country header.

Use a guarded create/update strategy for visitors whose `country_id` is empty. Do not overwrite an existing valid country automatically.

### 4. Dashboard figures would include bots

Observed agents include Googlebot, SemrushBot, Lightpanda and other automated traffic. A dashboard built directly from access logs or visitor records would label these as shoppers and inflate countries, sessions and pageviews.

Create separate measures for:

- human-like sessions;
- known bots/crawlers;
- internal/staff/test traffic;
- unknown/unclassified automation.

Maintain both total and filtered values so exclusions remain auditable.

### 5. Network exposure is broader than needed

- Nginx: public `80` and `8079`.
- Odoo application: `8069` on all interfaces.
- Odoo/gevent: `8072` on all interfaces.
- The firewall currently blocks direct public access to `8069/8072`, but binding them to loopback adds defence in depth.

## Data protection considerations

Full client IP addresses are personal or potentially identifying data in many privacy frameworks. Before long-term analytics use:

- define a retention period;
- restrict raw-log and visitor access;
- anonymize or truncate IPs for reporting;
- avoid exposing individual visitor trails in LuCy/Sky;
- document the operational purpose in the privacy notice;
- aggregate country metrics and apply minimum-count suppression where appropriate.

## Safe remediation sequence

1. Close or loopback-bind port `8079` and confirm Cloudflare Tunnel still reaches the website.
2. Remove the wildcard/default host behavior from the application vhost or return a rejection for unexpected hosts.
3. Ensure Cloudflare-derived headers are trusted only on the tunnel/Cloudflare ingress path.
4. Add observable, narrowly scoped error handling to the Odoo visitor hook.
5. Add a controlled HTTP integration test: new cookie/session → tracking request → expected country in Odoo.
6. Support filling a missing country on subsequent trusted requests without overwriting an existing value.
7. Introduce bot, uptime-monitor, internal and test-traffic classification.
8. Run at least 24 hours of validation and reconcile Nginx country totals against Odoo.
9. Only then build Countries, Human Pageviews and CTA Clicks dashboard panels.

## Dashboard acceptance criteria

Proceed with the dashboard only after all conditions pass:

- direct origin requests cannot set trusted Cloudflare country/ray values;
- a Tanzanian mobile test creates or updates a visitor with `TZ`;
- a second external-country test stores the correct different country;
- at least 95% of eligible new human visitors have a country or a documented reason for `UNKNOWN`;
- bot and internal traffic are separately measurable;
- raw totals reconcile between Nginx and Odoo within an explained tolerance;
- retention and access rules are defined.

## Audit impact

No production configuration, firewall rules, module code, or database records were modified. Two tagged GET requests were used for verification; one direct-origin request returned 200, while the deliberately forged request through the public Cloudflare hostname returned 403.
