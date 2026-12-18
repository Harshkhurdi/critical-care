# CriticalCare implementation and verification

## December 2026 master remediation

The current Desktop release uses schema `0043_submission_safety`, the shared tender register, regional scan previews, scoped portal revalidation and evidence-stage recovery. The production smoke checks, before-and-after statistics, independent review, backup restore and unresolved items are recorded in the [master remediation report](final-remediation-progress.md). [Requirement dispositions](final-requirements-matrix.md)

## Historical Phase 9 Desktop results

The selected release runs at [127.0.0.1:3001](http://127.0.0.1:3001). Its API binds to port 8766. PostgreSQL uses the Desktop workspace's private socket, database `criticalcare` and schema revision `0037_hll_listing_verification`. Startup now refuses a symbolic link at the runtime, PostgreSQL data, or socket path. The original services use their own runtime. [Independent validation](phase9-final-validation.md)

| Measure | Opening, 2 Dec 11:12 IST | Observed, 2 Dec 21:30 IST |
| --- | ---: | ---: |
| Discovered tenders | 268 | 279 |
| Confirmed target equipment | 209 | 218 |
| Verified target-region delivery | 46 | 46 |
| Confirmed outside-region delivery | 176 | 180 |
| Unknown delivery geography | 46 | 53 |
| Verified Active | 14 | 15 |
| Verified Upcoming | 0 | 0 |
| Published Upcoming | 1 | 1 |
| Likely Active | 8 | 11 |
| Expired in register | 44 | 50 |
| Cancelled in register | 1 | 1 |
| Needs an original | 1 | 1 |
| Needs evidence from a saved original | 15 | 22 |
| Requires review in the verification queue | 3 | 4 |
| Immediate retryable-stage disposition | 9 | 7 |
| Linked files / manual attachment dispositions | 315 / 283 | 315 / 283 |
| Attachments with unread pages | 1 | 1 |
| Implemented connectors | 23 | 23 |
| Automated validated / partial for latest scopes | 9 / 14 | 10 / 13 |
| Protected originals | 545 | 556 |
| Protected original bytes | 402,073,890 | 403,620,500 |
| Backend tests passed | 484 | 501 |
| Routine browser tests passed | 12 | 12 |

The original Comprehensive Deep Scan settled at **249 of 276**. All 160 opening completed checkpoints remained intact. The run recovered 31 GeM pages and discovered 58 additional pages inside existing search windows. Its 27 exceptions are 19 redirects, two Jammu and Kashmir timeouts and six deferred buyer pages. The new scoped worker run committed **12 of 12** starting pages, with 243 listing observations across HLL, ICMR, SKIMS and the two new GeM Uttarakhand scopes. It yielded three historical HLL candidates. [Connector results](phase9-source-completion.md)

The earliest Verified Active bid is **GEM/2026/B/8051265**, closing 3 December at 15:00 IST. **GEM/2026/B/8258438** has a later official closing of 4 December at noon. Both exact checks completed on 2 December. **GEM/2026/B/8216457** moved into Verified Active for Punjab and closes 10 December at 09:00 IST. Six records outside the opening Verified Active set reached their published deadlines, and the opening active set had no newly expired or cancelled record. SKIMS remains cancelled. The HLL bid retains 164 target devices within a 190-unit package, for four Himachal Pradesh hospitals. [Evidence and exact official links](phase9-evidence-resolution.md)

The 15 active tenders account for 16 regional memberships. Punjab has two, Chandigarh six, Himachal Pradesh one, Jammu and Kashmir five, Haryana two and Uttarakhand zero. One tender has verified delivery in two regions.

The evening GeM status refresh found the dated corrigendum chronology matching the Raipur GTE listing. It established 3 December at 15:00 IST as the effective deadline for `GEM/2026/B/7942368`. The GTE-only cancellation and withdrawal checks remain incomplete. The two older GeM reverse auctions again returned Financial Evaluation. The two eligible auction connection retries settled with no supported result stage. At 21:30 the verification worker had zero queued or running jobs. [Evening legal checks](phase9-evidence-resolution.md#evening-legal-checks-on-2-december)

The attachment view now shows a manual-only queue and individual reason totals across every matching file. Its 283 manual cases include 235 supporting terms needing context, 34 without resolved purchase-line evidence, five incomplete or conflicting extractions, six unsupported formats, one restricted original, one material-terms review and one unread page. The 16 prior duplicate consolidations remain recorded. No additional equivalent review group met the checksum, official-link and tender-scope requirements. A local visual check of the one unread page revealed only scanner edges and specks. [Attachment and legal outcomes](phase9-evidence-resolution.md)

The complete Phase 9 pre-change archive, `criticalcare-20261202T054230Z-711fb44b.tar.gz`, is 373,564,016 bytes. Its SHA-256 is `afe2e954c00881c01e4b8e236d6e329ad4d13ed50950ca8c2679f5c9e42242fd`. Restore created a separate database and separate evidence directory. The local production instance remained available. The production Next.js build and TypeScript checks passed. The optional browser test for another live scan was skipped, with live ingestion separately exercised by the scoped 12-page run. [Validation](phase9-final-validation.md)

The release check rehashed all 556 live originals and 545 restored originals and found zero size or digest mismatches. Every restored original still exists in the live inventory. All ten stored columns of the 88 disabled AIIMS Jammu observations match the restored copy, with zero scan pages for that institutional source. A read-only query checked all 15 active bids for distinct issuer IDs, current legal checks and corrigenda, protected identity-matched originals and equipment-specific target delivery. All 15 satisfied those checks.

| Remaining work | Current disposition |
| --- | --- |
| Further internal engineering | Broader institutional archives, named buyer coverage and corroborated postal references remain open for additional source work. Attachment exception counts identify which work is actionable. |
| External restriction | NIC access, some institutional routes and restricted files require official availability or permissions. A visible challenge and a permitted reproducible session are required to demonstrate same-session continuation. |
| Buyer clarification | Kichha's confirmed 7 December 11:00 IST closing does not settle maximum flow, bolus and maintenance pricing. One canonical material review remains. |
| Future or uncollected official evidence | Chamba needs the original package, contractual delivery and exact legal check. The Raipur GTE closing is reconciled and independent GTE-only legal checks remain incomplete. Auction completion or award and an exact SKIMS successor remain unsupported. |
| Human interaction | Six unsupported attachment formats and the restricted attachment need a usable official copy. The unread page needs a clearer copy or issuer confirmation. |
| Routine operations | Use the exact deadline watchlist, historical scan recovery and ordinary local backup flow. |
| User-disabled | Scheduled scans remain off and the separate AIIMS Jammu connector stays disabled. |

See the [operations runbook](operations-runbook.md) for the daily Desktop workflow.

## Phase 8 measured results

### Desktop release on 2 December 2026

The selected Desktop workspace is serving [its own dashboard](http://127.0.0.1:3001) with the API on port 8766 and private PostgreSQL at revision `0037_hll_listing_verification`. The default port pair remains available to other workspaces. The Desktop health endpoint reported all ten checks ready. The host guard rejected an unrelated host with HTTP 400 and the API rejected a write carrying the other local origin with HTTP 403.

| Measure | Phase 7 baseline | Desktop live at 11:04 IST |
| --- | ---: | ---: |
| Discovered tenders | 237 | 268 |
| Confirmed equipment | 187 | 209 |
| Verified target-region delivery | 39 | 46 |
| Unknown delivery geography | 32 | 46 |
| Verified Active | 13 | 13 |
| Verified Upcoming / Published Upcoming | 0 / 1 | 0 / 1 |
| Likely Active | 7 | 8 |
| Cancelled | 0 | 1 |
| Current cases needing an original, saved-evidence work or review | 13 | 19 |
| Tenders whose immediate disposition is an eligible unfinished stage | — | 9 |
| Linked attachment inventory / manual dispositions | 313 / 298 | 315 / 283 |
| Exact duplicate reviews consolidated | 0 | 16 |
| Original files requiring OCR | 2 | 1 |
| Registered sources / implemented connectors | 43 / 23 | 43 / 23 |
| Latest automated validated / partial | 18 / 5 | 9 / 14 |
| Protected originals | 512 | 545 |
| Protected original bytes | 395,309,313 | 402,073,890 |
| Backend regressions passed | 455 | 484 |
| Routine browser regressions passed | 12 | 12 |

The evidence count combines one missing original, fifteen saved-original cases and three reviews. Nine other cases have an eligible unfinished stage as their immediate disposition. The comprehensive run had completed 132 of its then-planned 193 pages. The brief operator pause for the SKIMS check resumed the same scan and retained its committed pages. New discovery added unknown addresses. Three frozen JKMSCL records moved into verified regional delivery and one frozen ICMR record moved to outside the target regions. [Geography register](phase8-geography.md)

HLL's exact GeM bid is Verified Active after the official HLL listing, both identical bid originals and the GeM exact status/corrigendum check passed. The contractual schedule names 164 devices in Himachal Pradesh. SKIMS has one canonical record with 25 devices for Jammu and Kashmir and a confirmed exact GeM cancellation. [Procurement evidence](phase8-evidence-resolution.md) · [Legal evidence](phase8-legal-evidence.md)

The Desktop release records spreadsheet coverage by worksheet and row and retains checkpoints by protected digest and parser version. Remaining unsupported limits are reported alongside partial results. The independent review compared all 88 Jammu observation rows with the restored baseline, checked the original hashes and confirmed no automated pages for the disabled source. [Independent audit](phase8-final-audit.md) · [Operations runbook](operations-runbook.md)

Of the 283 manual attachment cases, 275 have extracted content, seven await manual retrieval and one retains an unread OCR page. The extracted group contains 191 buyer-terms files, 49 product specifications, 24 BOQ documents, ten BOQ line-item files and one corrigendum. These statuses describe the remaining attachment action. A bid can have separately verified contractual evidence.

The upgraded Desktop database and originals were saved in `criticalcare-20261202T052833Z-2febe993.tar.gz` (373,035,011 bytes). Its SHA-256 receipt is `8a752b6b5ffea85f91e5c092b4138e4626c00018d3428cc50376f6a0b0668a17`. The 30 November complete archive was restored and checked in isolation.

From the Phase 7 baseline through 11:05 IST on 2 December, the worker recorded 416 listing fetch/parse calls at a mean of 2.690 seconds, 75 document retrievals at 1.259 seconds, 53 PDF extractions at 0.780 seconds, six OCR calls at 0.747 seconds, and 428 database persistence calls at 0.018 seconds. The mean includes unsuccessful calls. The traces recorded 142 listing failures and eight retrieval failures. The 17 available processing stages in Insights distinguish observed timings from any unmeasured stage for a particular adapter.

### 1 December 2026 snapshot

The 1 December 2026, 08:33 IST snapshot uses the existing local PostgreSQL database and live API. It includes the late 30 November scans and the six new scoped HLL, ICMR and SKIMS checkpoints. Review counts and opportunity statuses are time-sensitive. The geographic and verification groups overlap.

| Measure | Phase 7 baseline | Phase 8 snapshot |
| --- | ---: | ---: |
| Discovered tenders | 237 | 257 |
| Confirmed equipment | 187 | 200 |
| Verified target-region delivery | 39 | 41 |
| Unknown delivery geography | 32 | 43 |
| Verified Active | 13 | 13 |
| Verified Upcoming | 0 | 0 |
| Published Upcoming | 1 | 1 |
| Likely Active | 7 | 6 |
| Current evidence cases requiring an original, work on a saved original or review | 13 | 22 |
| Linked attachment inventory | 313 | 315 |
| Manual attachment dispositions | 298 | 283 |
| Exact duplicate reviews consolidated by the new action | 0 | 16 |
| Files still flagged for OCR | 2 | 1 |
| Completed listing checkpoints, all modes | 610 | 739 |
| Registered official sources | 43 | 43 |
| Implemented connectors | 23 | 23 |
| Automated validated and partial | 18 / 5 | 9 / 14 |
| Manual-only, shared publication and permission-required requirements | 32 / 16 / 9 | 32 / 16 / 9 |
| Protected originals | 512 | 534 |
| Protected original bytes | 395,309,313 | 400,478,323 |
| Backend regression passes | 455 | 469 |
| Browser regression passes | 12 | 12 |

The source classifications reflect the last planned scope and the recorded access results. GeM and eight CPPP or state portal connectors had incomplete latest scopes after the broader scan. Both counts still include all 23 implemented connectors. The broad browser scan test is opt-in and was skipped. The six-page production run separately exercised live source ingestion. [Official source verification](source-verification.md) · [Source capability matrix](phase8-source-capability.md)

The verification changes require current positive legal evidence for Verified Upcoming, retain conflicting GTE clocks with source attribution, and permit recovery of an older run’s eligible unfinished pages after a newer run finishes. The dashboard shows 24-hour, three-day, seven-day and fourteen-day Verified Active counts, the latest successful scan, the most recent official check, and material changes awaiting review. The snapshot had **2 / 2 / 3 / 10** cumulative deadline counts. Both 1 December bids had exact GeM status and corrigendum checks from 30 November. [Procurement evidence](phase8-evidence-resolution.md) · [Independent audit](phase8-final-audit.md)

The two OCR cases reused local originals. Five pages became readable in one file. The second has one nearly blank source page with no recoverable text. Exact duplicate review consolidation retained all underlying links and pointed 16 entries to five primary reviews. The independent restoration matched 512 protected files and all 88 disabled AIIMS Jammu observations. [OCR verification](phase8-ocr-evidence.md) · [Operations runbook](operations-runbook.md)

### Remaining engineering and evidence

- **Internal engineering**. Bounded spreadsheet continuation is implemented. Additional evidence is needed for whole-workbook extraction beyond the supported column and result limits, and broader postal reference coverage remains open.
- **External access**. Restricted routes remain in the manual workflow. Same-session continuation still needs a supporting official portal and a live validation. State portal redirects left 14 planned Himachal Pradesh and Uttarakhand pages unfinished.
- **Official evidence**. GMC Chamba needs the original and legal verification. Rishikesh needs the buyer’s effective technical and CAMC clarification. Independent GTE legal clearance and both historic auction end states remain unresolved. The exact SKIMS successor remains unknown.
- **Routine operations**. Scheduling remains off. During normal operation use the Watchlist and recovery controls and review rotating backups. All eight targeted verification gaps initially available after the sweep were either processed or removed from the automatically eligible list by 08:33 IST. [Operations runbook](operations-runbook.md)

## Phase 6 procurement sources and linked evidence

On 28 November 2026, the existing Mac-local dashboard, API and worker ran against PostgreSQL revision `0025_processing_measurements`. The targeted Deep Scan completed all 12 checkpoints and committed 97 observations. HLL contributed 60 observations from four listing pages. Himachal Pradesh and Uttarakhand contributed 28 and nine observations respectively from the public organisation pages. HLL supplied three new candidate records and Himachal Pradesh supplied one. The new GMC Chamba C-arm opportunity opens for submission on 4 December at 17:30 IST and has a published closing of 17 December at 12:00 IST. The project retained it for equipment and legal verification. [Official source verification](source-verification.md)

Phase 6 assessed each of the 43 original source gaps. The outcomes are one partially automated HLL connector, seven shared publications, thirteen manual-only sources, eight requiring permission, seven temporarily unavailable and seven unimplemented. The master matrix contains 82 requirements. PostgreSQL held 38 registered portal records before Phase 6 and 39 after HLL registration. The coverage dashboard shows the actual planned check count, latest results, counts of observed saved tenders and next recovery steps. [32 national and regional outcomes](phase6-sources-national-punjab-jk.md) · [11 priority-region outcomes](phase6-sources-himachal-haryana-uttarakhand.md)

The attachment inventory replayed the exact original 154 URLs from 103 archived parent PDFs. It downloaded the 118 eligible links. Ninety-six files reached structured extraction, 22 retained unread content and 13 downloads shared previously stored content. Six existing tenders gained matched BOQ evidence for review. Thirty-six URLs required manual format or access review before retrieval. The final per-file dispositions were six tender updates and 148 manual reviews, with zero files queued, running or eligible at the completed snapshot. The separate Astra Max audit confirmed the cohort, exposed an issue with supporting-document replay, and verified the corrected boundary. A separate scan of other protected PDFs identified URLs outside this original cohort. [All 154 results](phase6-attachments.md)

The Rishikesh bid `GEM/2026/B/8005002` retains the original 9 November at 12:00 IST submission deadline and the GeM-published extensions to 17 November and 7 December at 11:00 IST. The current corroborated opening is 8 December at 11:00 IST. The 4 November technical corrigendum remains under legal review. The institutional mirror remains separately preserved. [Institutional chronology and originals](https://aiimsrishikesh.edu.in/a1_1/?page_id=2525)

Two reverse-auction originals now have exact parent and announced schedule evidence in PostgreSQL. `GEM/2026/R/775309` names `GEM/2026/B/7966330` and the 24 November 11:00–25 November 11:00 IST window. `GEM/2026/R/775808` names `GEM/2026/B/7991814` and the 24 November 17:00–25 November 17:00 IST window. Both publish automatic extension terms. The worker treats their schedules as auction evidence and still requires independent current-stage and eligibility evidence. [First official auction](https://bidplus.gem.gov.in/showradocumentPdf/10202852) · [Second official auction](https://bidplus.gem.gov.in/showradocumentPdf/10206177)

Processing times now use measured stage boundaries, attempt counts, results and bytes where available. The Insights table shows the first and last measurements in the selected period. It includes listing parsing, requests, pagination, retrieval, document extraction, classification, verified fields and persistence. Timings have bounded retention and existing operations history remains separate. Some adapters do not yet expose separate parsing or extraction spans. [Final requirements matrix](final-requirements-matrix.md)

### Verified PostgreSQL snapshot

The final snapshot below was read at 10:57 IST on 28 November 2026. No new record met the Verified Active gate during Phase 6.

| Measure | Phase 5 | Phase 6 |
| --- | ---: | ---: |
| Discovered tender records | 232 | 236 |
| Confirmed target-equipment records | 175 | 180 |
| Verified target delivery | 35 | 36 |
| Confirmed outside target | 124 | 124 |
| Unknown delivery | 73 | 76 |
| Official open-status evidence | 139 | 141 |
| Exact future deadlines | 123 | 126 |
| Verified Active | 12 | 12 |
| Current evidence backlog | 28 | 28 |
| Backlog records lacking a saved original | 5 | 1 |
| Eligible unfinished-stage retries | 0 | 0 |
| Source requirement entries | 82 | 82 |
| PostgreSQL source registrations | 38 | 39 |
| Automated listing connectors | 18 | 19 |
| Phase 6 coverage classifications | — | 18 automated and validated, 1 automated partial |
| Manual-only source entries | 19 | 32 |
| Unimplemented source entries | 43 | 7 |
| Shared-publication source entries | 1 | 8 |
| Linked-file inventory | Audit count of 154 | 154 persistent records |
| Linked files with structured extraction | — | 96 |
| Existing tenders updated by a linked file | — | 6 |
| New candidates or fully resolved active cases from linked files | — | 0 |
| Protected originals | 226 | 339 |
| Protected original bytes | 38,108,955 | 171,901,774 |
| PostgreSQL bytes | 31,293,967 | 32,659,135 |
| Passing backend tests | 329 | 359 |
| Passing routine browser tests | 11 | 12 |

The five records lacking originals at the baseline each have a newly saved official original. Four JKMSCL records moved out of the current workload after their printed May and June submission dates were verified. The fourth JKMSCL package has an exact 5 June closing on the original. Its institutional listing gives a separate evaluation notice. The saved GeM PDF for `GEM/2026/B/8249367` establishes Jammu and Kashmir delivery, with qualifying equipment still unconfirmed. Three newly discovered cases and the reopened Rishikesh review entered the current backlog. The single remaining case without an original is the new Chamba C-arm candidate. [Per-record evidence follow-up](phase6-evidence-follow-up.md) · [JKMSCL official listing](https://www.jkmsclbusiness.com/tender.php) · [GeM original](https://bidplus.gem.gov.in/showbidDocument/10137208)

The worker retained 317 distinct originals associated with tenders. Another 22 originals remain in protected storage for extraction review. All 339 protected files passed size and SHA-256 checks, including every one of the 226 baseline hashes. All 88 institutional AIIMS Jammu observations matched the pre-migration backup, with zero automated pages for that source. The backup decoded successfully before schema migration. The browser suite skipped one opt-in broad Deep Scan because the targeted 12-page live run exercised the new connectors. The production build and TypeScript checks passed.

## Phase 5 priority-region coverage and evidence

Phase 5 ran targeted Comprehensive discovery for Himachal Pradesh, Haryana and Uttarakhand. The durable run finished **102 of 102 checkpoints** across 11 relevant sources at 19:26 IST on 27 November 2026. It committed 1,546 listing observations and encountered 14 distinct candidate IDs. GeM completed 70 pages from six regional searches across 18 date windows. Each state portal completed five public seven-day listing pages. Those 150 seven-day rows had zero direct or generic target-equipment title matches. SHKM and GMC Chamba completed their first-party listings and added 50 observations. [Source scope and access evidence](source-verification.md)

The first pass saved 82 checkpoints and stopped with seven unfinished. The three official empty evening responses needed parser support, three independent weekly pages had been deferred behind those responses, and one GeM page timed out. Recovery preserved the 82 committed pages and queued those seven checkpoints through source resume. The worker added only subsequent official pagination, then completed the remaining Himachal page after its cooldown.

### Recovered tenders and legal evidence

- The evidence audit reviewed the 105 unknown-geography and 60 outstanding evidence records. It identified 36 tender-level replays with meaningful evidence improvements. The jobs settled without a new download for the replay itself. One job completed and 35 remained partial after recording usable evidence. The reinspection verified a complete C-arm and its PGIMER Chandigarh delivery. The linked BOQ separately confirms one unit and a 90-day delivery period. [Evidence audit](phase5-evidence-audit.md) · [Official C-arm tender](https://bidplus.gem.gov.in/showbidDocument/10161292)
- The Bilaspur C11 cover and the separately retrieved three-page buyer attachment for `GEM/2026/B/7060078` now have matching tender identity, SHA-256 and page evidence. They record the accepted 20 mL to 30 mL technical change and preserve the legal review hold. The supported GeM auto-extension for `GEM/2026/B/8252481` records the 28 November 11:00 IST closing and the separate 29 November 11:00 IST opening. [GeM public bids](https://bidplus.gem.gov.in/all-bids)
- A matching imported amendment now holds the tender for explicit review of its saved document. Mixed official notices with changes beyond the supported deadline format retain their evidence and stay under legal review. Tender-level manual delivery evidence cannot override a documented schedule for another purchased item.

### Measured outcome after restart

The live database reached revision `0023_manual_amendment_review`. The 27 November 19:30 IST checks preserved all 224 baseline document hashes and verified all 226 current originals by SHA-256 and size. All 88 AIIMS Jammu institutional observations matched the backup, with zero automated pages for that institution.

| Measure | Phase 4 | Phase 5 |
| --- | ---: | ---: |
| Discovered tenders | 231 | 232 |
| Confirmed equipment | 170 | 175 |
| Verified target delivery | 34 | 35 |
| Confirmed outside target | 92 | 124 |
| Unknown delivery geography | 105 | 73 |
| Official open-status evidence | 137 | 139 |
| Exact future deadline | 125 | 123 |
| Verified Active | 10 | 12 |
| Current evidence backlog | 60 | 28 |
| Automated listing sources | 16 | 18 |
| Manual-only registered sources | 12 | 19 |
| Protected originals | 224 | 226 |
| Protected original bytes | 36,561,428 | 38,108,955 |
| PostgreSQL bytes | 29,365,951 | 31,293,967 |
| Passing backend tests | 273 | 329 |
| Passing routine Playwright tests | 11 | 11 |

The new Haryana opportunity is **10 infusion pumps for PGIMS Rohtak**, `GEM/2026/B/8319460`, due 26 December at 16:00 IST. The other addition is the **PGIMER Chandigarh C-arm**, `GEM/2026/B/8270154`, due 9 December at 16:00 IST. Active cases by equipment are three ventilators, two defibrillators, four monitors, two C-arm systems and two pump tenders. By delivery region they are one in Punjab, six in Chandigarh, five in Jammu and Kashmir and one in Haryana. Membership counts overlap. [Official Haryana bid](https://bidplus.gem.gov.in/showbidDocument/10218549) · [Official Chandigarh bid](https://bidplus.gem.gov.in/showbidDocument/10161292)

The master matrix distinguishes 18 automated connectors, 19 manual-only registrations, 43 unimplemented entries, one shared publication and the excluded AIIMS Jammu route. Twenty-eight records still need current evidence, including 22 with saved originals, five needing originals and one requiring review. There were zero queued or running verification jobs and zero eligible unfinished-stage retries at the snapshot. Historical attempts are recorded separately.

### Remaining coverage and validation limits

Himachal Pradesh and Uttarakhand had no Verified Active opportunity in the checked scope. Their 20 and 61 scoped checkpoints respectively include portal and institutional listings plus regional GeM queries. Broader institution-specific coverage, 73 unresolved delivery records, 154 distinct linked files identified by the evidence audit, and the Rishikesh deadline conflict still need work. The three priority NIC cancellation and retender searches require CAPTCHA. Authorized same-session continuation, automatic retender relationships, reverse-auction eligibility, and independent legal verification for GTE-only bids remain unfinished. Storage has two days of measurements. End-to-end per-stage timing and long-term trends remain open. The production build and TypeScript passed. The separate opt-in browser live scan was skipped because the controlled 102-checkpoint run directly exercised live retrieval.

## Phase 4 procurement coverage and evidence

The existing Mac-local application now supports all 30 combinations of the six delivery regions and five target equipment families. The matrix reports portal access, distinct checked queries, checkpoint progress, discovered candidates, confirmed equipment, verified delivery for that equipment, and Verified Active. The active register, category totals, region totals and combined filters use the same equipment-to-destination match. For mixed purchases, a target destination for an unrelated item does not verify another item.

The protected-original replay found purchased defibrillators and patient monitors in previously saved GeM documents. The new form searches include reviewed product variants and three exact BOQ titles. The app retains generic medical equipment notices for document review without awarding an equipment category based on the package title. New reviewed sources include GeM Global Tender Enquiry, UHSR Rohtak and IGMC Shimla. The expanded public NIC path covers CPPP, ePublishing and the six state portals' observed Closing Today pages. [Source evidence and access boundaries](source-verification.md)

Recorded listing changes and named amendment holds have source and timestamp evidence. A prior review only clears material evidence addressed by a qualifying later check. A dated, identity-matched official notice can establish a cancellation or withdrawal. The verification work summary counts distinct records and identifies saved originals, missing evidence, eligible retries, and records that no longer need active verification. Historical attempts remain available in the monitor.

### Measured outcome

PostgreSQL and the live API were checked on 27 November 2026 at 11:42 IST. Evidence counts overlap. In particular, recorded open-status evidence may outlast a tender's verified closing time.

| Metric | 25 November baseline | 27 November snapshot |
| --- | ---: | ---: |
| Discovered tender records | 213 | 231 |
| Confirmed target equipment | 99 | 170 |
| Verified target delivery | 29 | 34 |
| Confirmed outside target | 57 | 92 |
| Unknown delivery geography | 127 | 105 |
| Official open-status evidence | 124 | 137 |
| Exact future deadline | 129 | 125 |
| Open-status evidence and verified target delivery | 15 | 18 |
| Verified Active | 6 | 10 |
| Distinct tenders with a latest partial, failed or blocked attempt | 195 | 208 |
| Protected official originals | 205 | 224 |
| Original volume | 32,605,960 B | 36,561,428 B |
| Automated sources in the Comprehensive plan | 13 | 16 |
| Passing backend tests | 179 | 273 |
| Passing routine browser tests | 11 | 11 |

The 26 November live scan completed **179 of 179 checkpoints**, including 144 GeM Advanced Search pages and two GeM Global Tender Enquiry pages. The 67 starting checkpoints grew by 112 from official pagination. It ran 33 distinct GeM searches across 40 date windows. It processed 2,536 listing observations and 4,978,730 listing bytes, with 129 unique candidate IDs encountered. All 16 scheduled source adapters finished their scoped checks. Twelve registered sources remain manual-only and the separate AIIMS Jammu institutional source remains excluded. The database retained all 88 institutional observations and has zero scan pages for that source. Of the three GTE candidates in the live run, two had a matching ordinary GeM canonical tender. [Official source evidence](source-verification.md)

Thirty of the original 127 unknown-delivery records now have documented outside-region delivery. Ninety-seven in that original cohort still lack enough evidence. Of those, 84 have an official original and 79 have a parsed consignee. The current snapshot has 60 records with unresolved work within the current review scope, including 54 with a saved original, five needing an original and one needing review. No verification jobs were in progress or eligible for an automatic unfinished-stage retry at the snapshot. The older partial and blocked job totals remain in the history.

### Verified active equipment by delivery region

| Region | Ventilators | Defibrillators | Patient monitors | C-arm | Syringe and infusion pumps |
| --- | ---: | ---: | ---: | ---: | ---: |
| Punjab | 1 | 0 | 0 | 0 | 0 |
| Chandigarh | 1 | 1 | 2 | 1 | 0 |
| Himachal Pradesh | 0 | 0 | 0 | 0 | 0 |
| Jammu and Kashmir | 2 | 1 | 2 | 0 | 1 |
| Haryana | 0 | 0 | 0 | 0 | 0 |
| Uttarakhand | 0 | 0 | 0 | 0 | 0 |

One tender appears in two regions and one contains two qualifying equipment families. The five tenders newly meeting the active gate are below. The Chandigarh syringe-pump bid from the baseline, `GEM/2026/B/8245828`, passed its verified deadline and remains in the historical register.

| Bid | Documented regional purchase | Effective closing (IST) |
| --- | --- | --- |
| [`GEM/2026/B/8258438`](https://bidplus.gem.gov.in/showbidDocument/10147955) | 20 high-end monitors for Chandigarh | 1 December at 12:00 |
| [`GEM/2026/B/8304644`](https://bidplus.gem.gov.in/showbidDocument/10201297) | One monitor and one automated defibrillator for Rajauri, Jammu and Kashmir | 1 December at 21:00 |
| [`GEM/2026/B/8285478`](https://bidplus.gem.gov.in/showbidDocument/10179150) | 20 low-end monitors for Chandigarh | 8 December at 17:00 |
| [`GEM/2026/B/8267858`](https://bidplus.gem.gov.in/showbidDocument/10158674) | One defibrillator with pacing for PGIMER, Chandigarh | 11 December at 11:00 |
| [`GEM/2026/B/8303377`](https://bidplus.gem.gov.in/showbidDocument/10199818) | One patient monitor for Bantalab, Jammu and Kashmir | 12 December at 15:00 |

### Evidence and local storage

- The transport ventilator original lists 46 units. Page 7 names 11 for Punjab, including three for Sangrur, and four for Jammu and Kashmir. The 18 consignee rows account for 31 units outside the target regions and 15 inside them. Earlier processing counted eight Punjab units before recognizing the masked Sangrur row. [Official original](https://bidplus.gem.gov.in/showbidDocument/9998873) · [Sangrur district](https://sangrur.nic.in/about-district/)
- The regional quantity view retains the original document hash, exact purchase label, consignee, document location and applicable units. Unknown total quantities remain unknown when the document only proves a regional allocation.
- Default budgets are 2 GiB for temporary downloads, 5 GiB for original-document storage, and 1 GiB for logs and other caches. Cleanup only evicts recognized disposable copies and verifies an intact canonical copy first. Pinned originals and active files remain protected. On 26 November the live cleanup compressed two closed logs, reclaimed 17,123 bytes, and preserved all 205 original SHA-256 hashes verified before the run.
- Settings now shows storage budgets and pinning, retention, cleanup results, PostgreSQL tables and indexes, and daily observations. Insights can show up to 365 days of saved weekly activity. Measurements begin when the application records them.

The checked PostgreSQL database grew from 24,614,591 bytes on 26 November to 29,365,951 bytes on 27 November. A read-only `EXPLAIN ANALYZE` measured the ordered Verified Active query at 6.6 ms at the observed workload. The app recorded current table and index sizes, WAL and its statistics start date. Two days of storage observations are available. These measurements describe the local workload that ran.

### Checks and remaining coverage

The final deployment reached Alembic revision `0020_gem_legal_routes`. The production build and TypeScript checks passed. The optional browser test that launches another live scan was skipped because the controlled official scan already exercised that path. The independent Astra audit matched all 30 matrix cells to PostgreSQL, compared all 88 institutional observations with the backup, and checked preservation of earlier checkpoints and evidence. The final integrity pass matched all 224 original lengths and SHA-256 hashes. The saved schedule remained disabled.

Himachal Pradesh, Haryana and Uttarakhand have no verified active result in the observed coverage. The regional plan now covers 30 days for six selected consignee searches. A separate GeM probe checked 29 responses and 242 rows for Bilaspur, Jhajjar and Dehradun in later windows through 26 December, with zero explicit equipment-title matches. That probe is separate from the 179 committed scan checkpoints. Remaining gaps include wider institutional coverage, NIC pages beyond the verified public scope, and assisted session continuation where the portal authorizes it. Unknown or conflicting delivery addresses remain in review. Complex attachment-bearing changes, technical or quantity revisions, retenders, reverse auctions and GTE-only legal status still require investigation or manual official evidence.

## Phase 3 regional discovery and evidence recovery

The 25 November starting audit checked every canonical record. Five tenders had verified target-region delivery. All five recorded original submission deadlines had passed and their current legal status was unverified. The 102 records with saved official open-status evidence shared zero records with the five regional deliveries. The audit found 184 distinct unresolved tenders and 18 with eligible unfinished retry stages. The historical 245 partial or blocked attempts counted job attempts across multiple checks.

| Overlapping tender evidence | Starting audit | After local replay | After live discovery and official checks |
| --- | ---: | ---: | ---: |
| Discovered records | 192 | 194 | 213 |
| Confirmed equipment | 76 | 80 | 99 |
| Verified target delivery | 5 | 24 | 29 |
| Confirmed outside target | 0 | 47 | 57 |
| Delivery region unknown | 187 | 123 | 127 |
| Saved official open status | 102 | 102 | 124 |
| Open status and verified target delivery | 0 | 8 | 15 |
| Exact future deadline | 108 | 114 | 129 |
| Verified active | 0 | 0 | 6 |
| Unresolved tenders with a recorded attempt | 184 | 183 | 195 |

All 179 originals were reprocessed locally in 174 tender-level jobs. The new parser recovered delivery schedules from 170 PDFs, up from 123. It recovered 526 delivery rows with page evidence, including 88 target-region rows, 77 outside rows, and 361 unresolved rows. Document and delivery-row counts describe different units from the tender counts above. Authoritative district, state, campus, and selected published PIN evidence is used for delivery. Buyer office addresses do not determine the destination. The two additional discovered records had previously been held under the AIIMS Jammu name filter. The separate institutional feed remains excluded.

The normal Comprehensive Deep plan offers 24 scoped public GeM searches across 31 closing-date windows. It persists each next result page that GeM exposes for the window. The existing Standard Deep cap remains configurable. The live run started with 47 checkpoints and completed 157 across 13 sources, including 141 GeM pages. The 28 November–1 December Chandigarh consignee window reached page 24. The saved run recovered after the local app stopped and was restarted. The normal ICU Ventilators (V2) search found `GEM/2026/B/8275287` at result 19 of 21 and committed it in the second-page checkpoint. The independent document and official status checks subsequently verified the bid. [GeM Advanced Search](https://bidplus.gem.gov.in/advance-search)

The new JKMSCL adapter completed its live listing checkpoint. CPPP Comprehensive now includes a separately validated two-page Closing Today route. The anonymous public session returned ten rows on each page, with five overlapping official IDs and zero target-equipment titles in the tested sample. Quick retains its rolling CPPP coverage. PGIMER and HPMSCL organisation forms remain manual while their challenge requires an operator. [Official JKMSCL tenders](https://www.jkmsclbusiness.com/tender.php) · [Official CPPP closing-date listing](https://eprocure.gov.in/eprocure/app?page=FrontEndListTendersbyDate&service=page)

The live verification gap report exposes equipment, buyer, consignee, geographic class, deadline precision, pending evidence, conflicts, and job recovery information per tender. Retry actions distinguish failed or unreached stages from historical attempts. Local replay can use a corrected protected original without requiring another download. [Live verification gap report](http://127.0.0.1:3000/backend/verification/gaps)

### Regional tenders verified active on 25 November 2026

Reviewed originals supplied the purchased item, delivery schedule, and original closing time. Fresh exact GeM ongoing-bid lookup corroborated each effective closing time. The public corrigendum check reported no corrigendum for these bids.

| Official bid | Equipment | Buyer and verified delivery | Effective closing (IST) | Evidence |
| --- | --- | --- | --- | --- |
| `GEM/2026/B/8245828` | 100 syringe infusion pumps | Government Medical College and Hospital, Sector 32, Chandigarh | 26 November 2026 at 16:00 | Purchased item on page 1, delivery schedule on page 6. [Official original](https://bidplus.gem.gov.in/showbidDocument/10133208) |
| `GEM/2026/B/8280209` | 8 neonatal ventilators | Government Medical College and Hospital, Sector 32, Chandigarh | 7 December 2026 at 17:00 | Purchased item on page 1, delivery schedule continuing onto page 12. [Official original](https://bidplus.gem.gov.in/showbidDocument/10173106) |
| `GEM/2026/B/8287946` | 1 C-arm fluoroscope X-ray machine | Government Medical College and Hospital, Sector 32, Chandigarh | 9 December 2026 at 15:00 | Purchased item on page 1, delivery on page 6. [Official original](https://bidplus.gem.gov.in/showbidDocument/10182002) |
| `GEM/2026/B/8289539` | 35 volumetric infusion pumps | AIIMS, Vijaypur, Jammu and Kashmir | 14 December 2026 at 18:00 | Purchased item on page 1, named delivery address on page 6. Discovered and verified through GeM. [Official original](https://bidplus.gem.gov.in/showbidDocument/10183834) |
| `GEM/2026/B/8129042` | 46 transport ventilators across all destinations | DG Armed Forces Medical Service. Official rows account for 8 units in Punjab and 4 in Jammu and Kashmir. | 16 December 2026 at 15:00 | Purchased item on page 1, delivery rows on page 7. [Official original](https://bidplus.gem.gov.in/showbidDocument/9998873) |
| `GEM/2026/B/8275287` | 10 ICU ventilators | AIIMS, Vijaypur, Jammu and Kashmir | 17 December 2026 at 18:00 | Purchased item on page 1, named delivery schedule on page 9. Found on normal category page two. [Official original](https://bidplus.gem.gov.in/showbidDocument/10167158) |

At this snapshot the official archive held 205 distinct originals, up from 179 before the phase. The app resumed the unfinished stages for 15 eligible tenders. Those jobs settled as partial after recording additional evidence where it was available. Zero jobs were queued or running at the snapshot. The backend suite passed 179 tests, the browser suite passed 11 with its opt-in duplicate live launch skipped, and the Next.js production build and TypeScript check passed. The live browser Verified Active view matched the six records in the API. All 88 saved institutional AIIMS Jammu observation hashes matched the original saved capture. Compiling the optional importer and parsing that capture in read-only mode reproduced 88 notices and eight candidate links. Python's `__pycache__` is generated and ignored by Git.

The Phase 4 update above records subsequent improvements and the current scope.

## Phase 2 verification snapshot

Measured on 24–25 November 2026 (IST) in the existing Mac-local app. Volume and queue totals change while verification runs.

## Before and after

| Metric | Before | After |
| --- | ---: | ---: |
| Unique discovered candidates visible across the register | 34 saved | 192 visible |
| Records with confirmed qualifying purchased equipment | 0 | 76 |
| Verified active tenders | 0 | 0 |
| Candidates awaiting verification | 34 | 192 |
| Automated listing sources | 10 | 12 |
| Manual-only official sources | 1 | 1 |
| AIIMS Jammu institutional source excluded from automation | 1 | 1 |
| GeM search queries per Deep Scan | 5 | 13 |
| Listing pages planned for Deep Scan | 18 | 97 |
| Listing pages committed in that run | 17 | 97 |
| Unique listing candidate IDs found in that run | 26 | 183 |
| Listing observations processed in that run | 505 | 1,447 |
| Distinct official originals retrieved and processed automatically | 0 | 179 |
| PostgreSQL observation snapshots retained across runs | 682 | 2,008 |
| Backend tests passed | 85 | 142 |
| Routine Playwright tests passed | 4 | 11 |

The register includes historical candidates and exposes separate views for likely active, verified active, awaiting verification, deadline unknown, expired, cancelled or withdrawn, and excluded. The 76 equipment confirmations overlap with the awaiting-verification count. Verified Active also requires an eligible delivery destination, a future exact deadline, and fresh official open status without unresolved conflicts. At the snapshot, 123 candidates were likely active and 22 had an unknown official deadline. GeM corroborated open status on 102 records. No record met the complete active criteria. Job counts describe attempts and candidate counts describe distinct records.

## Live discovery and verification

- Deep Scan began with 27 listing checkpoints across 11 automated sources. Official GeM result counts added 70 checkpoints, and all 97 committed. GeM accounted for 83 completed pages across 13 bounded searches. A later Quick Scan completed 18 of 18 checkpoints across 12 sources after adding KCGMC Karnal. That listing contributed 192 notices and zero explicit title matches for the five target equipment families. [Source routes and coverage](source-verification.md)
- The new verification worker retrieves eligible first-party GeM, Bilaspur and Rishikesh originals, checks exact references and applicable amendments, and records source, location, extracted value, and hash. The snapshot included 179 distinct official files associated with 174 records. The official Bilaspur bid `GEM/2026/B/8049724` confirmed 43 syringe infusion pumps and an original closing time of 24 October 2026 at 17:00 IST. Its present legal status remains unverified. [Bilaspur original](https://aiimsbilaspur.edu.in/sites/default/files/2026-10/published%20bid%20for%20syringe%20infusion%20pump.pdf)
- The Quick Scan automatically queued the saved Rishikesh notice `GEM/2026/B/7461682`. The worker recorded its original C-arm purchase evidence from the institution's PDF. The printed closing time was 26 June 2026 at 15:00 IST. Current legal status still needs confirmation. [Rishikesh original](https://aiimsrishikesh.edu.in/images/upload_documents/GEM2026B7461682.pdf)
- GeM's public page directly renders the date and clock digits from its sort field. The worker checks the rendering rule and retains both the raw sort value and the displayed deadline. The exact standard-bid amendment check was verified on a positive and a negative live example. The positive case, `GEM/2026/B/8272871`, confirmed a revised close on 27 November at 17:00 IST and an opening on 28 November at 17:00 IST. A dated amendment invalidates the prior automatic open check when the deadline changes. A legal change remains queued for rechecking when it arrives during another job. [GeM All Bids](https://bidplus.gem.gov.in/all-bids)
- For the saved bid `GEM/2026/B/8252481`, the worker recorded that GeM reports a corrigendum requiring review. The status remained unverified. Attempts triggered by the Quick Scan and the targeted rechecks had settled before the final restart.
- Local Analytics uses saved source yield, buyer attribution, and verification backlog. The monitor displays saved listing checkpoints and individual verification stages. Storage reports PostgreSQL table and index sizes, cluster WAL, autovacuum statistics, and repeated payload counts from a bounded sample. Classic backup and cleanup controls remain available. Automatic document downloads and nonessential OCR observe the local disk-space threshold.
- The app was restarted with the data preserved after a checked database backup. The 97-page Deep Scan was still available. All 88 AIIMS Jammu observations matched the pre-upgrade archive byte for byte across the original columns, and the institution had no checkpoints in the new plan. The Jammu and Kashmir public state portal completed its separate listing checkpoint.

## Tested paths

The 142 backend tests cover PostgreSQL migrations, automatic document and amendment processing, exact-status rules, changed and reappearing source data, recovery from interrupted or failed leases, CAPTCHA isolation, document hash integrity, imports, exports, storage diagnostics, and backup and restore. Backup restoration, reset recovery, and the effects of cleanup were verified against disposable data.

The production Next.js build and TypeScript check passed. Eleven routine Playwright tests passed against the running web app, including register/API agreement, verification actions, standalone imports, Insights and Storage. The opt-in Playwright case that starts a second live scan was skipped. Actual official retrieval was measured in the separate 97-page live run above. Independent Astra review found deadline-ordering, attachment identity, retry integrity, and queue-change defects. The changed code has PostgreSQL regression coverage for those cases.

## Phase 2 coverage and acceptance gaps

| Area | Current limitation | Available workflow and evidence needed |
| --- | --- | --- |
| GeM | Nationwide and capped public keyword results can miss target destinations or tenders after the cap. Attachment-bearing or unfamiliar amendments, reverse auctions, comprehensive cancellation and retender coverage, and Global Tender Enquiry remain outside the verified automatic scope. | Review the official bid and attachments manually. Expand only from a reviewed route with matching issuer IDs and measured access, pagination and rate limits. |
| Official sources | The central and six state portals cover their public rolling notices. Broader advanced searches, institutional archives and additional buyers have mixed or unverified access. | Work from each official portal and import downloaded documents. Automated inclusion requires a verified stable route, observed access rules and dated live results. |
| Legal status and geography | Current status, amendments, exact times or destinations still require review where evidence is missing. The snapshot contained verified delivery evidence for three Himachal Pradesh records and two Uttarakhand records. | Review the exact official notice and delivery schedule. Additional delivery regions require consignee evidence tied to the same tender. |
| CAPTCHA | The assistance queue opens official portals and preserves page checkpoints. Same-browser session continuation through a consenting portal was not established. | Solve the challenge manually in the official portal and import the downloaded original or record the verification. Continuation requires explicit portal permission and a tested handoff. |
| Monitoring and analytics | Listing and official verification stages are shown. Regional stage-level totals, sustained processing throughput, validated retender relationships, and historical trend coverage are incomplete. | Inspect the saved stage history and downloads. Complete trend reporting requires a longer observed history and verified event links. |
| Storage | Protected originals, storage metrics, temporary-file cleanup and backup retention are in use. Configurable cache budgets, pinning, automatic evidence-safe LRU eviction, full service log rotation and stored WAL trends remain open. | Use the reported storage and existing safe cleanup controls. Eviction requires protected-document classification and interrupted-cleanup tests before use. |

[Mac launch and recovery guide](../README.md)

## Phase 7 measured results

Local snapshot taken 30 Nov 2026, 09:37 IST. Counts reflect effective deadlines and explicit official evidence as of that time.

| Measure | 28 Nov 16:02 baseline | Current |
| --- | --- | --- |
| Discovered tenders | 236 | 237 |
| Confirmed equipment | 180 | 187 |
| Verified target delivery | 36 | 39 |
| Unknown delivery geography | 76 | 32 |
| Verified Active | 12 | 13 |
| Published Upcoming | 0 | 1 |
| Verified Upcoming | 0 | 0 |
| Outstanding evidence work | 25 | 13 |
| Registered sources | 39 | 43 |
| Automated connectors | 19 | 23 |
| Unimplemented source entries | 7 | 0 |
| Historical attachment manual review | 148 | 145 |
| Historical audited attachments still unread | 22 | 1 |
| Protected original files | 339 | 512 |
| Protected original bytes | 171901774 | 395309313 |
| Preserved AIIMS Jammu observations | 88 | 88 |

All 339 prior protected originals remain present with the same byte length and SHA-256. All 512 currently registered protected originals were independently read and rehashed. All 88 disabled AIIMS Jammu observation IDs and hashes match the baseline. The independent audit also compared all ten columns of those observations byte-for-byte against the pre-Phase 7 backup. The source has zero scan checkpoints. The pre-Phase 7 backup was decoded successfully with PostgreSQL’s restore tool.

| Upcoming tender | Submission opens IST | Closes IST | Verified equipment and delivery |
| --- | --- | --- | --- |
| [2026_GMCC_148679_1](<https://hptenders.gov.in/nicgep/app?page=FrontEndTendersByOrganisation&service=page>) | 2026-12-04 17:30:00+05:30 | 2026-12-17 12:00:00+05:30 | Pending |

| Source | Outcome | Pages | Observations | Candidate registrations |
| --- | --- | --- | --- | --- |
| gmc-patiala | completed | 1 | 94 | 0 |
| icmr | completed | 4 | 200 | 1 |
| nhm-punjab | completed | 1 | 24 | 0 |
| skims | completed | 6 | 120 | 0 |

| Worker | Measured stage | Calls | First measurement IST | Last measurement IST |
| --- | --- | --- | --- | --- |
| attachment | consignee_extraction | 266 | 2026-11-29 10:53:41.738458+05:30 | 2026-11-30 09:35:46.287713+05:30 |
| attachment | item_classification | 2 | 2026-11-30 09:33:50.896913+05:30 | 2026-11-30 09:33:58.268102+05:30 |
| attachment | ocr | 158 | 2026-11-29 10:53:41.737690+05:30 | 2026-11-30 09:35:46.287438+05:30 |
| attachment | pdf_layout_and_consignee_extraction | 41 | 2026-11-29 10:53:44.524251+05:30 | 2026-11-30 09:35:46.287187+05:30 |
| scan_page | database_persistence | 12 | 2026-11-29 11:16:32.408334+05:30 | 2026-11-29 11:16:57.199935+05:30 |
| scan_page | item_classification | 330 | 2026-11-29 11:16:32.407846+05:30 | 2026-11-29 11:16:57.199829+05:30 |
| scan_page | listing_fetch_and_parse | 12 | 2026-11-29 11:16:32.408117+05:30 | 2026-11-29 11:16:57.199894+05:30 |
| scan_page | listing_parsing | 12 | 2026-11-29 11:16:32.408046+05:30 | 2026-11-29 11:16:57.199863+05:30 |
| scan_page | pagination | 12 | 2026-11-29 11:16:32.408205+05:30 | 2026-11-29 11:16:57.199915+05:30 |
| scan_page | robots_request | 13 | 2026-11-29 11:16:32.407147+05:30 | 2026-11-29 11:16:57.199726+05:30 |
| scan_page | source_request | 13 | 2026-11-29 11:16:32.407695+05:30 | 2026-11-29 11:16:57.199801+05:30 |
| verification_step | consignee_extraction | 631 | 2026-11-28 16:12:29.753519+05:30 | 2026-11-30 09:36:05.540447+05:30 |
| verification_step | corrigendum_verification | 15 | 2026-11-28 16:04:02.692749+05:30 | 2026-11-30 09:33:53.909470+05:30 |
| verification_step | database_persistence | 88 | 2026-11-28 16:04:02.693099+05:30 | 2026-11-30 09:36:10.109756+05:30 |
| verification_step | deadline_verification | 58 | 2026-11-28 16:12:30.841456+05:30 | 2026-11-30 09:36:05.540512+05:30 |
| verification_step | document_retrieval | 1 | 2026-11-29 11:23:37.222260+05:30 | 2026-11-29 11:23:37.222260+05:30 |
| verification_step | geographic_verification | 427 | 2026-11-28 16:12:30.841289+05:30 | 2026-11-30 09:36:05.540398+05:30 |
| verification_step | item_classification | 354 | 2026-11-28 16:04:02.692681+05:30 | 2026-11-30 09:36:05.540423+05:30 |
| verification_step | legal_verification | 3 | 2026-11-29 21:10:48.166848+05:30 | 2026-11-29 21:10:59.394627+05:30 |
| verification_step | listing_parsing | 15 | 2026-11-28 16:04:02.692718+05:30 | 2026-11-30 09:33:53.909446+05:30 |
| verification_step | pdf_extraction | 63 | 2026-11-28 16:12:29.328132+05:30 | 2026-11-30 09:36:05.540487+05:30 |
| verification_step | pdf_layout_and_consignee_extraction | 586 | 2026-11-28 16:12:29.327580+05:30 | 2026-11-30 09:36:05.540335+05:30 |
| verification_step | robots_request | 58 | 2026-11-28 16:04:02.691926+05:30 | 2026-11-30 09:36:10.109644+05:30 |
| verification_step | source_request | 58 | 2026-11-28 16:04:02.692603+05:30 | 2026-11-30 09:36:10.109705+05:30 |

### Validation results

The isolated PostgreSQL suite passed 455 backend tests. Chromium passed 12 browser tests. The opt-in broad live-scan browser test was skipped. The controlled live worker run exercised 12 official source checkpoints instead. Production build and TypeScript checks both passed. The restarted dashboard used the current migration and the worker processed the saved replays and exact status checks.

Full historical dispositions are in [attachment recovery](phase7-attachment-recovery.md), [source completion](phase7-source-completion.md), and [evidence resolution](phase7-evidence-resolution.md).
