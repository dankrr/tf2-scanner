# Pricing Cache Fault Tolerance

This section explains how the application now handles Backpack.tf pricing data when the API is unreachable or the cache is incomplete.

## Overview

The loader functions retry fetching prices from Backpack.tf. You can control the behavior with these environment variables:

- `PRICE_RETRIES` – number of attempts (default: `3`)
- `PRICE_DELAY` – seconds to wait between attempts (default: `5`)
- `BPTF_API_KEY` – required Backpack.tf API key (preferred)
- `BACKPACK_TF_API_KEY` – backward-compatible fallback key name

Price cache loading validates the response structure rather than deleting a small file solely due to size. A failed refresh preserves valid previous prices; if no valid data exists, an empty fallback is stored. The startup cache manager uses the same price response validation, and checks the other cache files for valid JSON.

## Startup Behavior

At launch, if pricing data cannot be fetched and the fallback empty cache is used, the console shows:

```text
⚠ Pricing unavailable (using empty cache). Inventories will show "Price: N/A".
```

The application still starts so you can browse inventories without prices.

## Refresh Handling

Running the application with `--refresh` forces a new download. Valid prior pricing remains available if a download fails. Cache writes publish complete JSON atomically.

## Environment Variables

| Variable | Default | Description |
| -------- | ------- | ----------- |
| `BPTF_API_KEY` | – | Required Backpack.tf API key (preferred name) |
| `BACKPACK_TF_API_KEY` | – | Fallback alias for legacy environments |
| `PRICE_RETRIES` | `3` | How many times to retry fetching prices |
| `PRICE_DELAY` | `5` | Seconds to wait between retries |

## Developer Notes

- Price loader validation checks for a successful response containing a nonempty item mapping.
- Both `ensure_prices_cached` and `ensure_prices_cached_async` implement the detection and retry logic.
- Tests covering this behavior:
  - `test_timeout_creates_empty_cache`
  - `test_detect_and_delete_incomplete_cache`
  - `test_refresh_ignores_incomplete_cache`
