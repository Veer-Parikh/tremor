# BSE and Yahoo history-depth probe

- **Run date:** 2026-12-01
- **BSE source:** `bse==3.3.4`, one announcements page per requested date
- **Yahoo ticker:** `ICICIBANK.NS`
- **Raw evidence:** `data/raw/probe/history_depth/run=20261201T153933+0530/` and
  `data/raw/probe/ICICIBANK_NS_history_20261201T153933+0530.csv`

## BSE daily announcements and historical attachment resolution

The probe requested page 1 for each exact date. Every response returned 50 rows; `ROWCNT` is the
source's total for that day, not the page size. For each date, the first three distinct non-empty
`ATTACHMENTNAME` values on page 1 were checked serially. All sampled AttachLive URLs returned HTTP
404 and the same filenames under AttachHis returned HTTP 200 with `application/pdf`.

| Date | `ROWCNT` | Page 1 rows | AttachLive sample resolution | AttachHis resolution |
|---|---:|---:|---:|---:|
| 2025-01-15 | 876 | 50 | 3/3 returned 404 | 3/3 returned 200 PDF |
| 2024-01-15 | 787 | 50 | 3/3 returned 404 | 3/3 returned 200 PDF |
| 2023-01-16 | 686 | 50 | 3/3 returned 404 | 3/3 returned 200 PDF |
| 2022-01-17 | 1,195 | 50 | 3/3 returned 404 | 3/3 returned 200 PDF |
| 2021-01-18 | 1,118 | 50 | 3/3 returned 404 | 3/3 returned 200 PDF |
| 2020-01-15 | 842 | 50 | 3/3 returned 404 | 3/3 returned 200 PDF |

Across all 18 sampled links, the observed behavior supports trying AttachHis only after an
AttachLive 404. This is a sample, not a guarantee that every historical filing is still available.

## Yahoo daily history

`ICICIBANK.NS` returned 6,060 daily rows with `period="max"`, `auto_adjust=False`, and actions
enabled. The earliest returned bar is **2002-07-01**; the latest returned bar is 2026-12-01.
Yahoo's daily history therefore reaches well before Tremor's current configured start date.
