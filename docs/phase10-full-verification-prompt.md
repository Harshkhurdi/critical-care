# CriticalCare Tender Intelligence — Full Phase 10 verification prompt

## Continue in the Desktop project

Limit implementation, database operations and service changes to `/Users/harshkhurdi/Desktop/critical-app`. The Desktop dashboard is `http://127.0.0.1:3001`, its API is `http://127.0.0.1:8766`, and PostgreSQL uses the Desktop `.runtime/pg-socket` and database `criticalcare`. Verify the actual process directories and connection before operating. Port 3010 belongs to a separate Documents instance. The earlier 281-candidate and 216-awaiting figures were from that separate instance.

The saved Desktop Phase 9 snapshot from 2 December 2026 at 21:30 IST contains **279 discovered tenders and 213 Awaiting Verification**. The historical Desktop UUIDs are available in `.runtime/phase9-after.json`. Use these 213 records for the required cohort audit, then account separately for any currently eligible records. A candidate's primary disposition, an outstanding evidence requirement and a runnable verification stage measure different things.

The 3 December 2026 15:14 IST Desktop run measured 279 discovered candidates, 14 verified active, 3 in Awaiting Verification, and zero eligible, queued or running verification jobs after seven automatic retries. Use the [Desktop follow-up report](/Users/harshkhurdi/Desktop/critical-app/docs/phase10-verification-backlog-resolution.md) and [213-record cohort](/Users/harshkhurdi/Desktop/critical-app/docs/phase10-desktop-cohort-213.csv) to resume from those verified results.

Apply the model assignments in Desktop's `AGENTS.md`. Use Astra Extra High for lead integration, Astra Max for difficult integration and independent audit, Sol High for bounded implementation and procurement adapters, and Sol Extra High for document and regression work. Keep the direct AIIMS Jammu connector disabled with all 88 observations preserved. Keep the scan schedule off. Record observed source limits and any manual evidence requirement.

---

CODEX — CRITICALCARE PHASE 10
Complete Automatic Tender Verification, Resolve the Verification Backlog, Finish Source Coverage and Stabilize Operations

1. PRIMARY MISSION
Continue development of the existing CriticalCare Tender Intelligence application.

The designated Desktop dashboard runs at:

http://127.0.0.1:3001

The separate Documents instance uses port 3010. All implementation and runtime actions for this prompt target Desktop.

The original application previously operated at:

http://127.0.0.1:3000

Before modifying anything, determine which application instance the user is currently using.

Identify its actual:
- Project directory.
- Frontend port.
- Backend port.
- PostgreSQL database.
- Database connection configuration.
- Worker processes.
- Runtime directories.
- Document storage.
- Backup directory.
- Application configuration.
Do not assume the application on port 3010 uses the same database as port 3001.

Do not accidentally modify the wrong application.

Do not merge databases.

Do not overwrite the original application.

CriticalCare has already undergone nine substantial development phases. Its core architecture is mature.

The historical Desktop backlog was 213 tenders in Awaiting Verification out of 279 discovered candidates. Use the continuation note for the latest independently observed state and verify it again before modifying records.

The application must become capable of automatically completing the maximum practical amount of tender verification, rather than continually accumulating unresolved records.

Complete all remaining actionable engineering work from the previous Phase 10 prompt together with the new verification requirements in this prompt.

Do not merely produce another audit or implementation proposal.

Implement actual working improvements.

2. READ EXISTING PROJECT CONTEXT
Read the current project's:
- AGENTS.md
- README.md
- docs/implementation-report.md
- docs/source-verification.md
- docs/final-requirements-matrix.md
- docs/operations-runbook.md
- Phase 8 and Phase 9 implementation reports.
- Previous independent audit reports.
- Existing Phase 10 progress reports, if any.
- Attachment inventory and review reports.
- Source registry.
- Source adapters.
- PostgreSQL schema.
- Verification engine.
- Worker architecture.
- Job scheduler.
- Frontend dashboard.
- Existing test suite.
Follow existing project-specific model assignments.

Inspect previously completed Phase 10 work before implementing anything.

Do not repeat completed work unnecessarily.

Use the original master specification and all subsequent requirements as the overall project baseline.

3. HISTORICAL DESKTOP DASHBOARD BASELINE

Use the measured Desktop snapshot from 2 December 2026 at 21:30 IST.

| Metric | Archived Desktop count |
| --- | ---: |
| Discovered candidates | 279 |
| Confirmed equipment | 218 |
| Verified Active | 15 |
| Likely Active | 11 |
| Awaiting Verification | 213 |
| Deadline Unknown | 18 |
| Expired | 50 |
| Recently Discovered | 67 |

These historical buckets overlap. Equipment confirmation and verified delivery must remain independently observable. Investigate the previous fallback and compare it to the current primary disposition and worker eligibility rules.

4. PREVIOUS PHASE 9 BASELINE
The previous Phase 9 report stated:
- 279 discovered tender records.
- 218 records with confirmed target equipment.
- 15 Verified Active tenders.
- 23 implemented connectors.
- 10 validated connector scopes.
- 13 partial connectors.
- 556 protected originals.
- 283 attachment review dispositions.
- One document containing an unread page.
- 501 passing backend tests.
- 12 passing browser tests.
- Verification queue idle.
- Scheduled scans disabled.
The original Comprehensive Scan settled at:
- 276 planned checkpoints.
- 249 completed checkpoints.
- 27 incomplete checkpoints.
- All 212 GeM pages completed.
- All 160 previously completed checkpoints preserved.
The 27 remaining checkpoints consisted of:
- 19 redirects.
- Two timeouts.
- Six deferred buyer pages.
The additional connector validation completed 12 of 12 pages.

These are historical reported values.

Verify the actual current state in the Desktop application running on port 3001.

Do not hardcode any historical metric.

5. HIGHEST PRIORITY — AUDIT ALL 213 AWAITING VERIFICATION RECORDS
This is the primary new engineering requirement.

Perform a complete PostgreSQL-backed audit of every unique tender currently appearing in Awaiting Verification.

Do not inspect only a sample.

For every record, determine:
- Canonical tender ID.
- Official procurement reference.
- Source.
- Purchased equipment.
- Equipment classification.
- Buyer.
- Consignee.
- Delivery geography.
- Official document availability.
- Original submission deadline.
- Latest effective submission deadline.
- Submission opening time, where published.
- Current legal status.
- Last successful official status check.
- Corrigendum verification.
- Outstanding technical amendments.
- Outstanding quantity changes.
- Outstanding delivery changes.
- Current verification stage.
- Previous verification attempts.
- Last verification failure.
- Retry eligibility.
- Required next action.
Determine exactly why each record is included in Awaiting Verification.

