# Architecture Overview

This project is an async-enabled Flask application that scans Team Fortress 2 inventories.
The frontend renders two result buckets:

- **Completed** – successful inventory scans (hidden when empty)
- **Failed** – scans that could not be processed (hidden when empty)

New results are appended to the appropriate bucket. The Completed bucket keeps
public results ahead of private ones, ensuring private inventories collect at
the bottom. When the user is not at the bottom of the page, a floating
"New results — Jump ↓" button appears to quickly navigate to the latest results.
Two compact floating buttons in the lower-right corner provide quick access to
refresh failed inventories or scroll back to the top.
A floating gear button in the lower-left now exposes display settings, allowing
users to toggle compact and border modes without relying on legacy header
buttons. Font Awesome icons are loaded via CDN and injected to keep gear, Compact, and Border Mode menu icons consistent.
A progress toast appears as soon as the user submits a scan. It uses a rotating Font Awesome spinner to show batch progress. Its positioning leaves room for the floating controls and clamps width on small screens so long messages remain readable.

The server exposes REST endpoints for initiating scans and retrying failed ones.
Client-side JavaScript handles form submission, retry flows, and dynamic UI updates.
The Steam ID input auto-focuses on load via HTML `autofocus` with a JavaScript
fallback to ensure it's ready for pasting immediately.
`static/ui.js` adds per-user inventory search with sticky headers and provides global
toggles for compact density and border-only quality modes, both persisted via
`localStorage` and reflected through `aria-pressed` states and descriptive titles for accessibility.

Legacy header toggles are hard-hidden in favor of the new floating settings menu, which synchronizes with the existing body classes, mirrors legacy icons into the menu, and keeps display options consistent on all layouts.
Uncraftable items now display a dashed outline in the item's primary quality color. In normal mode the painted ring is removed so the dashed border stays visible, while in border mode all painted rings and overlay wedges are suppressed so the dashed stroke remains unobstructed.
Sticky user headers now isolate their stacking context so they remain above item cards and prices while scrolling.
Each `.item-wrapper` now includes a `data-name` attribute so client-side scripts can filter items by name. `static/retry.js` rebinds these per-user searches after inventory refreshes, caching item names and handling legacy and new inventory containers.

Item cards can display a split border in **Border Mode** when an item exposes or infers a secondary quality color. If the backend omits an explicit value, heuristics try common mixes (Unusual, then Genuine, then Strange) to derive an alternate hue. A centered conic gradient divides the ring along the top-left to bottom-right diagonal, filling the first half with the primary quality and the second with the alternate hue.
Outside of Border Mode, item cards now darken the inner fill while keeping a bright quality-colored ring so items remain distinct without losing their quality identity.

The inventory enrichment logic lives in the `utils/inventory/` package, which splits
helpers into focused modules for attribute-class caching, extraction routines, and
the thin processing core.

During enrichment the processor now inspects particle effect and kill-eater
attributes directly from the schema. Items gain additive flags:
`is_unusual`, `unusual_effect_id`, `unusual_effect_name`, `is_strange`, and an
`extra_qualities` list, enabling downstream UIs to react without changing
existing structures.

For legacy imports, the former monolithic `utils.inventory_processor` module now
re-exports the public API and `get_valuation_service` so existing code continues to
function without modification.

Item cards no longer render inline titles, keeping the grid clean; names appear only in the modal. Unusual effect icons are decorative overlays that ignore pointer events, and a JavaScript fallback removes the icon if it fails to load. Modal clicks are delegated from result containers so dynamically added cards remain interactive.

Card media sit inside an `.item-media` wrapper that centers the main icon while keeping particle overlays behind it; failed effect images remove themselves to avoid broken placeholders.

Festivized weapons (attribute defindex 2053) are detected during inventory processing. The template renders a small festive badge in the top-right badge row when this flag is present, and the item modal appends a compact "Festivized" line (before History when present) when applicable.


### Progressive scan delivery

The browser submits up to 100 IDs to `/api/users/stream`. The server batches profile lookups, shares an HTTP client within each scan request and allows up to six concurrent player scans. Each completed card is sent immediately as a newline-delimited JSON event in completion order; a slow player no longer holds up faster cards. The original `/api/users` JSON endpoint remains available for compatibility. Reverse proxies must allow streaming and disable response buffering for this endpoint.

