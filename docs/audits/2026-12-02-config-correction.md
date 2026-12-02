# Historical config correction

The inclusive announcement range is 2022-01-01 through 2026-11-30 (1,795 calendar days).
The 400-calendar-day price lookback starts on 2020-11-27. These settings were validated
without starting a backfill. See [ADR-0019](../decisions/0019-backfill-window-lookback-and-split-pdf-tiers.md)
and the [exact tier labels](../pdf_scope.md#current-priority-tiers).

### Projection by tier

Reclassified both saved samples with the new tier rules. The quiet sample covers November
24–30, 2026. The results sample covers November 9–13, 2026. To compare calendar-day
rates, each results week combines its five weekdays with the quiet sample's Saturday and
Sunday, contributing 12, 13 and 102 attachments by tier. The blend assumes 30% results-heavy
weeks and 70% quiet weeks. Neither weighting nor historical attachment volume was measured.

| Tier | Attachments in quiet week | Attachments in results weekdays | Quiet PDFs / h | Results PDFs / h | 30% blend PDFs / h |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1a | 242 | 225 | 62,056 / 25.9 | 60,774 / 25.3 | 61,671 / 25.7 |
| 1b | 182 | 1,427 | 46,670 / 19.4 | 369,257 / 153.9 | 143,446 / 59.8 |
| 2 | 977 | 975 | 250,531 / 104.4 | 276,174 / 115.1 | 258,224 / 107.6 |

Hours include only a 1.5-second spacing budget per attachment and assume first-endpoint
success. The corrected date range includes both archive-first and recent live-first filings.
Actual fallback, retries, PDF transfer, and parsing can increase execution time.
As a stress case, applying the raw results weekday rate to every calendar day gives
80,775 tier 1a PDFs (33.7 h), 512,293 tier 1b PDFs (213.5 h), and 350,025 tier 2 PDFs
(145.8 h). The main projection uses the observed weekend proxy.

The [validated config](../../config/config.yaml) sets BSE-only announcements, A/B with T/Z
excluded and NSE listing required, `^NSEI` as primary benchmark, and the 1a/1b/2 PDF tiers.
An exact config snapshot is stored locally at `artifacts/step6e/config-freeze.yaml`.