Identify the actual backend query, SQL predicate or classification function generating the dashboard count.

Inspect whether the frontend uses the same predicate when displaying the corresponding tender list.

Compare the dashboard count with the number of actual unique records returned by the relevant API.

Do not change verification standards merely to reduce the count.

6. INVESTIGATE THE VERIFICATION BACKLOG DISCREPANCY
Previous reports described a relatively small outstanding evidence backlog, whereas the archived Desktop dashboard displayed 213 Awaiting Verification records.

Investigate why these counts differ.

Possible explanations include:
- Awaiting Verification is a broad fallback bucket.
- Confirmed outside-region tenders remain in the bucket.
- Expired tenders have unresolved historical evidence.
- Excluded equipment records remain in the bucket.
- Cancelled tenders remain in the bucket.
- Documents have been downloaded but never fully processed.
- Verification tasks have completed partially without creating follow-up jobs.
- Historical failed attempts are being confused with current outstanding work.
- Missing document evidence is not triggering a new verification job.
- Verification jobs are not automatically created after discovery.
- Verification records and dashboard predicates use different status definitions.
- Data from different application instances is being compared.
Determine the actual explanation through code inspection and database queries.

Provide a reconciliation report explaining:
- Total Awaiting Verification records.
- Genuine current actionable verification records.
- Historical unresolved records.
- Outside-region records.
- Excluded equipment records.
- Externally blocked records.
- Records awaiting human judgment.
- Records awaiting buyer clarification.
- Records eligible for automatic verification.
- Records whose existing classification is incorrect.
Every one of the 213 baseline records must receive an accountable outcome.

7. SEPARATE PROCUREMENT STATUS FROM VERIFICATION STATUS
Review the current data model.

Do not use one generic status to represent multiple independent dimensions.

Maintain separate dimensions for:
Equipment relevance
- Confirmed target equipment.
- Potential target equipment.
- Equipment not yet verified.
- Confirmed non-target equipment.
- Ambiguous purchased-item evidence.
Geographic relevance
- Verified target-region delivery.
- Verified outside-region delivery.
- Multiple delivery regions.
- Unknown delivery geography.
- Partial delivery allocation.
Procurement lifecycle
- Published Upcoming.
- Submission Open.
- Submission Closed.
- Expired.
- Under Evaluation.
- Reverse Auction.
- Awarded.
- Cancelled.
- Withdrawn.
- Retendered.
- Unknown Status.
Verification progress
- Not Started.
- Queued.
- Running.
- Partially Verified.
- Fully Verified.
- Retry Eligible.
- Awaiting Human Assistance.
- Awaiting Buyer Clarification.
- Awaiting Official Evidence.
- Externally Blocked.
- Manual Review Required.
- Verification Not Applicable.
Use existing equivalent states where suitable.

Do not introduce unnecessary duplicate database models.

A tender may have confirmed equipment, verified outside-region delivery and an unknown legal status.

Such a tender should not be treated as an actionable regional procurement verification case merely because one unrelated verification field remains unknown.

Preserve all historical evidence and uncertainty.

8. CORRECT DASHBOARD CLASSIFICATION
The current Overview must accurately explain what every metric represents.

Preserve useful existing cards.

Improve their semantics where necessary.

Required dashboard views:
- All Discovered.
- Confirmed Target Equipment.
- Verified Target-Region Delivery.
- Verified Active.
- Verified Upcoming.
- Published Upcoming.
- Likely Active.
- Actionable Verification Pending.
- Awaiting Human Review.
- Awaiting Buyer Clarification.
- Awaiting Official Evidence.
- Externally Blocked.
- Deadline Unknown.
- Unknown Delivery Geography.
- Confirmed Outside Target Regions.
- Excluded Equipment.
- Expired.
- Cancelled or Withdrawn.
- Recently Discovered.
Do not necessarily create a separate large Overview card for every category.

Use secondary breakdowns and filters where appropriate.

Rename Confirmed Relevant to Confirmed Target Equipment if the metric currently verifies equipment but does not establish delivery relevance.

Make the geographic distinction clear.

The primary Awaiting Verification view should represent genuinely unresolved records according to an explicitly documented predicate.

Provide a separate actionable verification queue.

Historical, expired and outside-region tenders must remain accessible without unnecessarily inflating the current opportunity verification workload.

If an expired record could become relevant through an extension, preserve the appropriate recheck policy.

Ensure every clickable metric uses the same underlying query as its corresponding register view.

9. ADD A DETAILED VERIFICATION BREAKDOWN
The current Awaiting Verification count is too generic.

Add a detailed verification dashboard.

Show unique tender counts for:
- Missing original document.
- Missing supporting document.
- Document downloaded but not extracted.
- OCR incomplete.
- Equipment unverified.
- Delivery geography unknown.
- Purchased equipment and delivery not matched.
- Deadline unknown.
- Official status unverified.
- Stale official status evidence.
- Corrigendum check incomplete.
- Material amendment unresolved.
- Buyer clarification required.
- CAPTCHA assistance required.
- Permission restriction.
- Unsupported source workflow.
- Manual interpretation required.
- Eligible automatic recovery.
- Verification currently running.
These breakdowns may overlap.

Clearly explain overlapping counts.

Also provide a primary next-action classification so that the actionable workload can be measured without counting the same tender multiple times.

Allow clicking any breakdown to open the corresponding filtered register.

Provide drill-down to the individual missing verification requirements.

10. BUILD OR COMPLETE THE AUTOMATIC VERIFICATION PIPELINE
Discovery alone is not sufficient.

Every potentially relevant newly discovered tender should automatically enter the appropriate verification workflow.

Implement or complete this pipeline:
1. Discover official tender listing.
2. Establish canonical tender identity.
3. Deduplicate the procurement.
4. Retrieve official detail information where permitted.
5. Retrieve relevant official originals and attachments.
6. Validate document format and content.
7. Extract document text and tables.
8. Perform local OCR where necessary.
9. Identify actual purchased equipment.
10. Confirm purchased quantities.
11. Identify buyer and consignee.
12. Establish delivery geography.
13. Match relevant equipment to the delivery location.
14. Extract submission opening time where available.
15. Extract submission closing time.
16. Retrieve applicable official amendments.
17. Resolve supported deadline changes.
18. Evaluate material technical, quantity and delivery amendments.
19. Check current official procurement status.
20. Store field-level evidence.
21. Evaluate Verified Active or Verified Upcoming eligibility.
22. Queue only unresolved actionable verification stages.
23. Update dashboard counts.
Use the existing PostgreSQL-backed worker architecture.

