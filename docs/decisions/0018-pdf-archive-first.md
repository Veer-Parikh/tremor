# ADR-0018: Prefer the BSE archive for older PDFs

- **Status:** Accepted
- **Date:** 2026-12-02
- **Related:** F2, N3, ADR-0017

## Context

A December 2 probe found valid PDFs on both endpoints at age 30 days. At ages 60, 90, 180
and 365 days, AttachLive returned 404 for every sample and AttachHis served every PDF.
The probe brackets the transition without measuring the exact exchange cutoff.

## Decision

Set `pdf.archive_first_older_than_days` to 30. Use AttachHis first when the filing is older
than 30 IST calendar days and AttachLive first at 30 days or younger. On 404 or 410, try
the other endpoint and record both attempts in order.

## Consequences

For the proposed historical window, all attachments start with AttachHis. Estimating one
request per attachment is appropriate for planning from the sampled success rate, with
fallbacks, retries, transfer, and parsing overhead handled separately.
