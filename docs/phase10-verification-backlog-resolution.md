# Desktop verification backlog follow-up

**Measured on 3 December 2026 at 15:14 IST.** The working application is [CriticalCare Desktop](http://127.0.0.1:3001) in `/Users/harshkhurdi/Desktop/critical-app`. The API listens on loopback port 8766. PostgreSQL 18.6 serves `criticalcare` through the Desktop instance's private `.runtime/pg-socket` on port 55432. The Documents application on port 3010 has a separate runtime and a different dataset.

## Before and after

| Desktop measure | 2 December, 21:30 IST | 3 December, 15:14 IST |
| --- | ---: | ---: |
| Discovered unique tenders | 279 | 279 |
| Equipment confirmed | 218 | 218 |
| Verified active | 15 | 14 |
| Awaiting Verification | 213 | 3 |
| Likely Active | 11 | 15 |
| Expired | 50 | 61 |
| Pending or running verification jobs | 0 | 0 |

The original 213 Desktop references were recovered from `.runtime/phase9-after.json` and joined to the current register by canonical UUID. The 279 discovered tenders and the separately excluded record all retained their original UUIDs. The 3 December drop in Verified Active reflects the 15:00 IST deadline for `GEM/2026/B/8051265`. The older 216-record figure was from the separate Documents database. [Desktop cohort with all 213 outcomes](/Users/harshkhurdi/Desktop/critical-app/docs/phase10-desktop-cohort-213.csv)

| Current disposition of the former 213-record cohort | Count |
| --- | ---: |
| Outside target regions | 133 |
| Human review | 18 |
| Likely active | 15 |
| Historical status unconfirmed | 13 |
| Expired | 10 |
| External block | 8 |
| Reverse auction | 8 |
| Non-qualifying | 3 |
| Awaiting verification | 3 |
| Published upcoming | 1 |
| Buyer clarification | 1 |
| **Total** | **213** |

## What changed

- The register assigns one primary disposition per candidate and shows supporting evidence separately. Each dashboard bucket matched its filtered rows. Insights and the register both show **3** Awaiting Verification, and **37** records have equipment linked to a verified target delivery location.
- Verify All Eligible Candidates, the workspace counter, and the worker reconciliation use the same selection rules. Automatic retries process just the latest eligible unfinished stages. Bulk retry and resume honor a later cancellation, portal restriction, or legal hold. Direct tender-specific controls remain available.
- The worker processed seven eligible jobs, IDs `1151–1157`. Six restored official open-status evidence and remain Likely Active because target delivery still needs evidence. The seventh reached the saved original without establishing an unambiguous qualifying item. A separate check of the Haryana monitor tender `GEM/2026/B/8033864`, job `1158`, reached GeM and returned a network error. The Desktop record retains historical status.
- The live workspace reports **0 eligible, 0 queued, and 0 running**. Verify All Eligible Candidates, Retry Eligible Failures, and Resume Incomplete each returned zero eligible and zero queued.
- The production build, **502 backend tests**, and **12 browser tests** passed. The opt-in browser test that starts a real Deep Scan was skipped. The Desktop dashboard passed all 10 readiness checks and the scheduled scan remained off.

## Outstanding evidence

| Awaiting Verification | Last observed evidence gap |
| --- | --- |
| `GEM/2026/B/8339337` | The saved original did not establish a qualifying item. Official status and target delivery remain unverified. |
| `GEM/2026/B/8226900` | The GeM Global Tender Enquiry still needs confirmed equipment, delivery and authoritative status evidence in Desktop. |
| `HLL/CMO/HCD/NE-MGPS/HP/26-27` | The current Desktop record lacks verifiable qualifying item, delivery, official closing time and status evidence. |

The Desktop tracker still shows 13 partially covered sources. Its saved comprehensive scan has 27 unfinished checkpoints from the previous phase. The register has 18 human-review records and one buyer-clarification case in addition to the three above. [Connector progress](/Users/harshkhurdi/Desktop/critical-app/docs/phase9-source-completion.md)

## Data preservation

A pre-start PostgreSQL dump was created using the Desktop socket and passed the archive listing check. An independent check verified the original 556-file manifest and all 557 current file hashes against the Desktop database. Verification added the official original for `GEM/2026/B/8339337`. All 88 observations from the disabled direct AIIMS Jammu connector matched their previous record digest, and the connector has zero scan pages. [Desktop backup](/Users/harshkhurdi/Desktop/critical-app/.runtime/backups/pre-desktop-verification-20261203T094047Z.dump)

[Full updated Desktop implementation prompt](/Users/harshkhurdi/Desktop/critical-app/docs/phase10-full-verification-prompt.md)