Do not introduce a second conflicting scheduler.

Newly discovered potentially relevant tenders must not indefinitely remain in Awaiting Verification simply because the application did not create the appropriate jobs.

Use durable job creation and idempotent persistence.

Where appropriate, persist tender discovery and required follow-up job creation within the same transaction.

11. AUTOMATICALLY CREATE MISSING VERIFICATION JOBS
Investigate the relationship between discovered tender records and verification jobs.

Find records that:
- Have never received a verification job.
- Have partial verification but no follow-up job.
- Have completed document retrieval but no extraction job.
- Have completed extraction but no classification job.
- Have confirmed equipment but no delivery verification job.
- Have unresolved deadlines but no deadline verification job.
- Have current opportunities with stale official status evidence.
- Have unread amendments without an appropriate review or retrieval task.
Implement an idempotent verification reconciliation mechanism.

It must identify missing eligible work and create the required jobs automatically.

Do not create duplicate jobs.

Do not create jobs for already completed unchanged stages.

Do not queue every historical or irrelevant tender indiscriminately.

Do not queue work that is permanently blocked or awaiting external evidence.

The verification queue must not become idle while genuinely eligible verification work exists.

If no automatic verification jobs remain eligible, the interface must explain why each outstanding case cannot proceed.

12. PROCESS THE ENTIRE CURRENT VERIFICATION BACKLOG
After correcting the underlying pipeline, perform a controlled verification pass across the current Awaiting Verification cohort.

Prioritize:
Priority 1 — Urgent opportunities
- Confirmed target equipment.
- Verified target-region delivery.
- Near-term future closing deadline.
- Official open-status evidence.
- One or two missing verification requirements.
Priority 2 — Likely regional opportunities
- Confirmed equipment.
- Potential regional delivery.
- Future deadline.
- Missing consignee or delivery evidence.
Priority 3 — Newly discovered records
- Recently published procurement.
- Relevant institutional buyers.
- Generic medical-equipment packages.
- Unprocessed official documents.
Priority 4 — Other unresolved candidates
Process only genuinely eligible work.
Lower priority
- Historical procurement.
- Confirmed outside-region delivery.
- Confirmed unrelated equipment.
- Permanently restricted documents.
- Cases waiting for buyer clarification.
Do not automatically treat all 213 records as requiring identical full verification.

Recover the minimum missing information necessary for each record.

Continue processing eligible work until it is completed, becomes legitimately blocked, reaches a safe retry limit or is paused by the user.

Preserve progress between worker restarts.

13. ADD AUTOMATIC AND MANUAL VERIFICATION CONTROLS
Provide appropriate controls in the Overview, Tender Register, Verification Queue and individual tender detail pages.

Required actions:
- Verify Tender.
- Verify Selected Tenders.
- Verify All Eligible Candidates.
- Resume Incomplete Verification.
- Retry Eligible Verification Failures.
- Reprocess Saved Documents.
- Verify Missing Geography.
- Verify Unknown Deadlines.
- Refresh Official Status.
- Check Corrigenda.
- Prioritize Closing Soon.
- Prioritize Closest to Verification.
- Open Missing Evidence.
- Open Official Portal.
- Import Missing Document.
Use existing functionality where already implemented.

Do not create decorative or nonfunctional buttons.

Before a bulk action, show:
- Number of selected tenders.
- Number eligible.
- Number already fully verified.
- Number requiring human assistance.
- Number excluded from automatic processing.
- Number of jobs that will actually be created.
Do not launch duplicate verification runs.

Allow pause, resume and cancellation through the existing job architecture.

14. ADD A LIVE VERIFICATION MONITOR
The existing Live Scan Monitor focuses primarily on source discovery.

Extend it to show detailed automatic verification progress.

Display:
- Total eligible tenders.
- Unique tenders completed.
- Unique tenders remaining.
- Currently running verification jobs.
- Queued jobs.
- Documents retrieved.
- Documents reused locally.
- PDF extraction progress.
- OCR progress.
- Equipment confirmed.
- Delivery verified.
- Deadline verified.
- Official status verified.
- Amendments checked.
- Newly Verified Active.
- Newly Verified Upcoming.
- Confirmed outside-region records.
- Confirmed excluded equipment.
- Human-assisted cases.
- Failed jobs.
- Blocked jobs.
For each running tender, show:
- Tender reference.
- Current verification stage.
- Source.
- Current document where relevant.
- Last successful operation.
- Remaining required stages.
- Latest error.
- Elapsed processing time.
Calculate progress using real denominators.

Do not display a fabricated percentage when the total workload is still being discovered.

Preserve progress after browser refresh, application restart and worker interruption.

Provide a final summary of how the verification cohort was resolved.

15. PRESERVE EXACT VERIFICATION-STAGE RECOVERY
Apply the original page-level checkpointing requirement to document and verification stages.

For example, if a tender has ten required verification stages and seven are complete, resume only the remaining three.

Do not retrieve the original again if it has already been downloaded and validated.

Do not repeat OCR for unchanged successfully processed pages.

Do not repeat classification if the underlying extraction and classifier version have not changed.

Do not repeat a successful geography verification unless relevant evidence has changed.

Reuse existing evidence.

Invalidate only affected verification stages when:
- The official document changes.
- A new applicable amendment appears.
- A parser improvement requires reprocessing.
- The equipment classifier changes meaningfully.
- The evidence freshness period expires.
- A previous result is shown to be incorrect.
Use document hashes, extraction versions, parser versions and evidence timestamps.

Avoid unnecessary CPU, network and storage usage.

16. VERIFY THE 16 UNKNOWN-DEADLINE RECORDS
Inspect every record currently appearing under Deadline Unknown.

Determine:
- Whether an official original exists.
- Whether the original contains a closing date.
- Whether the date was missed during extraction.
- Whether submission closing was confused with bid opening.
- Whether the date appears in a scanned image.
- Whether a corrigendum contains the effective deadline.
- Whether the source provides only a date without a time.
- Whether the deadline is genuinely unpublished.
- Whether the tender is historical or outside scope.
Recover the official effective submission deadline wherever possible.

