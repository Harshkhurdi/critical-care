# Phase 9 Desktop validation

## Original Comprehensive Deep Scan

The Desktop checkpoint report for 2 December 2026 shows **249 of 276 completed** under the original run ID `5d401632-eb0e-4957-b285-91856b6408bb`. At 11:12 IST the same run had committed 160 of 218. Comparing each source and page key between the opening snapshot and the settled report at 15:58 IST found **all 160 completed page objects identical across every returned field**. This includes their fingerprints, attempts, completion times and saved tender IDs.

Exactly 31 existing GeM pages and two Jammu and Kashmir eTenders pages changed attempt counts. All 58 newly discovered checkpoints belonged to GeM. The run ended with 212 of 212 GeM pages complete, 19 redirect failures across seven NIC connectors, two Jammu and Kashmir timeouts and six deferred buyer pages. The two timed-out pages remained eligible for retry. Zero checkpoint keys from the opening snapshot disappeared.

| Measured in the same scan | 11:12 IST | 15:58 IST |
| --- | ---: | ---: |
| Completed checkpoints | 160 | 249 |
| Failed checkpoints | 52 | 21 |
| Deferred checkpoints | 6 | 6 |
| Listing-row observations on completed pages | 2,852 | 3,551 |
| Distinct saved tender IDs appearing on completed pages | 87 | 143 |

One tender may appear on several pages. These observations measure discovery. Eligibility for Verified Active requires separate procurement evidence. The original run used the institutional page bounds saved when it started. The expanded HLL, ICMR and SKIMS scopes have separate evidence.

The source snapshots are `.runtime/phase9-before.json` and `.runtime/phase9-original-scan.json` in the Desktop checkout.

## Independent checkpoint and register comparison

On 2 December 2026 the independent reviewer keyed both original reports by source and page. All 160 previously completed page objects matched. The reviewer reproduced the 31 GeM and two Jammu and Kashmir retry counts, 58 added GeM keys, 19 redirect failures, two timeouts and six deferrals.

The separate scoped run `2fa597c9-2dee-4cf9-8e6d-0447f867de3a` closed at 16:04 IST. Its 12 completed pages recorded 243 listing rows. The two GeM forms returned four Almora and seven Nainital rows. HLL returned 72 rows on pages 5–9 and the three saved IDs `GEM/2026/B/8257023`, `GEM/2026/B/8260473` and `GEM/2026/B/8263130`. ICMR pages 7–8 returned 100 rows. The fourth page of each of the three SKIMS registers returned 20. The GeM, ICMR and SKIMS pages yielded zero configured equipment candidates.

The Desktop register saved at 21:30 IST showed **279 discovered, 15 Verified Active, 0 Verified Upcoming, 1 Published Upcoming and 1 Cancelled**. Fourteen opening active references remained active and `GEM/2026/B/8216457` entered this group. The four cumulative closing windows contained 1, 2, 7 and 13 active tenders. Twelve of the 30 equipment and region combinations contained an active tender. Coverage reported 10 validated latest scopes and 13 partial scopes across 23 implemented connectors. The live API returned ten ready health checks. A read-only connection confirmed the production database `criticalcare` in `Desktop/critical-app/.runtime/postgres`.

## Verified Active evidence

At 21:35 IST the independent reviewer compared every active dashboard identifier, its complete list of equipment and destination pairs, and its exact closing time with PostgreSQL and the dated official listing evidence. Each of the 15 distinct references matched the bid number in a protected GeM original. All 15 had confirmed equipment, a verified target destination for the same equipment, a current open status checked on 2 December, a future exact deadline and a completed exact-reference GeM check. The legal review queue and submission-opening checks produced zero exceptions. All 15 references identified ordinary bids. The dashboard and database agreed on all four closing windows.

The closing time below also matched the displayed deadline saved in the exact status check. On the same job and at the same observation time, the public corrigendum check recorded three extensions and twelve results with no amendment. All times are IST in December 2026.

| GeM bid, final digits | Closes | Verified equipment and delivery | Status job | Corrigendum result |
| --- | --- | --- | ---: | --- |
| 8051265 | 3 Dec 15:00 | Pumps, Haryana | 1131 | Extension |
| 8258438 | 4 Dec 12:00 | Monitors, Chandigarh | 1132 | Extension |
| 8280209 | 7 Dec 17:00 | Ventilators, Chandigarh | 1082 | None |
| 8285478 | 8 Dec 17:00 | Monitors, Chandigarh | 1063 | None |
| 8287946 | 9 Dec 15:00 | C-arm, Chandigarh | 1129 | None |
| 8270154 | 9 Dec 16:00 | C-arm, Chandigarh | 1134 | None |
| 8315522 | 9 Dec 17:00 | Defibrillators, pumps and monitors, Himachal Pradesh | 1080 | None |
| 8216457 | 10 Dec 09:00 | Ventilators, Punjab | 1109 | Extension |
| 8267858 | 11 Dec 11:00 | Defibrillators, Chandigarh | 1135 | None |
| 8249367 | 11 Dec 18:00 | Monitors, Jammu and Kashmir | 1136 | None |
| 8303377 | 12 Dec 15:00 | Monitors, Jammu and Kashmir | 1137 | None |
| 8289539 | 14 Dec 18:00 | Pumps, Jammu and Kashmir | 1138 | None |
| 8129042 | 16 Dec 15:00 | Ventilators, Punjab and Jammu and Kashmir | 1139 | None |
| 8275287 | 17 Dec 18:00 | Ventilators, Jammu and Kashmir | 1140 | None |
| 8319460 | 26 Dec 16:00 | Pumps, Haryana | 1141 | None |

