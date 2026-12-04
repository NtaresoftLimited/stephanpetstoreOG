# Website & UI/UX Audit — 28 November 2026

## Release decision

**Conditional pass.** Desktop and true 390px mobile layouts are visually stable with no horizontal overflow. The Grooming selector and holiday card render correctly. However, holiday booking enforcement and stale popup assets should be fixed before the December campaign is promoted.

## Scope and evidence

- Live homepage, desktop 1440px
- Live homepage and Grooming page using Chrome device emulation at 390 CSS pixels
- Grooming booking UI, custom pet selector, and holiday schedule
- Holiday announcement markup, CSS, JavaScript, and delivery behaviour
- Header/navigation, store-hours sources, and current repository state
- No production data or website configuration was changed during this audit

Evidence is saved in `reports/website-audit-2026-11-28/`.

## High-priority findings

### 1. Closed holiday dates can still be booked

The Grooming page tells customers that 25–27 December, 31 December, and 1 January are closed, but the booking system only blocks Sundays. The browser and both server-side booking paths allow the other closed dates.

Business impact: invalid appointments, manual rescheduling, dissatisfied customers, and staff workload.

Required action: maintain one holiday calendar and enforce it in the date picker, website controller, grooming model constraint, available-time endpoint, and confirmation flow. Do not rely on the visual notice.

### 2. Holiday popup assets are stale/mixed

The current HTML contains the new holiday schedule, but the public versioned CSS URL does not contain the schedule styles and the public JavaScript URL does not contain the current holiday storage key. The asset query versions were reused after content changes.

Business impact: customers can receive mismatched HTML/CSS/JS, an unstyled notice, or inconsistent popup behaviour depending on cache state.

Required action: bump both asset versions, purge proxy/CDN caches if applicable, and verify the public responses by content hash after deployment.

### 3. Mobile header hides Paw Points/account access

At mobile widths, CSS hides every header action except the bag. The navigation drawer contains product categories, About, Contact, and Store Locator, but no Log in/My Account, Paw Points, or Wishlist entry.

Business impact: mobile customers—the dominant commerce audience—cannot easily join Paw Points or return to their account, reducing loyalty enrolment and repeat-purchase value.

Required action: add Account/Paw Points and Wishlist to the mobile drawer. Keep Store Locator visible there as it is now.

## Medium-priority findings

### 4. Popup timing interrupts customers late

The holiday popup waits 40 seconds, then opens as a modal and automatically closes after 10 seconds. Forced preview also waits 40 seconds. A customer may be choosing a product or completing a form when it interrupts them, while slower readers may lose it automatically.

Recommendation: show a non-blocking holiday banner early, or open the modal only from a clear “Holiday hours” action. If auto-opening remains, do not auto-close an accessibility-critical dialog.

### 5. Opening-hours content is not fully branch-specific everywhere

The authoritative branch-hours code and footer distinguish Masaki and Mikocheni. The Contact page shows one generic schedule matching Mikocheni, without saying which branch it represents. This can mislead Masaki visitors, especially on Saturday.

Recommendation: use the same central hours source for Footer, Contact, Stores, Sky/Lucy, holiday messages, and grooming availability.

### 6. Homepage product imagery is visually inconsistent

The Best Sellers section has consistent cards, but several packshots occupy a very small percentage of the image area while another product is substantially larger. This reduces perceived catalogue quality and makes products harder to compare.

Recommendation: apply an image QA rule for subject occupancy, consistent padding, transparent/neutral backgrounds, and minimum effective resolution.

### 7. Dropdown icons are oversized source files

The three 24–26px pet selector icons use 1024px PNG sources totalling about 317 KB. Their visual result is good, but the files are inefficient for a form control.

Recommendation: create 64px or 96px WebP/AVIF derivatives and retain the originals for larger placements.

### 8. Deployed theme changes are not traceable in the current Git diff

The repository has many unrelated modified/untracked files, while the deployed theme changes do not appear in `git diff`. This makes rollback review, code ownership, and release comparison unreliable.

Recommendation: commit the theme changes as one isolated release with deployment notes and keep generated reports/scratch files out of the release commit.

## Low-priority findings

### 9. Holiday wording is slightly inconsistent

The Grooming card uses “Independence Day”; the legally accurate wording used elsewhere is “Independence & Republic Day.”

### 10. Grouped date semantics could be clearer

The visual row “25–27 Dec” uses a single `<time datetime="2026-12-25">`, which only represents the first date to assistive technology. Use separate dates or accessible text covering the range.

## What passed

- Homepage desktop hierarchy, brand consistency, CTA contrast, and category navigation are strong.
- True 390px device emulation reports `scrollWidth = clientWidth = 390` on Homepage and Grooming; no horizontal overflow exists.
- Mobile homepage hero and CTAs fit the viewport.
- Grooming tabs and package cards stack correctly on mobile.
- Holiday schedule stacks above the form on mobile and sits beside it on desktop.
- Custom pet selector icons render at the intended size and the field no longer breaks layout.
- Custom selector supports arrow keys, Enter/Space, Escape, click-outside close, and synchronization with pet tabs.
- Form fields have usable spacing and consistent styling.
- Holiday card has clear open/closed states, reopening information, and a WhatsApp action.
- Desktop header, search, category navigation, store locator, and cart remain visually coherent.

## Recommended repair order

1. Enforce holiday closures across frontend and backend booking logic.
2. Version and purge holiday popup assets; verify the live response contents.
3. Restore Account/Paw Points access in the mobile drawer.
4. Centralize store hours and correct Contact-page branch ambiguity.
5. Rework popup timing and accessibility behaviour.
6. Normalize catalogue image occupancy and optimize selector icons.
7. Commit the deployed theme as an isolated, auditable release.