Preserve:
- Original deadline.
- Revised deadline.
- Date precision.
- Published exact time.
- Supporting document.
- Page or section.
- Verification timestamp.
Use Asia/Kolkata.

Do not invent a submission time for date-only notices.

Do not select a deadline solely because it would make a tender appear active.

Keep genuinely unknown deadlines visible with precise reasons.

17. COMPLETE GEOGRAPHIC VERIFICATION
Measure the current unknown-geography count from PostgreSQL.

Previous reports are historical and must not be assumed current.

For all eligible current opportunities, inspect:
- Original GeM documents.
- Consignee schedules.
- Delivery tables.
- BOQs.
- Technical attachments.
- Regional quantity schedules.
- Institutional procurement notices.
Improve extraction where necessary for:
- Multi-page tables.
- Wrapped addresses.
- Merged spreadsheet cells.
- Scanned addresses.
- Multiple consignees.
- Equipment-specific delivery allocation.
- District mappings.
- Verified PIN-code mappings.
- Hindi and English geographic variants.
- Institutional aliases.
Target regions remain:
- Punjab.
- Chandigarh.
- Himachal Pradesh.
- Jammu and Kashmir.
- Haryana.
- Uttarakhand.
Do not establish delivery geography solely from buyer headquarters.

Do not classify unknown geography as outside-region delivery.

If qualifying equipment is delivered outside the target regions, retain the tender and classify it accordingly.

Remove it from the current regional opportunity recovery queue unless new relevant evidence appears.

18. MAINTAIN STRICT EQUIPMENT CLASSIFICATION
CriticalCare must continue monitoring exactly five equipment families:
1. Clinical ventilators.
2. Defibrillators.
3. Multiparameter patient monitors.
4. C-arm imaging systems.
5. Syringe and infusion pumps.
Distinguish:
- Actual purchased equipment.
- Supporting technical specifications.
- Accessories.
- Consumables.
- Maintenance-only procurement.
- Compatibility references.
- Administrative text.
- Historical equipment references.
- Search suggestions.
Do not classify unrelated equipment simply because a target keyword appears somewhere in a document.

Preserve separate syringe-pump and volumetric infusion-pump subcategories.

Inspect generic ICU, hospital and radiology procurement packages for relevant line items.

Maintain item-level evidence.

The purchased equipment and its verified delivery destination must correspond to the same procurement scope.

19. DO NOT CONFUSE VERIFIED ACTIVE WITH SUPPLIER BID READINESS
The application should independently establish:
- Whether a procurement exists.
- Whether relevant equipment is being purchased.
- Whether that equipment is delivered within a target region.
- Whether submissions are currently open.
- Whether the official closing deadline is known.
- Whether material amendments remain unresolved.
- Whether supplier-specific technical compliance has been assessed.
Preserve the strict existing Verified Active standard.

Do not weaken it merely to increase the active count.

However, show potentially valuable confirmed procurement opportunities even when further contractual clarification is required.

For example, a tender may display:
- Equipment verified.
- Delivery verified.
- Officially open.
- Exact deadline verified.
- Technical amendment unresolved.
- Supplier compliance not assessed.
Do not hide such opportunities inside an unexplained generic review bucket.

Verified Active does not mean the user's company automatically meets the tender's eligibility criteria or technical specifications.

20. IMMEDIATE ACTIVE-TENDER RECHECK
The previous Phase 9 report identified:

GEM/2026/B/8051265

Reported closing:

3 December 2026 at 15:00 IST.

Recheck the actual current official status.

Inspect relevant applicable amendments.

Review all other opportunities approaching their deadlines.

Prioritize:
- Closing within 24 hours.
- Closing within three days.
- Closing within seven days.
- Recently amended procurement.
- Upcoming submission opening dates.
Use the actual current time in Asia/Kolkata.

Do not retain expired opportunities as Verified Active.

Report new, expired, cancelled and unresolved opportunities separately.

Do not treat the previously reported 15 active tenders as a mandatory target.

21. COMPLETE THE 27 UNFINISHED SCAN CHECKPOINTS
Inspect whether the original Comprehensive Scan still has unfinished checkpoints.

The previous baseline was 249 of 276 completed.

Do not start a new full scan simply to recover these pages.
Investigate the 19 redirects
Determine whether each redirect represents:
- Legitimate portal navigation.
- Incorrect or outdated URL.
- Session initialization.
- Session expiration.
- CAPTCHA.
- Authentication requirement.
- Portal maintenance.
- Changed procurement route.
- Access restriction.
- Adapter defect.
Inspect actual redirect chains and safe response metadata.

Correct legitimate navigation problems.

Do not expose session credentials.

Do not repeatedly retry established access restrictions.
Recover the two timeouts
Retry only eligible affected pages.

Respect configured cooldown and backoff.
Recover the six deferred buyer pages
Determine why the pages were deferred.

Investigate scheduling, resource limitations, interrupted workers, pagination dependencies and human-assistance requirements.

Complete all feasible unfinished work.

Preserve exact checkpoints for blocked work.
Preserve completed pages
All previously completed checkpoints must remain intact.

If 52 of 100 pages are complete, Resume Remaining Pages must process only the remaining 48.

Handle noncontiguous gaps correctly.

If pagination changes, perform the minimum necessary reconciliation.

Do not falsely mark blocked pages completed.

22. COMPLETE THE 13 PARTIAL CONNECTORS
Identify the current partial connectors directly from the source registry.

The previous reported count was 13.

For each connector, identify:
- Source name.
- Source identifier.
- Official URL.
- Implementation module.
- Working discovery routes.
- Missing discovery routes.
- Public listing coverage.
- Active procurement search.
- Buyer search.
- Organization search.
- Date-window search.
- Pagination.
- Archives.
- Generic procurement notices.
- Tender detail retrieval.
- Official document retrieval.
- BOQ retrieval.
- Corrigendum retrieval.
- Cancellation verification.
- Withdrawal verification.
- Retender verification.
- CAPTCHA requirements.
- Permission restrictions.
Classify every missing capability as:
- Internal engineering work.
- Parser improvement required.
- Human interaction required.
- External permission required.
- Temporarily unavailable.
- Unsupported by official source.
- Not applicable.
Implement all genuinely feasible capabilities.

Validate actual official retrieval, parsing, PostgreSQL ingestion and frontend visibility.

Do not simply rename a Partial connector as Complete.

Keep listing, document and legal verification capabilities separate.

