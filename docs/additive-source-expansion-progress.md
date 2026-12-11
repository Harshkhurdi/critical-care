# Additive source expansion progress

## Selected instance and starting baseline

The selected checkout is `/Users/harshkhurdi/Desktop/critical-app` on the initial `main` branch. The Desktop launcher specifies Next.js at `127.0.0.1:3001` and FastAPI at `127.0.0.1:8766`. Its PostgreSQL 18.6 database is `criticalcare`, using libpq configuration `postgresql+psycopg:///criticalcare`, role `criticalcare` and the private `.runtime/pg-socket` on port 55432. The runtime, stored documents, managed downloads and backups are `.runtime`, `.runtime/documents`, `.runtime/downloads` and `.runtime/backups`. The Dashboard, API, worker and PostgreSQL were stopped at the initial check. PostgreSQL alone started for the baseline. The separate Documents checkout was outside the task.

Measured 3 December 2026 at 20:13 IST through the selected database and application's read-only API code.

| Measure | Before |
|---|---:|
| Discovered | 293 |
| Confirmed equipment | 228 |
| Equipment with confirmed target delivery | 38 |
| Any confirmed target delivery | 47 |
| Unknown delivery | 57 |
| Verified Active | 16 |
| Verified Upcoming | 0 |
| Published Upcoming | 1 |
| Awaiting Verification | 3 |
| Eligible, queued, running verification jobs | 0, 0, 0 |
| Dashboard deadline unknown | 20 |
| Validated automated scopes, partial automated scopes | 9, 14 |
| Manual-only requirements, registered manual-only statuses | 32, 19 |
| Permission-required requirements | 9 |
| AIIMS Jammu observations | 88 |
| Stored document hashes | 571 |
| Prior comprehensive scan completed, failed, deferred | 249, 21, 6 |
| Backend suite | 502 passing |

The schedule was off with Quick selected at 09:00 Asia/Kolkata, and no due or enqueued slot. There was no active or paused scan. The 88 saved historical institutional observations had digest `913b685ed2cc38a5c80eac9839f5662c` over all original row fields ordered by ID. An archive listing check passed for the new [Desktop PostgreSQL backup](/Users/harshkhurdi/Desktop/critical-app/.runtime/backups/pre-additive-source-expansion-20261203T144218Z.dump). The existing 27 unfinished checkpoints are in run `5d401632-eb0e-4957-b285-91856b6408bb`.

## Active workstreams

- Punjab and Haryana. Expand institutional HTML, audit official limitations and validate PHSC, HLL Bathinda, and HITES Jhajjar historical evidence.
- Jammu and Kashmir, Chandigarh, Himachal Pradesh and Uttarakhand. Check official manual routes individually and add narrowly reviewed direct registers and archive continuation.
- National and manual inventory. Add HITES public current and scoped archive discovery, verify exact first-party buyer mappings and check remaining manual and permission-required entries.
- AIIMS Jammu and integration. The application HTTP client retrieved four official tender and quotation registers, including their linked archives, on 3 December. The old Open Tenders New route returned display-only placeholder download links. Isolated PostgreSQL validation follows before any production scan.

## Resume point

Run the scoped worker validation against reviewed official pages in the isolated PostgreSQL test database. Confirm source observation, identity, original document, verification job, API and dashboard effects. Resolve failures before activating scoped Desktop collection. Keep the normal schedule off and preserve completed checkpoints. Full regional reports and preserved-data checks follow the live measurements.

## 4 December live validation

The Desktop restarted at 08:36 IST. The existing worker started scoped Comprehensive run `f4989485-c212-49ca-8953-c6f6d5d5e780` at 08:37 IST with the global schedule off. The first measured scan checkpoint snapshot showed 413 AIIMS Jammu listing observations across its four registers, 195 KCGMC records, 152 NHM Jammu and Kashmir observations, and verified zero-candidate listing results from several other institutions. GMC Srinagar returned an HTTP error on this Desktop run. Earlier isolated checks and current Desktop outcomes are recorded separately.

The backend suite passed 531 tests and the live browser regression suite passed 12 tests, with the opt-in broad external scan skipped. The independent Astra Max review identified forward/reverse CPPP ownership, orphaned amendments, source readiness and HITES partial document-pipeline defects. Fixes are being retested while the already-running Desktop scan continues under its current worker process. A running scan will reach its own terminal state before the services reload these changes.

