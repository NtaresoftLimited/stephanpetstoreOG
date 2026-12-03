# Paw Points Audit — 26 November 2026

## Decision

**Not ready for unrestricted public promotion yet.** The loyalty configuration is correct and active, but the WhatsApp identity flow has one critical account-matching weakness and two operational/privacy gaps.

## Live staging state

- Database: `stephans_odoo20`
- Installed: `pos_loyalty 20.0.2.0`, `stephans_wallet_rewards 20.0.1.1.1`, `whatsapp_connector 20.0.1.3.0`
- One active Paw Points program, enabled for POS, eCommerce, and Sales
- Earn rate: 1 point per TZS 1,000, tax included
- Reward: 100 points = TZS 5,000 off per order
- Wallet top-up SKU `wk_wallet` is excluded from earning
- Two loyalty cards, 75 total points, no negative balances, no duplicate cards by partner
- Active default WhatsApp instance: `Stephans Pet Store WASender`
- Required WhatsApp API parameters and database secret are present
- Seven phone-based portal users; four expired OTP hashes remain stored

No customer order, balance, OTP, or loyalty record was changed during this audit.

## Findings

### Critical — cross-country phone collision can select the wrong customer

`find_matching_partner_ids_by_phone()` compares only the last nine digits. A Tanzanian and Kenyan/Ugandan/Rwandan number sharing those digits can resolve to the same Odoo partner. The OTP is then sent to the newly supplied number while the session is prepared for the matched user's login. This creates a plausible portal account-takeover path.

Required fix: match the complete normalized E.164 number. Legacy local Tanzanian variants may be compared only after normalizing them to `+255...`; never match international numbers solely by the last nine digits.

### High — no global/IP OTP rate limit

The 60-second cooldown is per portal user. An automated visitor can submit many different phone numbers, create many portal customers, and consume messaging credits. Five-attempt protection applies only after an OTP is issued to one account.

Required fix: add IP/session and normalized-phone throttling, a rolling hourly ceiling, and delay portal-user creation until delivery succeeds or verification completes.

### Medium — marketing consent is collected but not persisted

The popup stores `marketing_opt_in` in the HTTP session, but verification clears the session before reading or writing that consent to the customer. The checkbox currently has no durable business effect.

Required fix: capture the value before session cleanup and write a timestamped, source-labelled consent field only after successful verification. Default the checkbox to unchecked for explicit consent.

### Medium — stale OTP data remains in the database

Four expired OTP hashes remain stored. Expiry is enforced during login, so they cannot be used successfully, but retention is unnecessary.

Required fix: clear expired hashes on a scheduled job and clear the stored hash immediately when gateway delivery fails.

### Low — duplicate frontend implementation

Paw Points popup JavaScript exists in both `stephans_website_theme` and `stephans_wallet_rewards`. The current theme appears to own the visible modal, but maintaining two implementations increases regression risk.

Required fix: keep one canonical popup implementation and one asset registration path.

### Infrastructure warning

The live Odoo shell reports PostgreSQL 14.24 while this Odoo 20 runtime declares PostgreSQL 16 as its minimum. This is not caused by Paw Points, but it should be scheduled for infrastructure remediation.

## Controls that passed

- OTP is generated with a cryptographically secure random source.
- Only an HMAC hash is stored; raw OTP is not returned to the browser.
- OTP expires after five minutes and is cleared after successful use.
- Failed OTP verification is limited to five attempts.
- Sensitive JSON responses request no-store/no-cache headers.
- Portal-only eligibility is enforced server-side for website and POS flows.
- Guest customers cannot redeem Paw Points through the normal website/POS paths.
- Refund processing is allowed to reverse previously earned or spent points.
- Reward balances in the live database are internally clean.

## Credit screenshot interpretation

The screenshot proves that the provider account shown has USD 4.91 in credits. The Odoo implementation uses the configured `Stephans Pet Store WASender` instance. The screenshot alone does not prove that it belongs to that exact instance; confirm the account identity in the provider dashboard before relying on it for production OTP delivery.

## Recommended release order

1. Fix full E.164 matching and add regression tests for TZ/KE/UG/RW collision cases.
2. Add layered OTP throttling and avoid creating unverified customer accounts prematurely.
3. Persist explicit WhatsApp consent with timestamp/source.
4. Clear failed and expired OTP hashes.
5. Consolidate the duplicate frontend implementation.
6. Run a controlled end-to-end test with a designated test phone: send, resend cooldown, wrong-code lockout, successful login, earn on POS, earn online, redeem, refund reversal.