23. IMPROVE CPPP AND REGIONAL PORTAL COVERAGE
Prioritize the official portals responsible for unfinished checkpoints.

Investigate:
- CPPP.
- CPPP ePublishing.
- Punjab eProcurement.
- Chandigarh eTenders.
- Himachal Pradesh eTenders.
- Haryana eTenders.
- Uttarakhand eTenders.
- Jammu and Kashmir eTenders.
Use shared connector components where these portals legitimately share architecture.

Improve supported:
- Active tender listings.
- Closing-date searches.
- Organization listings.
- Buyer-specific searches.
- Relevant equipment discovery.
- Archive navigation.
- Tender detail pages.
- Official document retrieval.
- Relevant amendment retrieval.
Preserve independent source health, retry eligibility and checkpoint history.

Do not bypass CAPTCHA, authentication or access restrictions.

24. CONTINUE INTELLIGENT GEM DISCOVERY
The previous Comprehensive Scan completed all 212 planned GeM pages.

Do not rebuild the functioning GeM discovery architecture.

Preserve:
- Category searches.
- Buyer searches.
- Consignee searches.
- Date-window partitioning.
- Dynamic pagination.
- Exact checkpoint recovery.
Validate the newer Almora and Nainital search routes.

Continue targeted regional procurement discovery.

Inspect generic hospital-equipment and ICU procurement packages where equipment may not appear in the listing title.

Do not restore artificial Comprehensive Deep Scan page ceilings.

Do not inflate candidate counts through irrelevant nationwide searches.

Respect portal access restrictions and rate limits.

25. PRESERVE HLL HIMACHAL VERIFICATION
The previous report identified HLL procurement for 164 target devices across four Himachal facilities.

Official bid:

https://bidplus.gem.gov.in/showbidDocument/10213965

Reported closing:

9 December 2026 at 17:00 IST.

Verify the current:
- Equipment families.
- Quantity by equipment.
- Quantity by consignee.
- Quantity by facility.
- Total qualifying target devices.
- Delivery geography.
- Official status.
- Applicable amendments.
- Effective closing deadline.
Do not double-count equipment quantities.

Use this as a regression case demonstrating successful multi-item, multi-facility regional procurement verification.

Preserve all official documents and supporting evidence.

26. RESOLVE GMC CHAMBA C-ARM
The previous reports identify GMC Chamba procurement with a published submission window:
- Opening: 4 December 2026 at 17:30 IST.
- Closing: 17 December 2026 at 12:00 IST.
The original package and legal verification remained unresolved.

Investigate legitimate current official access.

Obtain where permitted:
- Exact tender identity.
- Official original package.
- Purchased C-arm equipment.
- Quantity.
- Buyer.
- Contractual consignee.
- Delivery location.
- Submission opening.
- Submission closing.
- Applicable amendments.
- Current procurement status.
Do not promote the record merely because the opening date has arrived.

Require adequate evidence.

If sufficient evidence exists before submissions open, classify it appropriately as Verified Upcoming.

If submission is open and all required checks pass, permit Verified Active classification.

If access remains restricted, provide exact official retrieval instructions.

Do not repeat an already diagnosed unsuccessful redirect workflow.

27. RESOLVE AIIMS KICHHA INFUSION PUMPS
Previous reports identify procurement for 109 syringe infusion pumps delivered to AIIMS Kichha.

Reported submission closing:

7 December 2026 at 11:00 IST.

The saved 4 November amendment leaves unresolved questions involving:
- Effective maximum flow rate.
- Maintenance pricing.
- Whether the amended maintenance price range is 3–5%.
Inspect all applicable official documents and amendments.

Check for newly published buyer clarification.

If clarification exists, apply it using exact authoritative evidence.

If no clarification exists:
- Preserve the unresolved contractual conditions.
- Present the verified procurement facts separately.
- Consolidate duplicate review tasks.
- Identify exact clauses requiring clarification.
- Avoid repeated reprocessing of unchanged documents.
Do not invent buyer clarification.

Do not contact the buyer without explicit user authorization.

28. PRIORITIZE UTTARAKHAND PROCUREMENT DISCOVERY
Uttarakhand remains the only region without a reported Verified Active opportunity across previous development phases.

Inspect the actual latest regional distribution before proceeding.

Prioritize:
- AIIMS Rishikesh.
- AIIMS Kichha.
- Government Doon Medical College.
- GMC Haldwani.
- GMC Srinagar Garhwal.
- GMC Almora.
- NHM Uttarakhand.
- Medical Education Department.
- State Health Department.
- District hospitals.
Use supported institution, buyer, consignee and equipment searches.

Inspect generic hospital procurement and BOQ attachments.

Do not fabricate opportunities to fill geographic gaps.

Clearly distinguish no opportunities found in the checked scope from incomplete discovery coverage.

29. INVESTIGATE THE 283 ATTACHMENT REVIEW DISPOSITIONS
The previous Phase 9 report stated that 283 attachment reviews remained unresolved.

Searchable reasons were added, but the count did not decrease.

Determine the actual current attachment inventory.

For every unresolved attachment, establish:
- Whether a local copy exists.
- Whether extraction succeeded.
- Whether its document role is known.
- Whether the parent tender identity is known.
- Whether purchased equipment appears.
- Whether supporting specifications appear.
- Whether delivery evidence appears.
- Whether it contains an amendment.
- Whether it duplicates another document.
- Whether it is unrelated.
- Whether it is historical.
- Whether human interpretation is genuinely necessary.
- Whether further official evidence is required.
Investigate whether the pipeline incorrectly requires each attachment to independently establish a complete tender identity, equipment, quantity, geography and deadline.

That is a possible architectural problem to investigate, not an established finding.

Resolve every automatically recoverable case using reliable evidence.

Do not rename unresolved work solely to reduce the count.

30. IMPLEMENT DOCUMENT-ROLE-AWARE VERIFICATION
Distinguish the actual role of each official document.

Supported roles should include:
- Original tender.
- BOQ.
- Technical specification.
- Financial schedule.
- Consignee schedule.
- Delivery schedule.
- Corrigendum.
- Cancellation notice.
- Retender notice.
- Reverse-auction notice.
- Award notice.
- Administrative attachment.
- Duplicate publication.
Apply appropriate evidence requirements to each role.

For example:
- A technical specification can establish equipment characteristics.
- A BOQ can establish actual purchased items and quantities.
- A consignee schedule can establish delivery geography.
- A corrigendum can establish a revised deadline.
- A cancellation notice can establish legal status.
No single supporting attachment needs to establish every procurement fact.

