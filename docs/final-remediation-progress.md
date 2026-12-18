# CriticalCare master remediation

## Baseline and preservation

Measured from the private Desktop database on 12 December 2026 at 19:02 IST, before implementation. Only PostgreSQL was running. The scan schedule was off and no worker heartbeat was present.

| Measure | Baseline |
| --- | ---: |
| Canonical tender IDs | 444 |
| Discovered tenders | 443 |
| Confirmed equipment | 283 |
| Verified target delivery, any documented line | 60 |
| Qualifying equipment matched to target delivery | 46 |
| Verified Active | 6 |
| Verified Upcoming | 0 |
| Awaiting Verification | 13 |
| Unknown deadline | 77 |
| Unknown delivery geography | 163 |
| Eligible retryable verification stages | 0 |
| Dashboard expired with stored official status open | 120 |
| Source requirements / registered sources | 91 / 51 |
| Manual / partial / validated automated | 22 / 32 / 9 |
| Dedicated scope missing / permission required / unavailable | 6 / 9 / 1 |
| Saved source observations | 20,523 |
| AIIMS Jammu observations retained | 456 |
| Completed checkpoints, all scans | 3,414 |
| Comprehensive checkpoint | 594 / 678 |
| Held hosts / unresolved assistance | 7 / 4 |
| Protected originals / checksum or byte-length failures | 845 / 0 |
| Protected document bytes | 589,803,421 |
| Private database bytes | 80,287,423 |

The expiry change from the earlier audit is time-driven. The dashboard and verification baselines were read from `read_overview`, `gap_report`, and `eligible_stages` against the same read-only snapshot. The expiry comparison joins the dashboard's effective disposition and the raw tender status by canonical ID. The source counts come from `read_source_requirements`. Preservation baselines include table-row fingerprints for all observations and completed scan pages, tender-document associations, and registered protected-file digests. SHA-256 and byte length were checked against every protected file.

- [Baseline snapshot](../.runtime/master-remediation-before.json) and [integrity summary](../.runtime/master-remediation-integrity-before.json)
- [Baseline database backup](../.runtime/backups/before-master-remediation-20261212T133131Z.dump) and [verified archive listing](../.runtime/backups/before-master-remediation-20261212T133131Z.dump.contents)
- Backup SHA-256 `ced3f1be1109a8f8d9b6a4dc0710b1b9d8a31fa83da23f377c3a57b743602c5e`
- Schema at baseline `0039_jammu_listing_recheck`. Saved pre-remediation suites passed 658 backend and 14 browser tests. The optional live browser scan was skipped in that run.

## Implemented and validated

- Dashboard, API, CSV and Excel use the same evaluated tender register. Exports retain the last observed official status, verification date and legal evidence separately. A stale selection returns a refresh message. Regional filters, quantity breakdowns and exports use matched equipment and consignee lines.
- Comprehensive regional previews expose the exact planned buyer, category, consignee and institutional routes, access status and saved checkpoints. The local app showed previews for all six regions. The Punjab preview included 89 initial pages across seven sources. Counts can grow as an official register reports more pages.
- Data availability, worker heartbeat, scan readiness, and the scheduler state are separate. The Python worker and local database ran together after migration. The schedule remained off. The restored database correctly reported data available and scanning unavailable without a worker.
- Portal holds show the affected host and checkpoints. Authorized revalidation can check one supported public listing and grants limited, expiring access to the exact route. Local tests cover lease release, expiry and refusal. No publisher granted a new authorization during validation, and no live challenge response or session credential was transferred.
- Verification retries and Verify Closest are chosen from the same eligible evidence stages and official publishers. An inaccessible mirror no longer blocks an independently permitted original. Failed retries retain unresolved material, identity, and other legal holds. A newer official withdrawal removes the tender from active eligibility, and an official amendment changes the closing instant without deleting a published future opening.
- Direct AIIMS Jammu retrieval is disabled. The archived observations, documents and checkpoint history remain available. Independent GeM and CPPP routes still require their own official evidence.
- The pre-change backup restored all 444 tender IDs in an isolated database. The final migration and the app's health checks ran successfully on the restored copy. The private application database then upgraded to schema `0043_submission_safety`. [Restore log](../.runtime/master-restore-final.log)

