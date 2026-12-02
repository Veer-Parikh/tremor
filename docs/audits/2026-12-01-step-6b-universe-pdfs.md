# Audit: Step 6B universe and PDF scope

- **Date:** 2026-12-01
- **Auditor:** Copilot CLI
- **Scope:** Configured A/B universe, observed-week category scope, PDF/text quality, master
  survivorship and announcement timing safeguards
- **Data window:** 2026-11-23 through 2026-11-30 IST

## Universe and category findings

The configured universe is `groups: [A, B]`, `exclude_groups: [T, Z]`,
`require_nse_listing: true`, and `min_median_turnover: null`. The latest all-status master contains
11,012 securities: 5,134 active, 1,252 suspended and 4,626 delisted. The filtered stored-week view
has 2,002 announcement rows from 1,009 companies; raw and complete normalized announcements are
unchanged.

| Group | Active companies in master | Announcement rows | Share of in-universe rows | Rows with NSE ISIN match |
| --- | ---: | ---: | ---: | ---: |
| A | 705 | 974 | 48.65% | 100.00% |
| B | 1,973 | 1,028 | 51.35% | 100.00% |

The full category/subcategory table is in [`category_table.md`](../category_table.md). Applying the
configured observed-label exclusions removes 586 routine rows and leaves 1,416 rows from 805
companies, with 1,401 non-empty attachments. The matching rule and provisional scope are documented
in [`pdf_scope.md`](../pdf_scope.md).

## PDF and text-quality results

The bounded run completed for the stored week. Latest manifest status for the scoped announcements
is 1,398 `ok`, 15 `no_attachment`, and 3 `too_large`. The append-only manifest contains 2,344 attempt
rows across this run and prior cached attempts: 1,736 `ok`, 586 `skipped_by_scope`, 15
`no_attachment`, and 7 `too_large`. Extracted text has 1,401 rows: 1,357 `ok`, 41 `no_text`, and 3
`too_large`. The deterministic sample policy retained 50 PDFs; all other successfully extracted
non-sample PDFs were removed as configured.

The mean size among 1,398 successful scoped PDFs is 1,240,002 bytes (about 1.18 MiB). A straight
three-year extrapolation from this eight-calendar-day window is 221.61 GiB if all 1,401 scoped
attachments were retained. The current text Parquet is 10,176,986 bytes; linear extrapolation of
text-only Parquet retention is 1.30 GiB for three years. Both are rough volume projections, not
seasonally adjusted forecasts.

There are 65 extracted-text rows with `readable=false`: 41 `no_text`, 3 `too_large`, and 21 whose
extracted text failed a configured quality threshold. Of the 65, 18 exceeded the CID-token ratio
threshold and 47 were below the alphabetic-character minimum; the causes overlap. Another 15
in-scope announcements have no text-quality row because they have no attachment. All 65
`readable=false` IDs and metrics are in the generated
[`pdf_unreadable_2026-12-01.csv`](../../reports/pdf_unreadable_2026-12-01.csv).

Ten sample headlines were checked against `body_text`; the summaries below paraphrase the extracted
text. Long verbatim filing excerpts are not reproduced here. The exact
`text` and `body_text` remain available in the configured `announcement_text/part.parquet`.

| Headline | Body-text observation |
| --- | --- |
| L&T Wins (Significant*) Order for Battery Energy Storage System in Gujarat | The filing begins with issuer letterhead and then describes an energy-storage order. |
| Venwind Refex Power Limited, a Subsidiary of the Company, bags order for supply and project execution of Wind Turbine Generator including Tubular Tower for 153.7 MW | The subject identifies a subsidiary contract covering wind-turbine supply and project execution. |
| New Order Received | The subject says a major order was secured, followed by the regulatory notice. |
| Change in Senior Management Personnel of the Company | The filing describes an appointment to senior management. |
| Credit Ratings by Infomeric Ratings | The extracted characters are substantially garbled; this row is unreadable. |
| Disclosure under Regulation 30 of SEBI (Listing Obligations and Disclosure Requirements), Regulations, 2015 | The body starts with a subject line identifying a Regulation 30 disclosure. |
| Opening of Ethos Watch Boutique at Patna, Bihar | The body communicates a boutique opening in Patna. |
| Intimation of Investor Presentation on standalone and consolidated financial performance of the Company for the quarter and half year ended on 30th September, 2026. | The subject identifies an investor presentation about quarterly and half-year performance. |
| Bank of India has Informed the Exchange about change in MCLR | The text extraction contains CID/font artifacts and is unreadable. |
| Update on commissioning of Battery Energy Storage System (BESS) Project | The body is an update on commissioning the energy-storage project. |

The first three examples are order-win announcements. This report confirms the boilerplate-stripped
field is populated and keeps the original extracted text unchanged.

## Survivorship

Of the 70 distinct stored-week announcement scrip codes absent from the active master, the expanded
all-group status snapshot found 60 as suspended and none as delisted. Ten were absent from all
returned statuses. None of the 60 inactive codes had a unique NSE ISIN mapping or locally stored
Yahoo price bars. No Yahoo price fetch was made for these companies.

## Calendar, HEG and label safety

The 247-date stored calendar excludes 2026-01-15 and includes the Sunday sessions 2026-02-01 and
2026-11-08. The HEG audit conclusion is unchanged: the 2026-09-07 -62.62% return is
corporate-action-related to the demerger/record-date mechanics, not an ordinary unexplained move.
BSE's previous close is 729.05, not near 272; Yahoo `Adj Close` did not correct the discontinuity.
Price rows remain unchanged.

ADR-0016 records the requested label rule: exclude an event if its required
`[t0-1, t0+horizon]` sessions touch an `action_related` date or an unresolved
`suspect_unadjusted` date. The synthetic demerger-style case passes in
`test_action_related_demerger_bar_excludes_label_window`.

## Timing status

| Check | Status | Evidence |
| --- | --- | --- |
| Current IST day remains pending until the 21:30 cutoff; future days remain pending | DONE | `announcements.py::_can_mark_complete`; `test_backfill_keeps_today_pending_until_2130_then_refetches` |
| Weekends are included when configured | DONE | `config/config.yaml` (`data.include_weekends: true`); `test_backfill_includes_weekends_when_configured` |
| A single-day request spans 00:00:00–23:59:59 IST | DONE | `bse_client.py`; `test_page_uses_full_ist_calendar_day` |

Per the existing cutoff behavior, today can become complete at or after 21:30 IST; it is not
permanently excluded from completion.

## Verification

`.\infra\scripts\tremor.ps1 check` passed: **115 passed, 15 skipped**. Ruff lint, strict mypy,
Ruff format check, and `git diff --check` passed.