Combine evidence only where exact official references or verified procurement relationships establish that documents belong together.

Preserve document provenance and page-level evidence.

Distinguish document processing completion from tender verification completion.

Automatically resolve attachment review dispositions when the document's intended evidence contribution has been successfully established.

Do not dismiss genuine ambiguity.

31. COMPLETE THE UNREAD DOCUMENT PAGE
The previous report identified one document with an unread page.

Identify the exact file and page.

Determine why previous processing failed.

Where meaningful recovery methods remain, use:
- Alternative local PDF text extraction.
- Text-coordinate extraction.
- Table extraction.
- Alternative rendering resolution.
- Image preprocessing.
- Local OCR.
- Appropriate English or Hindi language models.
Process only unread content where possible.

Do not repeat identical failed OCR operations.

Preserve the original document.

If the page is genuinely unreadable, retain a clear requirement for a better official copy or issuer confirmation.

Do not invent missing text.

32. PRESERVE AND EXTEND GTE LEGAL VERIFICATION
The previous Raipur GTE deadline conflict was reportedly reconciled through dated official GeM corrigenda.

Official corrigendum:

https://bidplus.gem.gov.in/bidding/bid/viewCorrigendum/9784325

Reported effective closing:

3 December 2026 at 15:00 IST.

Preserve exact amendment chronology and supporting evidence.

Use this as a regression case for GTE deadline reconciliation.

Do not assume resolving a deadline also proves delivery within the target regions.

Maintain independent equipment and geographic checks.

Extend verified GTE legal workflows to other eligible records.

Support:
- Official GTE tender identity.
- Current open status.
- Original closing deadline.
- Effective revised closing deadline.
- Corrigenda.
- Cancellation.
- Withdrawal.
- Relevant material amendments.
Do not assume standard GeM status mechanisms necessarily establish GTE-only legal status.

33. COMPLETE REVERSE-AUCTION AND RETENDER HANDLING
The two previously tracked reverse auctions reportedly remain in Financial Evaluation.

Check whether new official evidence exists.

Track:
- Parent tender identity.
- Financial evaluation.
- Auction announcement.
- Scheduled auction.
- Active auction.
- Completed auction.
- Award pending.
- Awarded procurement.
- Cancellation.
- Supplier eligibility where explicitly established.
Keep reverse auctions separate from ordinary open tenders.

Do not assume new suppliers can participate.

Preserve the confirmed cancellation of the SKIMS procurement for 25 ICU ventilators.

Investigate a successor only where official evidence or a meaningful additional search route exists.

Create a retender relationship only when exact official evidence establishes the replacement procurement.

Do not infer retenders from similar titles or quantities alone.

34. COMPLETE ADVANCED AMENDMENT VERIFICATION
Improve handling of:
- Technical specification revisions.
- Quantity revisions.
- Delivery revisions.
- Equipment-line changes.
- Commercial condition revisions.
- Eligibility revisions.
- Multiple amendments.
- Scanned amendments.
- Attachment-bearing corrigenda.
Record:
- Original tender identity.
- Amendment identity.
- Publication date.
- Affected field.
- Previous value.
- Revised value.
- Supporting document.
- Supporting page or section.
- Verification outcome.
Preserve chronological history.

Do not allow old amendments to overwrite newer applicable amendments.

Do not silently resolve ambiguous contractual terms.

Where buyer clarification is genuinely required, create a precise actionable review task.

35. COMPLETE PERMITTED CAPTCHA SESSION CONTINUATION
Manual portal access and standalone imports already work.

Implement and validate same-session continuation wherever source policies permit it.

Required workflow:
1. Detect CAPTCHA.
2. Save the exact affected source, query and checkpoint.
3. Pause only the affected job.
4. Release worker capacity.
5. Open the official portal in a visible local browser.
6. Allow the user to complete CAPTCHA manually.
7. Detect legitimate session readiness.
8. Continue permitted unfinished work.
9. Persist actual observations.
10. Update source coverage accurately.
Handle session expiry, repeated challenges, cancellation and deferred assistance.

Do not use:
- Automatic CAPTCHA solving.
- CAPTCHA-solving services.
- Stealth plugins.
- Fingerprint spoofing.
- Proxy rotation to evade access controls.
- Challenge replay.
- Authentication bypass.
If the source does not permit automated continuation, retain manual retrieval and standalone import.

If live validation requires human participation, provide a specific human-validation task.

Do not claim live CAPTCHA validation based solely on simulated tests.

36. IMPROVE ERROR HANDLING AND RECOVERY
Preserve independent source retry controls.

Every failed, partial or blocked verification task must explain the actual reason.

Distinguish:
- Network failure.
- Timeout.
- Rate limit.
- Deferred work.
- Portal redirect.
- Session expiration.
- CAPTCHA requirement.
- Permission restriction.
- Missing official document.
- Parser defect.
- OCR failure.
- Ambiguous purchased equipment.
- Unknown delivery allocation.
- Buyer clarification required.
- Awaiting future official evidence.
Provide appropriate recovery actions.

Do not indiscriminately queue permanently blocked work.

Do not repeatedly execute unchanged failed operations.

Allow recovery when new evidence, a parser improvement, legitimate access or an eligible retry interval makes further processing meaningful.

37. PRESERVE DATA AND APPLICATION ISOLATION
Preserve:
- Canonical tender records.
- Official observations.
- Protected documents.
- SHA-256 hashes.
- Equipment evidence.
- Buyer and consignee evidence.
- Delivery schedules.
- Regional quantities.
- Corrigenda.
- Deadline histories.
- Manual decisions.
- Completed checkpoints.
- Verification history.
- Source diagnostics.
- Backups.
- User configuration.
- Existing useful tests.
Preserve all 88 disabled AIIMS Jammu institutional observations.

Keep the separate AIIMS Jammu institutional connector disabled.

Continue discovering relevant AIIMS Jammu procurement through permitted national and other official sources.

Do not modify older GeM Tracker repositories.

Do not merge separate CriticalCare databases.

Create and validate an application-specific backup before significant migrations.

Do not execute destructive Git operations.

38. PRESERVE STORAGE AND PERFORMANCE
Preserve all protected originals, subject to the actual current inventory.

The previous reported inventory was 556 originals.

Verify document hashes and sizes.

