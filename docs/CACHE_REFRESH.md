# Cache Refresh Mechanics

This document explains how missing cache files are validated and refreshed when the application starts.

## Return Tuple

`fetch_missing_cache_files()` now returns three values:

```
(ok, refreshed, schema_refreshed)
```

- **`ok`** – `True` if all required cache files are present after the check.
- **`refreshed`** – `True` when any files were downloaded during refresh.
- **`schema_refreshed`** – `True` if a schema file was refreshed. The app only restarts when this is `True`.

## Schema File Detection

`SCHEMA_FILE_NAMES` contains the file names that belong to the TF2 item schema. If any of these names are missing, `_refresh_schema_concurrent()` is invoked. Pricing and currency files are refreshed separately via `ensure_prices_cached_async()` and `ensure_currencies_cached_async()`.

## Retry Behaviour

Environment variables control the retry loop:

- `CACHE_RETRIES` – how many attempts to make (default: 2).
- `CACHE_DELAY` – seconds to wait between attempts (default: 2).

During each attempt the console prints progress. After a successful refresh you will see a summary, for example:

```
✅ Cache ready: 3 files refreshed (schema: yes, pricing: no, currencies: yes)
```

If all files already exist:

```
✅ All cache files verified. No refresh needed.
```

## Restart Policy

The application restarts automatically only when `schema_refreshed` is `True`. Pricing-only updates continue without a restart.

## Manual refresh from Settings

Choose **Refresh schema & prices** in the gear menu. The server stages all schema.autobot.tf sections, Backpack.tf IGetPrices/v4 and IGetCurrencies/v1 using the existing configured API key. A failed upstream request does not replace the old caches. Fresh prices are converted into the derived price map before publishing. Files are individually replaced atomically, and publication errors trigger a rollback of the replaced files and in-memory maps. A reader/writer guard prevents enrichment from observing partially reloaded schema maps without serializing concurrent scans. The new valuation singleton is used by new scans; already displayed inventory cards are not repriced automatically, and a scan already underway can retain its previous price snapshot. No Docker rebuild or restart is needed for a successful refresh. Only one refresh is accepted at a time, with a 60-second cooldown between attempts. The endpoint uses an explicit same-origin JSON request and is intended for the trusted LAN installation; it does not add an authentication system. Provider availability, API key permissions and live refresh success must still be tested on the deployed host.
