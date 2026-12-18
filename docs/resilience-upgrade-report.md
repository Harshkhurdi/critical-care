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