Preserve existing:
- Configurable storage budgets.
- Evidence-aware cache eviction.
- Document pinning.
- Log rotation.
- Backup retention.
- Low-disk safeguards.
- PostgreSQL storage diagnostics.
Do not delete important evidence to meet a soft cache limit.

Do not delete canonical tender records during routine cleanup.

Measure actual storage growth and verification throughput.

Inspect PostgreSQL query execution plans and queue bottlenecks where necessary.

Use appropriate:
- Indexes.
- JSONB.
- Transaction boundaries.
- Atomic job claiming.
- Worker leases.
- Idempotency.
- Connection pooling.
- Full-text search.
- Trigram search.
Keep PostgreSQL as the exclusive application database.

Do not introduce SQLite, Vercel or cloud infrastructure.

39. COMPLETE DAILY OPERATIONAL CONFIGURATION
Scheduled scans were previously disabled.

Verify the actual current configuration.

Do not enable disabled schedules without explicit user authorization.

Prepare and validate configurable schedules for:
- Daily Quick Scan.
- Automatic verification of newly discovered candidates.
- Active tender freshness checks.
- Upcoming tender rechecks.
- Weekly Comprehensive Deep Scan.
- Eligible verification recovery.
- Safe storage cleanup.
- Local backups.
Use Asia/Kolkata.

Display:
- Schedule enabled or disabled.
- Last execution.
- Next execution.
- Missed execution.
- Worker availability.
- Pending verification work.
- Last official verification.
When the user manually starts a scan, ensure eligible discovery follow-up verification runs without requiring a separate manual action, unless the user has explicitly disabled that behavior.

Do not claim scans run while the Mac is powered off.

Preserve interrupted work for recovery when the required services become available.

40. MANDATORY REGRESSION TESTING
Preserve the previous 501 backend tests and 12 browser tests, subject to the actual current test inventory.

Add meaningful tests for:
1. Awaiting Verification dashboard predicate.
2. Dashboard count and register consistency.
3. Outside-region classification.
4. Expired record handling.
5. Excluded equipment handling.
6. Cancelled procurement handling.
7. Independent equipment and geographic states.
8. Automatic verification job creation.
9. Atomic discovery and follow-up job creation.
10. Missing-job reconciliation.
11. Duplicate verification-job prevention.
12. Verification-stage continuation.
13. Recovery of partially completed verification.
14. Verification worker restart.
15. Stale official-status refresh.
16. Unknown deadline recovery.
17. Exact submission closing versus opening distinction.
18. Equipment-specific delivery verification.
19. Document-role-aware verification.
20. Supporting specification evidence.
21. Attachment review resolution.
22. Multi-document procurement evidence.
23. Verification monitor counts.
24. Verify All Eligible Candidates.
25. Bulk-action eligibility.
26. Prevention of permanently blocked retry loops.
27. Redirect classification.
28. Deferred buyer-page recovery.
29. Timeout recovery.
30. Exact remaining-page continuation.
31. Connector capability reporting.
32. HLL regional quantity allocation.
33. GMC Chamba upcoming status.
34. Kichha unresolved amendment handling.
35. GTE deadline chronology.
36. Reverse-auction lifecycle.
37. SKIMS cancellation preservation.
38. CAPTCHA manual fallback.
39. Application-instance and database isolation.
40. Protected-document integrity.
41. Backup restoration.
42. Schedule recovery.
Use an isolated PostgreSQL test database.

Do not perform destructive tests against production data.

Run:
- Complete backend test suite.
- Browser test suite.
- TypeScript checks.
- Production frontend build.
- Controlled real-source validation of changed connectors.
Document all skipped tests and reasons.

Do not launch unnecessary duplicate comprehensive scans.

41. INDEPENDENT VALIDATION
The previous independent reviewer reproduced scan and register results.

Preserve those findings.

Independently validate the new verification pipeline and dashboard changes.

Inspect:
- The actual 213-record baseline cohort.
- Verification classification predicates.
- Automatic job creation.
- Missing-job reconciliation.
- Queue completeness.
- Bulk verification controls.
- Verification progress accounting.
- Outside-region classification.
- Expired and excluded records.
- Official evidence freshness.
- Equipment and delivery matching.
- Deadline accuracy.
- Source recovery.
- Application-instance isolation.
- Storage safeguards.
- Backup and restore.
- Local application security.
Compare database queries, backend API responses and actual browser results.

Fix all feasible critical and high-severity internal defects.

Do not claim independent validation beyond the actual reviewed scope.

42. REQUIRED IMPLEMENTATION ORDER
Stage A — Identify the correct application
Inspect the Desktop application on port 3001.

Identify its exact code, database, workers and storage.

Protect existing application copies.
Stage B — Urgent procurement checks
Recheck near-term active deadlines.

Inspect Chamba, Kichha and HLL.
Stage C — Audit the 213 awaiting-verification records
Identify the actual classification logic.

Reconcile the dashboard count against the genuine outstanding verification workload.

Correct inaccurate predicates.
Stage D — Automatic verification engineering
Complete the discovery-to-verification pipeline.

Implement missing-job reconciliation.

Fix incomplete-stage recovery.

Add verification breakdowns and appropriate controls.
Stage E — Process the existing backlog
Run eligible verification work.

Recover missing documents, equipment evidence, geography, deadlines and status.

Preserve precise outcomes for every baseline record.
Stage F — Source engineering
Investigate the remaining scan checkpoints.

Complete feasible capabilities in the partial connectors.
Stage G — Attachment intelligence
Investigate the remaining attachment review dispositions.

Complete document-role-aware verification.

Resolve the unread page where feasible.
Stage H — Legal verification and human assistance
Complete feasible GTE, retender, reverse-auction and material amendment processing.

Validate permitted CAPTCHA continuation.
Stage I — Final validation
Run all appropriate tests.

Complete independent review.

Validate production operation, storage, backups and recovery.

Update documentation.

Implement actual improvements during every stage.

Do not stop after producing an audit.

43. PRESERVE PROGRESS ACROSS AGENT USAGE LIMITS
Previous development work was interrupted by usage limits.

Create or update:

docs/phase10-progress.md

After each meaningful implementation milestone, record:
- Completed task.
- Files modified.
- Database migrations.
- Tests executed.
- Tests remaining.
- Live validation performed.
- Active scan identity.
- Verification run identity.
- Completed verification cohort.
- Remaining verification cohort.
- Outstanding checkpoints.
- Current blockers.
- Exact next action.
Persist actual scan and verification progress in PostgreSQL.