A 24-player scan uses 49 Steam calls rather than 72 (one profile summary call, 24 playtime calls and 24 inventory calls). This is a request-count estimate without retries, not a live latency benchmark.


### TF2 exterior decoding

Use item attribute 725 (set_item_texture_wear), with canonical tiers 0.2, 0.4, 0.6, 0.8 and 1.0 mapping to Factory New through Battle Scarred. Read float_value or decode its raw 32-bit IEEE-754 value when necessary. Schema wear caches can have different indexing, so their numeric keys must not override the canonical enum. Explicit recognized Econ Exterior tags take precedence; attribute 749, paintkit 834, pattern seed and unrelated floats do not substitute for attribute 725. War Paint tools and decorated weapons share the same exterior resolver.


### Decorated weapon identity

Instance paintkit attribute 834 and static schema paintkit attributes are preferred. Legacy collection names (for example powerhouse_pistol_blackdahlia, defindex 15046) are resolved against normalized paintkit names. Plain base names such as Pistol and SMG do not prevent classification. Unapplied War Paint tools remain separate from weapons. Cache loading supports name-to-ID, ID-to-name, and wrapped/list responses; refresh reloads both maps. Images still use schema icons unless an item-specific image is available in the existing data.

Local inventory enrichment and stacking run off the scan event loop.

### Progressive inventory protocol

Browser requests opt in with progressive=true. The NDJSON stream sends a preview card when raw inventory data arrives, then item fragments in batches of 48 raw assets after local enrichment, and a final card with full price sorting, quantity stacking and profile metadata. Preview order is provisional. The old JSON endpoint and non-opt-in stream remain unchanged. Each fragment yields a browser paint opportunity; item images use the original schema URLs and lazy loading only. A missing profile does not discard a successfully fetched inventory. No additional Steam requests. Regression tests hold a later enrichment batch open while the earlier batch is delivered and exercise DOM updates before stream completion.

### Scan latency

Grade resolution in the inventory hot path uses the bulk local grade cache, item tags and existing name fallbacks only. It never calls the per-defindex grade endpoint for a cache miss: many ordinary TF2 items have no grade, and synchronous fallback requests (previously 20-second timeout each) could dominate scan latency. Unknown grades remain unset until the schema cache is refreshed. The schema provider's explicit lookup API is retained for non-scan callers. Steam playtime requests filter for app 440. Progressive scans emit scan_timing and scan_final_html lines to container logs with separate inventory, valuation, enrichment, preview rendering, stacking and outstanding profile wait timings. Times are wall-clock and may overlap across players; totals include queueing and are not simply additive.

### Isolated variant image experiment

Optional TF2_VARIANT_IMAGES=live (default), cache, or off. Only skins, War Paints and Australiums are marked for variant pictures; ordinary items retain schema images. No changes to inventory enrichment or grade resolution. Browser pauses the artwork pass on new scan submission and resumes only after the complete scan finishes; a previously issued server request may still finish. Cached URLs are loaded across all eligible players first, from the existing cache/appearance_artwork.sqlite3. Missing variants use the previously tested TastyRock catalog and PriceDB redirect resolver (including Scrap.tf redirects), with independent pacing and cooldowns. No Steam Community inventory fallback or guessed Scrap.tf URLs. Cache mode performs no upstream metadata calls; off omits the client script and disables the endpoint. Images remain lazy and failed images restore their schema source. Existing scan_timing logs remain unchanged; artwork_timing logs track separate requests. Compare the same players with off/cache/live on the same host and warmed caches. Live speed and coverage still need local verification.

### Strange Parts

Decode the three user-applied counter/type pairs (379/380, 381/382, 383/384) separately from intrinsic counters (214/292, 294/293, 494/495). Counts are integer values; score types support decoded floats and raw IEEE-754 values. Ignore unrelated attributes and unused zero type slots. Resolve labels from local schema parts.json, legacy cache files and bundled score-type labels, without network requests in the enrichment path. The modal shows applied parts and counts (including zero; missing counts use a dash), and intrinsic counters are secondary details. One orange wrench badge identifies items with applied parts. No changes to pricing or external artwork. Exact results still require live inventory verification.

War Paint and StatTrak artwork badges are limited to unapplied War Paint tools and applied War Paint finishes (the existing decorated_weapon finish classification). Legacy weapon-specific skins omit both badges, but still show Strange tracking in their name, border and counters. The tracking badge requires an actual primary counter, including zero. Classification follows the existing local schema legacy-skin detection.

