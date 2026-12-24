# CriticalCare resilience upgrade

## Preservation

The pre-change Git checkpoint contains all 93 tracked and untracked working-tree changes. Its safety branch is `safety/pre-resilience-upgrade` in `.runtime/git-baseline-9UmNsEjO`, at commit `5e5c3d88c6678b2567f77a332072b4270b1f5a91`. The project branch and index were left as found.

The private PostgreSQL 18 cluster was cleanly shut down. The backup is `.runtime/backups/pre-resilience-upgrade-20261215T054327Z-pg18-cluster.tar.gz`. Its SHA-256 is `74a720571db98e0f60134745b911d4cc6877cd28b2ed6149a3ade08db156f24d`. PostgreSQL checked 53,164 pages with zero checksum failures. Archive validation passed. A separate comparison confirmed that all 4,783 PostgreSQL files still match the archive byte for byte.

All 845 protected originals match the digests and byte lengths in the December 12 PostgreSQL inventory. The comparison covered 589,803,421 bytes with zero missing files, unexpected files, SHA-256 failures, or byte-length failures.

## Source and workflow changes

| Scope | Change | Evidence available |
| --- | --- | --- |
| Public HTTP | Bounded gzip and deflate, up to three verified same-host HTTPS GET redirects, and exact-host robots and CA configuration | Local transport tests. Publisher access remains subject to the route policy. |
| NIC and eTenders | CAPTCHA and qualifying access denials have an exact checkpoint and method. Operators can test supported public GET routes or complete human verification in a temporary Chrome window. The continuation review tightened migration 0044 so that ambiguous legacy failures never remove host-wide restrictions. | The December 12 snapshot has seven legacy host holds and matching listing failure events, but those events do not by themselves establish whether the refusal was route-specific. Migration SQL generated; an isolated migration is still required. |
| GMSH Sector 16 and SLBS Nerchowk | Direct listing parsers are registered. The source catalog can schedule them subject to verified robots and TLS. | Official public layouts and fixture checks. No successful connection from the application in this session. |
| NHM Himachal and MAMC Agroha | Direct listing parsers are registered. The catalog retains manual access because the app previously received HTTP 403 at their robots endpoints. | Official public layouts and fixture checks. Prior restrictions are retained. |
| GMC Hamirpur, defence eProcurement, and IREPS | The existing manual workflow remains available. | No reviewed assisted listing adapter for these sites. |
| Institutional mirrors | Expanded mapped NIC branches and documented named or geographic GeM scopes. Configured scopes and observed results remain separate in the coverage matrix. | Official publisher listings and connector fixtures. |
| HLL | Published pagination controls the register checkpoints. Legal verification stores bounded page and detail progress between worker leases. | The current official register has seven pages. URLs for pages 8 and 9 returned the last page in the publisher check. [HLL tenders](https://www.lifecarehll.com/tender) |
| HITES | Changed registers can restart from a reviewed base page in a follow-up linked to the original scan. Verified first-party schedules can add published lot dates with their own provenance. | Offline parsing found five explicit lot IDs in the retained 2026 Jhajjar package, including 15 monitors and 10 ventilators. A database run is still required to verify persistence. |

Publisher-restricted direct routes have default-off operator preferences. An enabled preference still requires a reviewed direct adapter and permission for the applicable route. The new controls are described in the [operations runbook](operations-runbook.md).

## Before and after measurements

The last live measurement recorded here is the December 14 snapshot. Its counts are historical and cannot establish current bid eligibility. The stopped production cluster was preserved while the upgrade was developed. Its PostgreSQL service, isolated replay, and current live coverage were unavailable in this session.

| Measure | December 14 snapshot | After this upgrade |
| --- | ---: | --- |
| Canonical tenders | 444 | Cluster files matched pre-change copy |
| Source observations | 20,702 | Cluster files matched pre-change copy |
| Protected originals | 845 | 845 verified against saved manifest |
| Manual-only requirements | 22 | Awaiting live coverage check |
| Manual attachments | 287 | Awaiting isolated worker replay |
| Unknown delivery | 140 | Awaiting isolated worker replay |
| Unknown deadline on dashboard | 76 | Awaiting isolated worker replay |
| Conflicting deadlines | 40 | Awaiting isolated worker replay |
| Verified Active | 6 | Awaiting isolated worker replay and live verification |

| Region | Verified Active on December 14 | After this upgrade |
| --- | ---: | --- |
| Punjab | 0 | Unmeasured |
| Chandigarh | 4 | Unmeasured |
| Himachal Pradesh | 0 | Unmeasured |
| Jammu and Kashmir | 2 | Unmeasured |
| Haryana | 0 | Unmeasured |
| Uttarakhand | 0 | Unmeasured |

The milestone and integrity figures for December 14 come from [the prior remediation report](final-remediation-progress.md). The December 12 logical dump was separately inspected and contains 444 canonical tenders and 20,523 observations.

## Attachment replay

The offline replay used the December 12 logical snapshot, checksum-verified protected originals, and retained page checkpoints. It ran with fresh OCR disabled. The parser read all 279 previously extracted manual attachments with zero digest or parsing failures. It identified 136 files with potentially attributable supporting evidence and one BOQ purchase candidate. The other 142 require review. The replay wrote no attachment state or tender fields. Worker promotion, deadline resolution, and active eligibility still need measurement on an isolated database.

| Remaining review reason in offline replay | Files |
| --- | ---: |
| Missing scope | 83 |
| OCR required for the available evidence | 45 |
| Parent mismatch or ambiguous parent | 11 |
| Incomplete or conflicting extraction | 2 |
| Independent official alternative required | 1 |

## Continuation and independent review (17–18 December 2026 IST)

The continuation did not change the private production database or run an official-source scan. The lead integrated bounded changes from the assigned Sol implementation/test agents and received an independent Astra Max review, including a final read-only integration pass.

### Corrections made

- Migration `0044` retains legacy host gates and only backfills explicitly recorded, attributable route restrictions. A historical `page_failed` event does not distinguish a listing refusal from robots or a whole-host legal restriction. A fresh migration is required; if the earlier draft of `0044` was applied elsewhere, its prior cleared host gates need separate provenance review.
- The HLL verifier, scanner and recovery planner share exact current-register GET holds, including legacy keys for the same URL. The verifier resumes durable page/detail progress. A short non-final page is rejected instead of creating a falsely complete result. The scanner checks exact current-register detail holds and its existing leases before each detail request; fresh refusals attach to the actual detail. Archived HLL detail URLs use a distinct reviewed URL shape.
- HITES scanner lease, planner, source activity and health reporting use the actual API host, while maintaining the original public URLs and legacy access gates. A historical Jhajjar archive matching operation needing separately leased GeM originals now returns a review requirement instead of executing unleased requests. This is intentionally not counted as archive completion.
- Exact scoped retry eligibility survives a change from access denial to CAPTCHA and subsequent clearance, without clearing a different route or hard host restriction.
- Explicit lot schedules retain their issuer lot IDs; an exact date can fill an unknown deadline, or a clock can refine a matching date, without replacing another lot's evidence or an already established conflicting deadline. Ambiguous lot status and amended dates are retained for review and cannot automatically change the parent legal status or date. A failed extraction replay no longer overwrites earlier successful digest-shared document findings.
- HITES reconciliation previews distinguish a changed result set from a comparison, and three mocked browser scenarios cover sibling hold separation, human confirmation and follow-up scan lineage. The assisted browser checks decoded response size before rendering and disposes buffers promptly. Playwright still buffers each request first; **a streaming download limit is not established**, and the real assisted-browser flow has not been validated in this session.

### Measured checks

| Check | Result |
| --- | --- |
| Backend suite with external Python socket and DNS guard | 559 passed; 141 PostgreSQL-gated skipped; 3 native-cluster tests deselected after the earlier shared-memory setup errors |
| Frontend ESLint, TypeScript, production Next.js build | Passed |
| New frontend Playwright scenarios | 3 discovered; browser execution blocked before page mount by Mach port permission failure |
| Alembic revision and offline SQL | Single head `0046_hll_listing_progress`; upgrade from `0043` rendered successfully; not executed against a database |
| Protected originals | 845, 589,803,421 bytes, zero missing/unexpected files or SHA-256/length failures |
| Production PostgreSQL offline checksums | 53,164 blocks, zero bad checksums; server remains stopped |
| Physical backup archive | SHA-256 matches preservation baseline; extracted isolated copy also passed all 53,164 page checksums |
| Isolated PostgreSQL startup | Failed at `shmat` with `Operation not permitted`, both copied and restored cluster attempts |
| Independent final review | No fatal integration defect found by static/fixture inspection. Does not substitute for a PostgreSQL or browser run. |

Evidence logs: `.runtime/resilience-verify-20261217-122203/backend-offline-final.log`, `protected-integrity.json`, `original-pg-checksums.log`, `backup-sha256.log`, `upgrade-0043-to-head.sql`, and `isolated-runner-final.log` within the same directory. The restored cluster startup diagnostic is `.runtime/resilience-local.G9IcuC/postgres.log`.

### Remaining readiness gate

`scripts/verify_resilience.sh` is a new local-terminal validation entry point. It verifies the pinned physical archive, restores into a separate private directory, verifies the copied PostgreSQL block checksums, starts only the isolated Unix-socket cluster, fingerprints preserved records before/after migration, checks the local API without launching the worker, and runs the full backend fixtures using `criticalcare_test`. The archive and checksum phase was tested successfully; migration, API and database fixture execution cannot yet be credited because this session cannot allocate PostgreSQL shared memory. See the [operations runbook](operations-runbook.md) for the command. Current source coverage, actual lot deadline persistence, attachment promotion, live worker readiness and Verified Active counts remain unmeasured after the upgrade. Do not migrate the production cluster until the isolated validation passes.

## Phase 0 isolated terminal run (18 December 2026 IST)

The operator ran the pinned verification command in an ordinary macOS Terminal. The archive passed SHA-256 verification, the copied PostgreSQL 18 cluster started on a private Unix socket, and the restored schema began at `0043_submission_safety`. The migration runner and source catalog completed; all five preservation fingerprints matched. The API smoke checks returned HTTP 200 for `/overview`, `/coverage/sources`, `/coverage/matrix`, `/portal-holds` and `/scans/plan?mode=quick`. The health check confirmed saved data and schema availability against the sole migration head, `0046_hll_listing_progress`.

| Check | Measured result |
| --- | --- |
| Restored cluster before startup | 53,164 blocks; zero bad checksums |
| Record preservation | All five before/after fingerprints matched |
| Full guarded database-backed test run | 694 passed, 9 failed, zero skipped (64.14 seconds) |
| Restored cluster after shutdown | 57,987 blocks; zero bad checksums |
| Production cluster | Still stopped, original checkpoint `4/C0FC538` |

Evidence: `.runtime/resilience-local.PhrJgs/pg-checksums.log`, `before-schema.txt`, `before.sha256`, `after.sha256`, `api-smoke.log`, `backend-tests.log` and `postgres.log` in that directory. The operator's independent terminal run removes the original shared-memory blocker for the isolated cluster, but exposes real baseline test failures. The full suite must pass before any production migration or new feature work.

Bounded Phase 0 repairs address direct opt-in admission, diagnostics for previously queued disabled Jammu checkpoints, and two revalidation guards whose empty-row truthiness could miss an existing cooldown or independent listing hold. The attachment, verification, scan-preview and scan-resume regressions now test the current route-specific access model, hard host restrictions, protected original reuse and explicit request pacing. The historic Jammu ingestion fixtures enable the archived adapter and direct preference only within their synthetic test records; production remains archive-only. Two new database-backed regression tests cover admission and independent listing hold enforcement. These are baseline repairs, not the planned new scan or assisted-browser workstreams.

The guarded offline suite after these changes completed with **559 passed, 143 database-dependent skips, 3 native PostgreSQL-cluster tests deselected, zero failures**. Evidence: `.runtime/baseline-stabilization-offline.log`. This is not a substitute for the isolated PostgreSQL rerun. Ruff could not be obtained offline because the pinned wheel is absent from the local cache. No live publisher, production migration or backlog replay has been performed.

An independent GPT-6.3 Astra Max read-only review found no blocking issue in the baseline diff. It verified the nine changed Python files parse, checked the admission, scoped-hold and pacing semantics, and confirmed the regressions retain hard publisher restrictions. It suggested a further assertion of the short host cooldown in the revalidation test before explicitly expiring it; the existing scan and attachment tests assert the shared cooldown. This static review is not the final system audit and does not establish the database-backed tests pass.

## Follow-on workstreams (18 December 2026 IST)

The operator requested proceeding with the other workstreams while deferring the isolated Phase 0 rerun. The production cluster was not started, migrated, seeded or replayed. The existing commit is `a519abc`; these are uncommitted implementation and regression-test changes. Do not use the normal startup command to apply them to production before the isolated gate passes.

### Implemented and bounded

- Scan dispatcher: configured default eight host slots (`CRITICALCARE_MAX_CONCURRENT_HOSTS`) and two verification/attachment workers (`CRITICALCARE_VERIFY_WORKERS`, up to three), shared transactional host admission, fenced leases, two-second inter-checkpoint cooldown and up to three automatically attempted transient page claims. Manual retry and resume remain available as before; deferred, unvisited siblings are deliberately not resumed implicitly. The latest settled scan is retried automatically, not historical scans superseded by an ordinary user or scheduled scan. Database connection pool is 12 + 12 overflow.
- GeM: bounded stale-socket retry specifically on the reviewed read-only search POST and document route, connection-close behavior, jitter, and preservation of publisher Retry-After. No retry on challenges or access denials. Search-session behavior and PDF recovery are covered by offline tests, not live observations.
- Portal access: exact route-level holds and human-confirmed NIC organisation listing capture, with the same regional GET hold identity for listing and verification. The temporary browser retains cookies only in memory and preserves TLS and robots enforcement. The expanded organisation workflow was syntax/fixture checked, not exercised through a live CAPTCHA. No WAF bypass or automatic CAPTCHA handling. Playwright still buffers response bodies before checking the maximum permitted size; streaming bounds are not established. Cancelled/retendered listing capture, assisted NIT/BOQ retrieval and dedicated assisted sessions for Defence eProc, IREPS and GMC Hamirpur still require reviewed exact route contracts and operator validation. Only an approved public route can be revalidated; none of the eight NIC host holds was cleared in production.
- Regional adapters: implemented exact verified-in-code listing/doc route contracts and six new listing observation step kinds for SKIMS, HMSCL, GMC Amritsar, GMC Srinagar Garhwal, GMSH Sector 16 and SLBSGMCH Nerchowk. Migration `0047_regional_listing_steps` adds the allowed step kinds without changing active-tender eligibility views. Original-document requirements and the strict legal gate remain. GMSH and SLBSGMCH direct routes are configured but not live-validated; NHM Himachal and MAMC Agroha remain manual/mirror routes because of previous robots refusals. A publisher-specific CA bundle can be configured only with verification, not insecure TLS.
- Classification: broadened critical-care and generic clinical-package recall, including central monitoring in titles; kept accessories/services and non-equipment compatibility wording from becoming confirmed device matches. Equipment discovery is not proof of legal status, deadline or contractual delivery.
- OCR: readiness uses the same data discovery as OCR itself, including `.runtime/tessdata`. English is locally ready; Hindi is not installed. Optional Hindi provisioning with `CRITICALCARE_HINDI_TRAINEDDATA=/absolute/path/hin.traineddata` and `CRITICALCARE_HINDI_TRAINEDDATA_SHA256=<verified sha256>` uses a checksum-verified local file. No unverified language file was downloaded.
- Canary checks: weekly when the local scan schedule is enabled, or operator-queued on demand through Coverage & Recovery. Three bounded exact direct pages (HNBUMU, GMSH, first HMSCL equipment rate-contract page) use the usual scan gates. The four other named authorities show official mirror/manual routes instead of inventing direct probes. A canary does not supersede the most recent scan's pending automatic retries; a subsequent hard hold can defer canaries until the scan is resolved. Canary observations stamp legal listing changes but do not immediately fan out to verification jobs or discovered pagination. Recovery and newly posted notices are shown based on saved checks, not guessed.
- Registry: 91 unique HTTPS authority records, all ten pre-existing opt-in/archive policy keys, all 57 legacy audit records, and valid mirror publisher/checkpoint references. Seeder is idempotent and preserves saved source evidence, access holds and opt-in choices. Actual private database registration count is not measured (the seed has not run against production). Coverage and Scan Monitor share the four requested labels, link official mirror or shared publication routes, and display gap and observed-evidence states without asserting that coverage means a successful current scan.
- Startup and splits: selected port-specific frontend build is rebuilt when app/config/package inputs change; `/overview/summary` is the lighter readiness endpoint. Extracted attachment input models, CSV extraction, and route policy; verification status helpers; overview models, adjudication and summary; frontend dashboard types and tender register. Existing public entry points retained by imports/re-exports. Approximate remaining main file lengths: attachments 1,305, auto_verify 1,176, overview 229, page.tsx 541 lines. The larger attachment and verification modules were only partially decomposed; further extraction should wait for DB-backed checks.

### Verification evidence

- Backend guarded test log: `.runtime/workstreams-offline-final.log`: **659 passed, 0 failed, 145 skipped, 3 deselected** (11.29 seconds). External socket/DNS blocked; PostgreSQL-gated tests skipped, and the three native-cluster tests that require macOS shared memory explicitly deselected. Full isolated PostgreSQL suite not rerun.
- Frontend ESLint, TypeScript, Next production build succeeded, including a build for actual local ports 3001/8766. Playwright discovered 22 tests. Next's loopback listener was denied by the session sandbox (`listen EPERM 127.0.0.1:3001`), so no live browser E2E credit is claimed.
- Ruff locked lint command blocked by missing cached `ruff==0.12.12` and restricted network; no successful lint result claimed.
- Alembic single head `0047_regional_listing_steps`; offline upgrade from `0043_submission_safety` rendered to `.runtime/workstreams-migrations.sql`. No migration applied. Bash and Node browser helper syntax checks, and diff whitespace checks passed.
- Direct OCR readiness function returned Local OCR / ready / English OCR language data is installed. The live `/health` endpoint was not checked against PostgreSQL.
- Independent GPT-6.3 Astra Max static review found and led to fixes for mismatched regional hold identities, obsolete regional URL handling, lost GeM Retry-After, unguarded Bathinda PDF extraction, canary superseding retryable scans, and missing canary legal-change stamping. The reviewer verified the fixes and found no further critical issue in reviewed paths. Database concurrency/fencing, migration execution, actual publisher behavior, browser UI execution and real backlog results remain unverified.
- No before/after backlog comparison is reported because the production replay was deliberately not run; unresolved tenders, manual attachment counts, unknown delivery/deadlines and Verified Active counts are unknown for this upgrade.

### File inventory

-  M `backend/critical_app/adapters/browser_session.cjs`
-  M `backend/critical_app/adapters/browser_session.py`
-  M `backend/critical_app/adapters/gem.py`
-  M `backend/critical_app/adapters/institutional_candidates.py`
-  M `backend/critical_app/adapters/listings.py`
-  M `backend/critical_app/adapters/nic_portal.py`
-  M `backend/critical_app/adapters/public_http.py`
-  M `backend/critical_app/adapters/punjab_institutions.py`
-  M `backend/critical_app/adapters/regional_notices.py`
-  M `backend/critical_app/attachment_ocr.py`
-  M `backend/critical_app/attachments.py`
-  M `backend/critical_app/auto_verify.py`
-  M `backend/critical_app/auto_verify_sources.py`
-  M `backend/critical_app/database.py`
-  M `backend/critical_app/hll_bathinda_delivery.py`
-  M `backend/critical_app/main.py`
-  M `backend/critical_app/overview.py`
-  D `backend/critical_app/phase6_national_source_audit.json`
-  D `backend/critical_app/phase6_priority_source_audit.json`
-  D `backend/critical_app/phase7_source_audit.json`
-  M `backend/critical_app/portal_holds.py`
-  M `backend/critical_app/portal_route_policy.py`
-  M `backend/critical_app/readiness.py`
-  M `backend/critical_app/scans.py`
-  M `backend/critical_app/scans_worker.py`
-  M `backend/critical_app/source_capabilities.py`
-  M `backend/critical_app/source_requirements.py`
-  M `backend/critical_app/verification_recovery.py`
-  M `backend/tests/test_aiims_jammu_expansion.py`
-  M `backend/tests/test_attachments.py`
-  M `backend/tests/test_auto_verify.py`
-  M `backend/tests/test_portal_holds.py`
-  M `backend/tests/test_scan_planning.py`
-  M `backend/tests/test_scans.py`
-  M `docs/resilience-upgrade-report.md`
-  M `scripts/source_catalog.py`
-  M `setup_mac.sh`
-  M `start.command`
-  M `web/app/coverage-matrix.tsx`
-  M `web/app/page.tsx`
-  M `web/app/portal-holds.tsx`
-  M `web/app/scan-workspace.tsx`
-  M `web/next.config.ts`
-  M `web/tests/resilience.spec.ts`
-  M `web/tests/startup.spec.ts`
- ?? `backend/critical_app/attachment_csv.py`
- ?? `backend/critical_app/attachment_models.py`
- ?? `backend/critical_app/attachment_routes.py`
- ?? `backend/critical_app/auto_verify_status.py`
- ?? `backend/critical_app/canary_health.py`
- ?? `backend/critical_app/overview_adjudication.py`
- ?? `backend/critical_app/overview_models.py`
- ?? `backend/critical_app/overview_summary.py`
- ?? `backend/critical_app/source_registry.json`
- ?? `backend/migrations/versions/0047_regional_listing_steps.py`
- ?? `backend/tests/test_equipment_recall.py`
- ?? `backend/tests/test_regional_stage_contract.py`
- ?? `backend/tests/test_scan_parallelism.py`
- ?? `backend/tests/test_workstreams_contract.py`
- ?? `web/app/canary-monitor.tsx`
- ?? `web/app/coverage-state.ts`
- ?? `web/app/dashboard-types.ts`
- ?? `web/app/tender-register.tsx`

## Final offline continuation (19 December 2026 IST)

The operator requested deferring the Terminal-dependent steps again. No production cluster startup, migration, registration, live requests, hold clearing, or backlog processing was performed in this continuation.

### New evidence and fixes

- The operator's earlier ordinary-Terminal isolated run `.runtime/resilience-local.rQCwLD` completed migration from 0043 to 0047, the five preservation fingerprints matched, and five API smoke paths returned 200. The full suite ran without skips: **806 passed, one failed**. The failure was historical HPMSCL CAPTCHA evidence lost during source registry consolidation; that metadata has been restored for HPMSCL and PGIMER with provenance. The latest code, added fixtures and fixes require a fresh isolated pass before production migration. A retry from the restricted agent session restored and checksum-verified 53,164 pages (zero bad checksums) but PostgreSQL startup was denied at `shmat`; evidence `.runtime/resilience-local.p67KT4`.
- The scan worker now fences host lease extensions with a shared advisory lock before row locks, synchronizes the host and page expiry, and separates assisted captures from the latest automatic-retry run. An expired database lease cannot independently cancel an external request if the worker loses DB connectivity; live concurrency/fencing remains to be measured on the private database.
- Assistive browser capture marks verified exact NIC organisation listing observations, with human-selected buyer and published-count controls. It stamps changed legal listing evidence without immediate fan-out. The latest full coverage baselines exclude assisted and canary scans; reviewed automatically retrieved canary routes can still contribute exact route evidence. The browser transport now streams with wire and decoded byte limits, verified HTTPS, no redirects, one same-origin request at a time, two-second pacing, a strict robots preflight, and in-memory session cookies. The new transport tests cover access refusals with Retry-After. Node/system CA trust is separate from Python's configured CA bundle; headed publisher sessions remain untested.
- GeM reviewed search and status POSTs reinitialize the anonymous public form, cookie jar and token on an eligible stale-socket error, revalidate the exact form controls, retain payload and shared POST deadline, and make at most four total POST attempts. The initial public form GET has a separate bounded timeout. Raw/unreviewed POSTs remain single-attempt; no actual live GeM response or retry was observed.
- Canaries continue to respect the shared retry and exact access gates; a hard- or route-held checkpoint does not indefinitely starve unrelated reviewed canary pages. HNBUMU, GMSH and first-page HMSCL rate contracts have bounded reviewed probes; Doon, NHM Uttarakhand, Uttarakhand Health and BBMB Nangal remain explicitly not-probed with official mirror/manual publication routes.
- Actual local English OCR on a synthetic raster read `CriticalCare OCR 1234` using the installed English model; Hindi is not installed. The explicit installer `scripts/install_hindi_ocr.py` anchors the model to the signed Tesseract 4.1.0 release commit, verifies Git blob identity and computes SHA-256, caps file size, tests engine initialization, then installs atomically. Git retrieval in the restricted environment failed; no unverified model was installed.
- Further backend decomposition moved attachment inventory/recovery and verification monitoring/outcomes/replay into dedicated modules, while retaining original façade exports/routes. Main file lengths: attachments.py 992, auto_verify.py 961, overview.py 231 and page.tsx 541 lines. Added bounded local OCR enqueue and an explicit, default-read-only register snapshot/bounded replay runner.
- The release script now acquires the service mutex before modifying shared build/OCR artifacts, rejects running services, reruns the pinned gate, checks registry seeding twice, runs Node transport and lint/build checks, compares source fingerprints and original production checkpoint before any explicitly authorized migration, and polls actual data/worker/OCR readiness. The default Playwright run disables the opt-in live Deep Scan. Neither release mode was executed in this continuation.
- Independent GPT-6.3 Astra Max static review identified and led to corrections in assisted change stamping, retry supersession, coverage provenance, mixed Retry-After/access refusals, shared startup lock and readiness gate. The reviewer verified the corrections, then reviewed the GeM session reset and found no further high-impact issue. No independent live or DB test was performed.

### Final measured checks

| Check | Result |
|---|---|
| Guarded backend offline suite | **695 passed, zero failed, 154 skipped, three native cluster tests deselected** (10.86 s) |
| Assisted transport Node tests | **6 passed**, zero failed |
| Frontend ESLint, TypeScript, Next.js production build | Passed with ports 3001/8766 |
| Playwright | 22 discovered, not executed; local listener is sandbox-blocked |
| Backend Ruff | Not executed; locked ruff 0.12.12 wheel unavailable offline |
| Alembic | Single head `0047_regional_listing_steps`; offline SQL rendering passed |
| Shell/Node syntax and git diff checks | Passed |
| Physical backup restore | 53,164 blocks checked, zero bad checksums |
| Canonical registry | 91 distinct authorities, 10 opt-in/archive policy keys; actual production registration not attempted |
| Backlog counts and live concurrency/portal checks | Not measured, production deliberately untouched |

Logs: `.runtime/final-workstreams-backend.log`, `.runtime/final-workstreams-transport.log`, `.runtime/final-workstreams-frontend.log`, `.runtime/final-workstreams-migrations.sql`. The earlier database run was made against a preceding code snapshot, and is not a passing gate for the final code.

### Publisher limitations and deferred verification

The eight NIC portal holds have not been cleared in production. GMSH Sector 16 and SLBSGMCH Nerchowk have configured routes but lack measured live access success; NHM Himachal and MAMC Agroha remain manual/mirror because of prior robots denials. Exact cancellation/retendered results, assisted NIC NIT/BOQ downloads, Defence eProcurement, IREPS and GMC Hamirpur still lack a sufficiently reviewed exact post-challenge route contract. Their official manual workflows remain available. No robots exclusion, CAPTCHA, authentication restriction or TLS verification has been bypassed. Do not label these routes as automated/live-validated.

The working tree contains the reviewed uncommitted changes; the existing base commit remains `a519abc`. The final production readiness gate, before/after backlog metrics, live health, actual registration, and headed browser verification remain deferred by operator instruction. The release helpers and runbook are ready for that future step; no new commit was made because the current environment does not permit writing Git metadata.

### Final file inventory

-  M `backend/critical_app/adapters/browser_session.cjs`
-  M `backend/critical_app/adapters/browser_session.py`
-  M `backend/critical_app/adapters/gem.py`
-  M `backend/critical_app/adapters/gem_public_status.py`
-  M `backend/critical_app/adapters/institutional_candidates.py`
-  M `backend/critical_app/adapters/listings.py`
-  M `backend/critical_app/adapters/nic_portal.py`
-  M `backend/critical_app/adapters/public_http.py`
-  M `backend/critical_app/adapters/punjab_institutions.py`
-  M `backend/critical_app/adapters/regional_notices.py`
-  M `backend/critical_app/attachment_ocr.py`
-  M `backend/critical_app/attachments.py`
-  M `backend/critical_app/auto_verify.py`
-  M `backend/critical_app/auto_verify_sources.py`
-  M `backend/critical_app/coverage_matrix.py`
-  M `backend/critical_app/database.py`
-  M `backend/critical_app/hll_bathinda_delivery.py`
-  M `backend/critical_app/main.py`
-  M `backend/critical_app/overview.py`
-  D `backend/critical_app/phase6_national_source_audit.json`
-  D `backend/critical_app/phase6_priority_source_audit.json`
-  D `backend/critical_app/phase7_source_audit.json`
-  M `backend/critical_app/portal_holds.py`
-  M `backend/critical_app/portal_route_policy.py`
-  M `backend/critical_app/readiness.py`
-  M `backend/critical_app/scans.py`
-  M `backend/critical_app/scans_worker.py`
-  M `backend/critical_app/source_capabilities.py`
-  M `backend/critical_app/source_requirements.py`
-  M `backend/critical_app/verification_recovery.py`
-  M `backend/tests/test_aiims_jammu_expansion.py`
-  M `backend/tests/test_attachments.py`
-  M `backend/tests/test_auto_verify.py`
-  M `backend/tests/test_gem.py`
-  M `backend/tests/test_phase4_coverage.py`
-  M `backend/tests/test_portal_holds.py`
-  M `backend/tests/test_scan_planning.py`
-  M `backend/tests/test_scans.py`
-  M `docs/operations-runbook.md`
-  M `docs/resilience-upgrade-report.md`
-  M `scripts/source_catalog.py`
-  M `scripts/verify_resilience.sh`
-  M `setup_mac.sh`
-  M `start.command`
-  M `web/app/coverage-matrix.tsx`
-  M `web/app/page.tsx`
-  M `web/app/portal-holds.tsx`
-  M `web/app/scan-workspace.tsx`
-  M `web/next.config.ts`
-  M `web/tests/resilience.spec.ts`
-  M `web/tests/startup.spec.ts`
- ?? `backend/critical_app/attachment_csv.py`
- ?? `backend/critical_app/attachment_inventory.py`
- ?? `backend/critical_app/attachment_models.py`
- ?? `backend/critical_app/attachment_recovery.py`
- ?? `backend/critical_app/attachment_routes.py`
- ?? `backend/critical_app/auto_verify_monitor.py`
- ?? `backend/critical_app/auto_verify_outcomes.py`
- ?? `backend/critical_app/auto_verify_replay.py`
- ?? `backend/critical_app/auto_verify_status.py`
- ?? `backend/critical_app/backlog_replay.py`
- ?? `backend/critical_app/canary_health.py`
- ?? `backend/critical_app/overview_adjudication.py`
- ?? `backend/critical_app/overview_models.py`
- ?? `backend/critical_app/overview_summary.py`
- ?? `backend/critical_app/source_registry.json`
- ?? `backend/migrations/versions/0047_regional_listing_steps.py`
- ?? `backend/tests/test_assisted_listings.py`
- ?? `backend/tests/test_assisted_transport.cjs`
- ?? `backend/tests/test_backlog_replay.py`
- ?? `backend/tests/test_canary_retry_access.py`
- ?? `backend/tests/test_equipment_recall.py`
- ?? `backend/tests/test_gem_session_reset.py`
- ?? `backend/tests/test_hindi_installer_contract.py`
- ?? `backend/tests/test_local_ocr_readiness.py`
- ?? `backend/tests/test_regional_stage_contract.py`
- ?? `backend/tests/test_scan_parallelism.py`
- ?? `backend/tests/test_workstreams_contract.py`
- ?? `scripts/finalize_release.sh`
- ?? `scripts/install_hindi_ocr.py`
- ?? `scripts/replay_backlog.sh`
- ?? `web/app/canary-monitor.tsx`
- ?? `web/app/coverage-state.ts`
- ?? `web/app/dashboard-types.ts`
- ?? `web/app/tender-register.tsx`

## Normal-Terminal release execution — 19 December 2026 (IST)

The operator ran `bash scripts/finalize_release.sh --apply-production` outside the restricted development runner. This section supersedes the earlier pending/local-only status above; those entries are retained as historical measurements. The production application was not started or changed until the isolated gate and lint/build had passed and the pinned source fingerprint still matched.

| Gate | Observed result |
| --- | --- |
| Pinned physical backup, initial checksums | 53,164 blocks, zero bad checksums |
| Isolated migration | `0043_submission_safety` to the current single head `0047_regional_listing_steps` |
| Isolated full PostgreSQL-backed suite | 852 passed, zero failed, zero skipped, 65.88 seconds (six dependency deprecation warnings) |
| Isolated post-test checksums | 59,378 blocks, zero bad checksums |
| Isolated API | Overview, summary, coverage sources/matrix/canaries, holds and quick plan all HTTP 200; 91 canonical authorities |
| Preservation | Protected table hashes equal before/after migration for tenders, source observations, scan pages, document files and tender documents; registry seed repeat hash identical |
| JavaScript assisted transport | 6 passed, zero failed |
| Ruff | All checks passed |
| Frontend | ESLint, TypeScript and Next.js 16.4.6 production build passed |
| Production pre-upgrade checksums | 53,164 blocks, zero bad checksums; pinned control identity and checkpoint gates passed |
| Production migration/seeding and protected tables | Completed; before/after hashes equal for all five protected tables |
| Local service startup | `http://127.0.0.1:3001`; API health ready, PostgreSQL 18.6 connected, worker ready and 0 expired leases, 91 saved sources (39 implemented) |
| OCR | Both English and Hindi ready using local language files; installed Hindi model SHA-256 `4c73ffc59d497c186b19d1e90f5d721d678ea6b2e277b719bee4e2af12271825` |
| First Playwright run | 17 passed, 4 failed, 1 intentionally skipped (live Deep Scan disabled); all failures in the resilience spec because its blanket mock omitted dashboard overview and health responses. Typed fixture-only correction made and lint/typecheck passed; repeat browser run pending. |

Release evidence: `.runtime/release-final.7VtOhv/`. Isolated detailed evidence: `.runtime/resilience-local.Y65JMB/`. Application readiness is distinct from publisher coverage: eight host holds and four outstanding assistance tasks persisted, the scan scheduler remains off by operator preference, and scanning readiness is partial. No host or publisher rule was relaxed. The previous backup remains available; the production migration cannot be safely repeated by rerunning the pinned-checkpoint release command after this upgrade.

Bounded production backlog replay (`backlog-replay.json`) finished in 8.31 seconds, admitted 9 eligible verification jobs and 1 local OCR job, executed at most 12 verification and 2 attachment worker invocations, and retained all unfinished work. These are measured counts, not goals:

| Measure | Before | After |
| --- | ---: | ---: |
| Included tenders | 443 | 443 |
| Unresolved tenders | 151 | 151 |
| Manual attachments | 287 | 287 |
| Unknown deadline | 76 | 76 |
| Unverified delivery | 155 | 155 |
| Verified Active | 0 | 0 |
| Awaiting verification | 16 | 11 |
| External blocked | 21 | 24 |
| Human review | 79 | 81 |

No tender was promoted without satisfying the strict eligibility gate. The result does not show a reduction in the unresolved backlog. Deferred publisher access and missing evidence still need operator-side resolution; the successful database gate is not evidence of portal accessibility or a successful CAPTCHA session.

## Completed normal-Terminal follow-up — 19 December 2026 (21:32 IST)

The operator ran the one-shot `.runtime/finish-release-checks.sh` against the already migrated, running application. The complete evidence is under `.runtime/release-followup.PDNq6t/`. This is a subsequent measurement, not a second production migration. The earlier failed browser-fixture run is superseded by the following results.

| Gate | Observed result |
| --- | --- |
| Frontend ESLint and TypeScript | Passed |
| Playwright | 21 passed, zero failed, 1 intentionally skipped (explicit opt-in live Deep Scan) in 10.7 seconds |
| Backend offline regression rerun | 698 passed, zero failed, 154 skipped in 16.19 seconds; the earlier isolated run covered all 852 tests with no skips |
| API health before and after | Ready, saved data available, PostgreSQL 18.6, 91 registered sources / 39 implemented, 1 fresh worker, 0 expired leases, local English/Hindi OCR ready |
| Publisher/scheduling health | Partial scan readiness, 8 held hosts, 0 route holds, 4 outstanding manual assistance tasks; schedule remains off |

### Actual bounded scan

The ordinary worker admitted five reviewed, unheld public pages. Scan `5337fb0b-fad9-41bc-a099-bd88b1888a60` was first observed at a partial terminal state after 5.65 seconds; 23 lease samples observed a peak of five distinct concurrent hosts (configured cap eight), with at most one valid scan-page lease per host. This is a lower bound from sampled database leases, not a measurement of simultaneous HTTP packets or maximum saturation.

| Official source | First observed result | Observations / candidates | Limit or reason |
| --- | --- | ---: | --- |
| GeM | Completed | 10 / 5 | Ventilator search, first result page only |
| HMSCL | Completed | 25 / 0 | Rate-contract register, not proof of active tenders |
| HNB Medical University | Completed | 0 / 0 | Visible tender register only |
| GMSH Sector 16 | Failed, retryable | 0 / 0 | Publisher HTTP 500; automatic retry time was later than this snapshot |
| SLBSGMCH Nerchowk | Failed, non-retryable | 0 / 0 | TLS certificate verification failed; no certificate validation bypass |

Counts are page-level outcomes (35 saved observations and five candidates across completed pages), not proof of new or unique tenders or Verified Active status. Six requested authorities had no reviewed direct canary, and eight NIC source keys across seven distinct restricted NIC hosts were excluded. The other held host is `skims.ac.in` (robots disallow). All eight host restrictions remained in effect. No deliberate new live request was sent to any held route. Later automatic retry outcomes, full source coverage, real human-completed CAPTCHA transport, and updated post-scan backlog counts were not established by this follow-up. The isolated tests and successful follow-up demonstrate the local application is operational, not that every publisher is accessible or all tenders are verified.