## Procurement evidence and source decisions

- [Record-by-record evidence review](master-remediation-evidence.md) covers the 13 records that began in Awaiting Verification, the 22 exact future-deadline records with unknown delivery, and the surrounding unknown-deadline and delivery cohorts.
- [Source feasibility and access outcomes](master-remediation-sources.md) covers the 22 manual-only requirements, six missing dedicated scopes, nine permission-required alternatives and GMSH-16. The [full 91-requirement inventory](criticalcare-source-completion-inventory.md) retains original validation dates and publisher routes.
- The Chandigarh ESIC procurement `GEM/2026/B/8275270` gained an equipment-specific delivery match and met Verified Active status. All four monitors go to Ramdarbar. At the same time, `GEM/2026/B/8329364` left Verified Active, so the total alone does not show the new opportunity.
- Replayed protected originals established an outside-target destination for the Karnataka C-arm and the official postcode cohort. The five-line SMGS Hospital procurement delivers consumables to Jammu. Geographic confirmation does not change which equipment qualifies. A separate protected-document replay established 20 monitors at AIIMS Raipur and seven infusion pumps across two Puducherry consignees. Both are outside the target regions.
- The HITES Jhajjar package still needs exact lot handling in the app. The two lot references retain separate official published dates and equipment quantities. The older HITES archive review of group 1061 remains intact. Chamba still needs the C-arm original, BOQ and latest applicable corrigendum. The published close is shown separately. Kichha's 109-pump deadline elapsed and buyer clarification remains required for the revised technical and service terms.
- AIIMS, ESIC, TMC and other protected publications can still contribute through independent permitted routes. No manual or permission-required scope was promoted merely because a buyer or city filter was configured.

## Local operations and limitations