Job 1146 saved four published closing revisions for Raipur bid `GEM/2026/B/7942368`, on 6, 13 and 20 November and 3 December. The effective amendment was dated 19 November at 12:28:26. Both saved exact listings agreed on 3 December at 15:00. The corrigendum response SHA-256 was `e0d492a78675c6bc4ca998c7b2053e0dd6dd42f783900e6f5a9df4cb6113d43d`. The record stayed outside Verified Active with an independent GTE legal check pending and delivery outside the target regions. Jobs 1147 and 1148 recorded Financial Evaluation for reverse auctions 775309 and 775808, with parent bids 7966330 and 7991814. Both records remained outside the submission opportunities. Jobs 1149 and 1150 recorded `LISTING_UNCONFIRMED` on the two retried auctions. This review inspected the saved official evidence for these legal checks. [Dated procurement evidence and official links](phase9-evidence-resolution.md)

## Protected originals and independent restore

The complete 11:12 IST backup was `criticalcare-20261202T054230Z-711fb44b.tar.gz`, 373,564,016 bytes. Hashing the archive reproduced the retained receipt `afe2e954c00881c01e4b8e236d6e329ad4d13ed50950ca8c2679f5c9e42242fd`. The audit opened PostgreSQL repeatable-read, read-only transactions against both `criticalcare` and the standalone `criticalcare_recovered_b7f73657670a`. Both reported revision `0037_hll_listing_verification`. The first contained 280 tender rows and the second contained 269. The isolated database accepted its dedicated non-superuser recovery role with create-role, create-database, replication, inheritance and row-security bypass privileges all disabled.

| Independent check | Live store | Restored store |
| --- | ---: | ---: |
| Originals, each independently hashed | 556 | 545 |
| Bytes, each file length matched to its database row | 403,620,500 | 402,073,890 |
| Missing, extra, misplaced, symbolic-link or hash-mismatched files | 0 | 0 |
| File records without a tender-document or attachment reference | 0 | 0 |
| AIIMS Jammu institutional observations | 88 | 88 |
| AIIMS Jammu institutional scan pages | 0 | 0 |

Every restored digest and length remained present in production. All 545 restored files had distinct filesystem identities from their production counterparts. The recovered evidence directory `.runtime/recoveries/b7f73657670a/documents` and its containing recovery directory both had mode `0700`. SHA-256 over the sorted `digest`, space, decimal size and newline inventory was `bacf59e85e033b2dcaede90e535ed7a7a5cb4d6962dd55e440291549ecc2ea1c` live and `dba3f83e185104536bdeb3718b6fe445c0b4f0314404806bdd8821a347a61d5d` restored. All 88 Jammu rows matched across every one of the ten stored columns. The institutional source remained user-disabled, with zero planned and zero completed pages. The Jammu and Kashmir eTenders connector has a separate source identity.

## Dashboard access and attachment review

Next.js and FastAPI listened on `127.0.0.1:3001` and `127.0.0.1:8766`. Their working directories and the worker's working directory resolved to the Desktop checkout. The data and Unix socket directories resolved to this checkout and had mode `0700`. The dashboard and direct API returned identical register IDs and counts. The dashboard returned 400 for the old-port and unrelated Host headers. The API accepted a preflight from `http://127.0.0.1:3001` and returned 400 without an allowed-origin header for port 3000 and an unrelated origin. On a direct read of `/health` at port 8766, the local hostname check accepted a `localhost:8765` Host header and rejected an unrelated hostname. The audit used GET and OPTIONS requests.

The reviewer paged through both attachment lists via the dashboard. With page size 100, the full list returned 100, 100, 100 and 15 rows, followed by an empty page. The manual list returned 100, 100 and 83 rows, followed by an empty page. There were 315 and 283 distinct IDs, respectively. Every manual row had a next action. Recounting the individual reasons exactly reproduced the totals on every page.

| Manual review reason | Files |
| --- | ---: |
| Supporting terms need context | 235 |
| Missing purchased-item evidence | 34 |
| Unsupported document format | 6 |
| Incomplete or conflicting extraction | 5 |
| Restricted official access | 1 |
| Unread document pages | 1 |
| Material terms need confirmation | 1 |
| **Total** | **283** |

## Verification scope

Independent checks covered the saved original scan and scoped worker reports, current dashboard and API reads, all active evidence gates, the live and restored stores and all protected Jammu observations. The integration lead separately reported 501 passing backend tests, 12 passing browser tests, one skipped opt-in broad scan, and successful TypeScript and Next.js build checks. Portal interruptions, the partial source scopes and the open procurement evidence described above limit claims of discovery completeness.