Regional source evidence and the starting manual and permission inventories are in the [Punjab and Haryana review](additive-expansion-punjab-haryana.md), [Jammu and Kashmir, Chandigarh, Himachal Pradesh and Uttarakhand review](additive-expansion-jk-chd-hp-uk.md), and [manual and national review](additive-expansion-manual-and-national.md).

## 4 December 15:25 IST checkpoint and recovery

The original Desktop scope settled at 15:22 IST, completed 240 of 255 checkpoints, and preserved all pre-existing protected data. The team independently verified 88 historical Jammu observations, 571 protected hashes and file sizes, 1,271 full completed checkpoint rows, and 294 pre-existing tender UUIDs. Of the 72 additional candidates measured, four were early HITES HTML placeholders from the pre-fix worker. The current job-claim logic acquires a newly attributable PDF without replacing older job records. The independent isolated audit verified this scenario for a queued job and a separate previously settled unsupported job.

The lead reloaded the selected Desktop stack after the run settled. Remaining actions are to finish exact HITES/GMC Srinagar recovery, validate newly reviewed Bilaspur, Rishikesh and ICMR scopes, repeat the newest AIIMS Jammu source checks where code changed, and update measured results. Baseline and latest machine-readable measurements live in the selected private runtime. [Current measured results and change-preservation report](additive-source-expansion-results.md)

## 4 December post-reload work

- The exact resume action recovered all remaining eligible HITES and GMC Srinagar checkpoints in the first run except the original HITES Haryana parser failure. The identified-client result later showed an official legacy `TA008` identifier among 58 Haryana archive rows. The adapter now recognizes that bounded issuer format.
- The original Jammu and Kashmir state portal timed out again on direct application-client validation. Its two old Comprehensive timeout checkpoints remain recorded alongside the older maintenance-affected sources.
- At 15:31 IST, follow-up scope `70f0042a-34bc-474c-bdcf-c4d7e66e0ff7` queued 19 starting checkpoints covering the revised Jammu register check, HITES current/Haryana/Jhajjar/Bathinda routes, Bilaspur archive and PAC routes, Rishikesh register additions, and six ICMR title searches. The app continues to use the separate standard worker and the schedule remains off.
- The latest completed isolated suite reported 547 passing backend tests. The live browser suite reported 12 passing tests and one opt-in broad scan skipped. TypeScript passed. The independent audit reported 71 passing targeted tests and verified both outstanding legal and HITES job-recovery scenarios.

## 5 December settled verification

The following work survived the interruption and settled on the selected Desktop database. The first controlled run completed 272 of 273 checkpoints after exact recovery. The corrective follow-up completed all 60 checkpoints. The 08:32 IST snapshot measured 368 discovered candidates, 231 confirmed equipment, 13 Verified Active, 449 Jammu observations and 630 protected files. No newly added tender was Verified Active, and no verification work remained eligible, queued or running at that check. The original baseline artifacts and schedule matched again. The PostgreSQL suite passed 548 tests. A separate normal browser check rendered the updated source evidence and Scan Monitor and confirmed ten ready checks without uncaught browser errors. The full browser suite was rerun with its issuer lookup scoped to the source row because the live register now also shows the buyer name on real tenders.

Three legacy HITES candidates still had publication-only base URLs at the 08:32 measurement. Their exact available document lists and official file access were checked for final individual dispositions. The eight older national and state entry routes were rechecked and still had access blockers. [Settled results](additive-source-expansion-results.md)

## 5 December final measured checkpoint

The two exact HITES file checks completed, and the historical Jhajjar record’s targeted verification saved its primary and 12 related official files. One older HITES group remains HTML-only because the publisher grouped separate bid originals in a ZIP that requires per-lot identity and provenance handling. At 08:40 IST the Desktop had 368 discovered candidates, 231 equipment-confirmed candidates, 38 confirmed items tied to regional delivery, 13 Verified Active, 449 Jammu observations, and 643 protected files. There was no eligible, retryable, queued or running verification job. The selected app is running at port 3001. The global schedule is off. The final suites passed 549 backend tests, 12 browser tests, and the TypeScript check. All original preservation checks passed again. The separate scope records and exact still-blocked routes are in the [results and change-preservation report](additive-source-expansion-results.md).