- Open [CriticalCare](http://127.0.0.1:3001) and review Scan Monitor before launching another Comprehensive run. A new run sees a new date window. Reuse the unfinished page controls for an existing run when the saved route remains valid.
- For CAPTCHA and access holds, use the official visible portal or authorized standalone import and retain the exact tender and evidence. Closing an assistance task does not release a host restriction. Live same-session continuation has no validated publisher-supported route for this run.
- Source monitoring should distinguish completed-empty pages, deferred work, rate or network failures, changed page sets and publisher restrictions. The separate prior HLL 8/8 run did not fill the older Comprehensive HLL gaps.
- Remaining technical work includes resumable long HLL legal lookups across page leases, deeper attachment/OCR continuation on source-specific originals, and finer retender, reverse-auction and legal-stage evidence coverage where official records exist. Actual Mac sleep and power-off execution were not part of live validation.
- No separate lint script exists in the current project. The existing static checks use TypeScript, the production build and the Python test suite. Performance instrumentation records network, parse, extraction, OCR, classification, geography, legal and database events. The Insights screen measures verification queue wait from job creation to first execution. Scan and attachment queue wait have no separate duration measurement. The run provides measurements for its sampled stages. It does not establish a long-term performance trend.

## Final live measurements

Measured at 10:17 IST on 14 December 2026. The [baseline](../.runtime/master-remediation-before.json) and [live results](../.runtime/master-remediation-after.json) retain the individual records, source routes, file fingerprints, export checks, scan outcomes and verification receipts.

| Measure | 12 December baseline | 14 December validated |
| --- | ---: | ---: |
| Canonical tender IDs | 444 | 444 |
| Discovered tenders | 443 | 443 |
| Tenders with confirmed qualifying equipment | 283 | 283 |
| Any verified target consignee | 60 | 62 |
| Qualifying equipment matched to a target consignee | 46 | 47 |
| Unknown delivery geography | 163 | 140 |
| Dashboard unknown deadline | 77 | 76 |
| Verification report unknown deadline | 77 | 77 |
| Conflicting deadlines reported as such | 2 | 40 |
| Verified Active | 6 | 6 |
| Verified Upcoming | 0 | 0 |
| Awaiting Verification | 13 | 12 |
| Elapsed bids with stored open status | 120 | 121 |
| Eligible retryable, queued or running verification jobs | 0 | 0 |
| Registered procurement sources | 51 | 51 |
| Source requirements | 91 | 91 |
| Validated within an automated scope | 9 | 10 |
| Partial automated scopes | 32 | 30 |
| Shared publications | 12 | 12 |
| Manual-only requirements | 22 | 22 |
| Dedicated scopes missing live validation | 6 | 6 |
| Permission-required / temporarily unavailable | 9 / 1 | 9 / 1 |
| User-disabled source scope | 0 | 1 |
| Held hosts / outstanding CAPTCHA tasks | 7 / 4 | 7 / 4 |
| Comprehensive pages completed / planned | 594 / 678 | 671 / 744 |
| Comprehensive pages still unfinished | 84 | 73 |
| All completed page checkpoints | 3,414 | 3,501 |
| Source observations | 20,523 | 20,702 |
| Direct AIIMS Jammu observations | 456 | 456 |
| Protected originals / failed integrity checks | 845 / 0 | 845 / 0 |
| Protected tender-document associations | 836 | 838 |
| Attachment reviews in manual state | 287 | 287 |
| Manual attachment reviews needing OCR / pending extraction | 1 / 7 | 1 / 7 |
| Processed and extracted attachment reviews | 32 | 32 |
| Protected document bytes | 589,803,421 | 589,803,421 |
| Private database bytes | 80,287,423 | 81,393,343 |
| Passing isolated backend tests | 658 | 676 |
| Passing browser tests | 14 | 17 |

A total of 23 distinct tender destinations were resolved through protected-original replay. There are two newly confirmed target-region deliveries. Only the Chandigarh monitors qualify as tracked equipment. The replay also ruled out 21 destinations outside the target regions. The attachment review queue had no new automatic completions in this run. Local original replay and attachment recovery are different workflows.

The dashboard now presents Chamba's official published window, so its dashboard unknown-deadline count fell by one. The absence of an exact original and BOQ keeps the corresponding verification case unresolved. The gap report also moved 38 previously reported exact times into conflicting. It retains the source clock under review and withholds it as the effective deadline.

HITES reached validated coverage for its observed public current register, scoped archive searches and document listings. The classification does not certify all archive pages, every linked document, delivery evidence or current legal status. AIIMS Jammu moved from partial into user-disabled, which explains the other decrease in partial automation. No manual-only or dedicated scope was promoted. The planner showed starting-page counts of 89 for Punjab, 17 for Chandigarh, 32 for Haryana, 60 for Himachal Pradesh, 43 for Jammu and Kashmir, and 51 for Uttarakhand. Those are plan counts, with shared routes counted in each applicable region.

The six Verified Active records were four in Chandigarh and two in Jammu and Kashmir at the snapshot. Punjab, Haryana, Himachal Pradesh and Uttarakhand had zero in the current register, with source coverage still incomplete. The verified Chandigarh addition replaced one active bid whose deadline elapsed at 20:00 IST on 12 December.

### Comprehensive and focused HITES scan outcomes

| Remaining scope in the original Comprehensive run | Outcome |
| --- | --- |
| CPPP and ePublishing | Four pages on a shared host with an access-denied hold |
| Chandigarh eTenders | Three pages access denied |
| Haryana eTenders | Five pages access denied |
| Punjab, Himachal Pradesh, Jammu and Kashmir, and Uttarakhand eTenders | Four, six, three and ten pages respectively held for CAPTCHA |
| GeM | 461 of 479 pages completed. Sixteen connection failures and two removed result pages in elapsed closing windows. Those two old windows were retained in the historical report. |
| HITES | 22 of 36 pages completed. One changed current result set and 13 deferred checkpoints. After a timed-out attempt, the controlled next-day resume added eight valid pages. A separate scan rebuilt the changed current listing and committed all 10 new scoped pages. |
| HLL | Seven of ten pages completed. Pages 8 and 9 failed parsing in the old plan, leaving one archive page deferred. The earlier separately validated current-register scan remains distinct. |
| AIIMS Jammu | Two completed historical pages and three deferred pages excluded under the current direct-source policy |

The 594 starting completed pages stayed intact. The original run added 77 completed checkpoints, including UHSR's 18 of 18 result pages and additional official pagination. It now has 66 more planned pages than at baseline. Forty-one completed pages recorded an explicit zero result count. The focused HITES current-register scan has its own 10 completed checkpoints under ID `253d2a41-518a-4004-9c62-404c4420b75e`.

### Production checks and independent review

- Live CSV and Excel each contained the same 444 rows and used the dashboard's effective disposition. All 121 elapsed bids with a stored open status exported the effective status `expired`, with the raw open observation preserved separately. [CSV](../.runtime/master-live-export.csv) · [Excel](../.runtime/master-live-export.xlsx)
- Verified all 444 starting IDs, 20,523 observation fingerprints, 3,414 completed checkpoint fingerprints, 836 document associations and all 845 protected originals. The checksum and byte-length validation returned zero failures. The protected evidence remained in use on the private Desktop database.
- The independent GPT-6.3 Astra Max review checked status and legal consistency, digest-bound delivery, portal and worker readiness, and file preservation. The review identified and verified fixes for legal holds after failed retries, restricted linked publishers, Verify Closest admitting held records, conflicting deadlines appearing exact, and stale stored consignees after replay. Its persisted delivery check confirmed 20 Raipur monitors, seven Puducherry pumps in two allocations, and the nonqualifying Jammu consumables purchase.
- Latest suites passed 676 backend tests and 17 browser tests. The optional browser-triggered broad Deep Scan was skipped to avoid opening a second live multihost run. The authorized live Comprehensive recovery and scoped HITES confirmation covered the real worker path. Earlier assertions exposed stale fixtures and an intermediate suite was interrupted by the PostgreSQL restart. The clean final run completed after the restart. [Backend](../.runtime/master-regression-stable.log) · [Browser](../.runtime/master-browser-dec14.log) · [TypeScript](../.runtime/master-typecheck-final.log) · [Production build](../.runtime/master-build-final.log)
- Insights returned 1,435 measured verification queue waits, 69 spreadsheet extraction samples, 283 OCR samples and 28 independent legal verification samples in the selected 30-day view. These are aggregate runtime observations, with differing stage counts and no claim of trend.

## Open work by dependency

| Dependency | Current limit and next evidence needed |
| --- | --- |
| Internal engineering | Extend `auto_verify_sources.py`'s long HLL legal lookup with durable page-by-page progress under worker leases. Add a dedicated current-register reconciliation action for partial runs in `scans.py`, so a changed HITES result set can be relaunched from the UI with the original scan relationship visible. Finish narrower OCR continuation where the saved file and page support it. |
| External access | Keep the seven hosts held. Punjab, Himachal Pradesh, Jammu and Kashmir and Uttarakhand have outstanding manual challenges. CPPP/ePublishing, Chandigarh and Haryana returned denial. Use independently permitted official publications or manually obtain the exact evidence through the publisher. [Access runbook](operations-runbook.md) |
| Official procurement evidence | The [case ledger](master-remediation-evidence.md) lists Chamba's original and BOQ, separate HITES Jhajjar lot dates, Kichha clarification, the unresolved HLL and SKIMS originals, and the auction and retender cases that require exact dated evidence. |
| Routine operations | Refresh expiring official status, review eligible failures in Scan Monitor, update source access decisions from publishers and keep verified backup copies. The local schedule is off. |

The application supports daily local review, exports, evidence inspection and permitted scans. Remaining publisher coverage and procurement evidence keep the full remediation assignment open.