Do not rely on agent conversation history alone.

If the development session is interrupted, the next session must resume without repeating completed work.

Preserve existing in-progress modifications.

Do not falsely mark incomplete validation complete.

44. REQUIRED FINAL VERIFICATION REPORT
Create:

docs/phase10-verification-backlog-resolution.md

Include an accountable outcome for every one of the original 213 Awaiting Verification records.

Report:
- Successfully verified as currently active.
- Successfully verified as upcoming.
- Verified outside target regions.
- Confirmed excluded equipment.
- Confirmed expired.
- Confirmed cancelled or withdrawn.
- Existing classification corrected.
- Duplicate verification task resolved.
- Genuine manual judgment required.
- Buyer clarification required.
- External access restriction.
- Awaiting future official evidence.
- Remaining eligible automatic verification.
- Other unresolved engineering defect.
Use unique canonical tender IDs.

Provide separate evidence dimensions and a primary disposition per record.

Do not double-count tender outcomes when calculating the total resolved cohort.

Preserve all records and historical evidence.

Distinguish successful verification from changes caused by expiry or exclusion.

45. FINAL MEASURED IMPLEMENTATION REPORT
Update:
- docs/implementation-report.md
- docs/source-verification.md
- docs/final-requirements-matrix.md
- docs/operations-runbook.md
- docs/phase10-progress.md
- docs/phase10-verification-backlog-resolution.md
- docs/phase10-source-completion.md
- docs/phase10-attachment-resolution.md
- docs/phase10-final-validation.md
Report actual before-and-after metrics:
Metric	Starting reported baseline	Final actual value
Discovered candidates	279	Measure
Confirmed target equipment	221	Measure
Verified target-region delivery	Measure	Measure
Confirmed outside-region delivery	Measure	Measure
Unknown delivery geography	Measure	Measure
Verified Active	15	Measure
Verified Upcoming	Measure	Measure
Published Upcoming	Measure	Measure
Likely Active	11	Measure
Awaiting Verification	213	Measure
Genuine actionable verification backlog	Measure	Measure
Deadline Unknown	18	Measure
Expired	50	Measure
Recently Discovered	67	Measure
Eligible automatic verification jobs	Measure	Measure
Verification jobs completed	Measure	Measure
Human review required	Measure	Measure
External evidence required	Measure	Measure
Attachment reviews	Previously 283	Measure
Unread content	Previously one page	Measure
Partial connectors	Previously 13	Measure
Completed scan checkpoints	Previously 249	Measure
Protected originals	Previously 556	Measure
Passing backend tests	Previously 501	Measure
Passing browser tests	Previously 12	MeasureDo not present historical baselines as fresh measurements.

Provide actual database-derived counts.

Explain overlapping dashboard groups.

Provide individual outcomes for the original incomplete checkpoints and partial connectors.

Report new discoveries separately from verification of previously discovered tenders.

46. FINAL DISPOSITION OF OUTSTANDING REQUIREMENTS
Classify every remaining issue according to its actual nature.
Internal engineering defect
A specific software problem that can be fixed through further implementation.
External access restriction
Requires legitimate portal access or permission.
Human judgment
Requires actual manual interpretation.
Buyer clarification
Requires new authoritative information from the procuring organization.
Future official evidence
Requires an amendment, award, legal-stage update or other document not currently published.
Routine maintenance
Requires periodic scanning, verification freshness or ordinary connector updates.
User-disabled functionality
Intentionally disabled by the user.

Do not present external evidence limitations as ordinary software failures.

Do not present unresolved software defects as external limitations merely to declare the phase complete.

47. FINAL ACCEPTANCE CRITERIA
Phase 10 must establish the following:
1. The correct application instance is identified and protected.
2. Every one of the original 213 Awaiting Verification records has been audited.
3. Dashboard counts match actual register queries.
4. The genuine actionable verification backlog is clearly distinguished from historical, outside-region and excluded procurement.
5. Newly discovered relevant tenders automatically receive eligible verification jobs.
6. Missing verification jobs are detected and recovered.
7. The verification queue does not remain idle while eligible work exists.
8. Verification stages can resume without repeating completed work.
9. All feasible verification work in the baseline cohort is processed.
10. Remaining unresolved records have precise reasons and next actions.
11. Unknown deadlines are resolved wherever official evidence permits.
12. Document-role-aware verification reduces unnecessary attachment review where justified.
13. Feasible unfinished source checkpoints are recovered.
14. Feasible missing connector capabilities are implemented.
15. Protected originals and existing records remain intact.
16. The independent audit verifies the corrected workflow.
17. Automated tests and production build succeed.
18. Daily procurement operation is reliable.
Do not require the Awaiting Verification count to become artificially zero.

Do require the number of eligible but unprocessed automatic verification tasks to reach zero after a completed, uninterrupted, resource-permitted verification run over the defined cohort.

If work remains eligible, explain precisely why it has not yet been processed.

48. FINAL EXECUTION DIRECTIVE
CriticalCare is already an operational local procurement intelligence application.

The immediate problem is no longer simply finding tenders.

The problem is ensuring that discovered tenders are properly verified, accurately classified and converted into usable procurement intelligence.

The historical dashboard baseline was:

279 discovered candidates, 218 equipment-confirmed records, 15 Verified Active, 11 Likely Active and 213 Awaiting Verification.

Make the 213-record verification backlog the highest engineering priority.

Do not spend the entire phase discovering additional tenders while existing potentially relevant opportunities remain unprocessed.

Do not merely rename verification categories.

Do not hide unresolved procurement.

Do not delete outside-region or historical records.

Do not weaken Verified Active standards.

Do not artificially increase active tender counts.

Do not repeat completed scans unnecessarily.

Do not perform redundant downloads or OCR.

Do not create endless retry loops.

Do not bypass procurement portal restrictions.

Do not modify the wrong application instance.

Keep Python, PostgreSQL and Next.js entirely local.

Complete all feasible internal engineering work.

Make every remaining unresolved procurement explainable and actionable.

Leave the correct CriticalCare application running locally with its data, documents, checkpoints and historical evidence preserved.

Deliver actual implementation, completed eligible verification work, regression tests, official-source validation, independent review and measurable before-and-after results.

The final objective is not a dashboard containing hundreds of discovered but unexplained candidates. The objective is a reliable automated procurement intelligence application that actively verifies new opportunities, accurately classifies existing records, and requires human intervention only when the official evidence or access conditions genuinely demand it.