### Direct variant artwork

The direct Scrap.tf texture URL shape is supported by TF2Autobot's public website implementation: https://github.com/TF2Autobot/autobot.tf/blob/master/src/server/lib/tools/getBaseItemImage.ts . AutoBot's /images/items/{sku}.png route is a saved Unusual composite, not a universal image service (see its getImage.ts). The scanner already overlays effects locally. For uncached paint variants, probe the direct Scrap.tf URL and require a PNG signature; otherwise use the documented PriceDB redirect and TastyRock catalog fallback. Existing positive cache rows remain in use. A separate Scrap.tf pacing budget (2 seconds / 30 per minute) and cooldown prevent excessive requests. Ordinary items are still schema-only and provider lookups remain outside scans. The artwork progress lives in Settings, with required visible TastyRock credit moved to a small footer when used. Actual provider coverage and response latency require live testing.

## Local identity and scanner home

The scanner generates an item SKU from locally decoded attributes using the ordering in https://github.com/TF2Autobot/node-tf2-sku/blob/master/index.js . The existing artwork appearance cache uses its own stable keys; the existing Backpack.tf cached price lookup is unchanged. The SKU covers recognized qualities, effects, wear, paintkits, craft numbers, crate series, target IDs, paint and tracking; complex tool outputs may be incomplete and no extra lookup is made on a scan. AutoBot's crate-series endpoint is a defindex-to-series map, refreshed with other schema data. Explicit instance crate series take precedence. Global search and multi-select category filters are client-side, preserve per-player search and update on streamed insertions. No new dependencies or runtime bulk conversion calls. Home layout and user headers are compact and responsive; item card and modal actions are preserved.

Player summaries and player sorting are client-side and use all displayed inventory items regardless of current filters, multiplying cached Backpack.tf refined-metal value_raw by stack quantity. Missing prices are excluded and estimates with incomplete coverage are marked approximate; collector premiums are not calculated. The key conversion rate is embedded from the existing local currency cache. Hours and value sorts are descending, ascending, then reset; unknown values and private/processing inventories stay behind completed public results. No extra API requests. Low craft numbers 1–999 get a compact # icon and title suffix.

Summary refinement: omit Strange Parts count (item-level wrench and filter unchanged), hide zero-valued optional categories, floor the displayed key estimate while keeping full refined-metal precision for ordering. Display known collection grades on actual items, including graded cosmetics and applied/unapplied War Paints, but not case/crate containers. Resolve War Paint grades from the existing bulk grade cache joined to local Paintkit N definitions when available, with no additional network calls. Unresolved grades remain unlabelled.

Grade cache correction: the actual AutoBot v1/v2 response is {"success":true,"items":...}, not merely a direct map or value wrapper. Both cached and freshly fetched v2 payloads now normalize the real envelope. v1 additionally maps the internal Paintkit N collection names to grades without relying on the redeemed weapon defindex. Its optional cache is fetched once if missing on startup, and refreshed by the existing schema refresh action. The Civil Servant Mk.II Reserve Shooter (paintkit 139) regression is based on Steam's Civilian Grade label and a representative upstream response fixture; actual provider coverage must be verified on the deployed scanner. No per-item requests.

### Consistent attribute icons

The existing Australium gold-bar PNG is reused in the filter and player summary. A shared local badge_icons.json registry maps existing badge identities and spell names to Font Awesome solid glyphs, footprint colors, and a small original pumpkin SVG. Card and modal rendering use the same registry; cached badge identities remain readable. Spell categories are selected from the known attribute IDs, not title heuristics, while unknown glyphs retain their legacy fallback. Existing War Paint, Stat Clock, festive and Australium artwork, paint swatches, sheen-colored killstreak chevrons and quality/grade/wear badges remain unchanged. No new library or runtime provider requests.

The redundant Unusual star is suppressed in card and modal attribute rows (the global Unusual filter remains). The modal header clones the actual rendered card attribute icons, including paint swatches, local artwork, tracking, sheen and spell badges. This avoids a separate inconsistent icon-rendering path on normal item clicks. Empty modal badge rows are hidden; grade and wear remain in the details.

Compact mode centers grade/wear pills within the card's inner bounds and includes padding and borders in their width; longer labels may wrap rather than clip. Player summaries omit Australium counts and the tilde prefix; the estimated-value label, price-coverage tooltip, full-precision sorting, Australium filter and item icons remain.
