# CriticalCare Desktop additive source expansion

## Validation scope

The selected Desktop application is [CriticalCare](http://127.0.0.1:3001), backed by its private PostgreSQL database and worker in this checkout. The starting snapshot was taken 3 December 2026 at 20:13 IST. The first controlled live run on 4 December used the existing Comprehensive scan worker and 14 reviewed institutional sources. It started with 60 listing checkpoints. The sources published further listing, archive and exact document checkpoints as the scan advanced. The first pass settled at 15:22 IST with 240 of 255 checkpoints completed. Follow-up recovery runs and their limits are logged in [the progress record](additive-source-expansion-progress.md).

## Before and after the first controlled pass

| Desktop measure | Starting snapshot | 4 Dec 15:25 IST |
|---|---:|---:|
| Discovered candidates | 293 | 365 |
| Confirmed equipment | 228 | 230 |
| Equipment linked to verified target delivery | 38 | 38 |
| Verified Active | 16 | 14 |
| Verified Upcoming | 0 | 0 |
| Published Upcoming | 1 | 1 |
| Awaiting Verification | 3 | 31 |
| Bulk reconciliation eligible / queued / running | 0 / 0 / 0 | 0 / 0 / 0 |
| Tenders with a retryable stage eligible under the retry rules | 0 | 2 |
| Deadline unknown | 20 | 85 |
| Delivery geography unknown | 57 | 123 |
| Validated automated scopes | 9 | 7 |
| Partial automated scopes | 14 | 25 |
| Manual-only requirements | 32 | 27 |
| Permission-required requirements | 9 | 9 |
| AIIMS Jammu observations | 88 | 445 |
| Protected originals | 571 | 625 |

The register gained 72 candidates during the first measured pass. Four came from earlier HITES HTML-only publication rows later selected for document recovery. For the remaining candidates, the verified status and geography columns govern whether a record can be treated as an opportunity. The pass linked 55 distinct official document hashes to 50 tenders. Six of those tenders were already in the starting register. The protected file store grew by 54 distinct hashes. The lower validated-scope count reflects the stronger evidence requirement on the expanded direct routes and the observed outcomes of the latest scope. An unrelated library, concession or consumable listing can verify listing access while the connector stays partial. The active count is a point-in-time count under the existing deadline and legal gates.

## Measured institutional outcomes

Counts in this table reflect the first controlled Desktop pass. Publication observations and candidate UUIDs measure different things. One canonical tender may be cited by several official publishers.

| Region | Institution or buyer | Previous coverage | New capability | Last verified first-pass result | New candidates | New official evidence | Remaining blocker |
|---|---|---|---|---|---:|---|---|
| Punjab | GMC Amritsar and Guru Nanak Dev Hospital | Manual-only register requirement | Direct official GMC notices | 2 procurement rows | 0 | Two NIQs, subject to official file-host access rules | Redirected document host denies the identified client |
| Punjab / Haryana / national | HITES | Manual institutional route with central PSU evidence | Current and scoped archive lists, reported paging and exact document service | 15 of 29 checkpoints completed | 4 provisional | First pass did not obtain a protected HITES original | Initial unsupported placeholders and deferred official pages selected for exact recovery |
| Punjab and other regions | HLL Lifecare | Current register and selected details | Official archive and independently checkpointed regional details | 74 checkpoints completed | 35 | First-party originals on 15 candidates overall, including existing records | Archived leads need legal and delivery evidence for each bid |
| Haryana | KCGMC Karnal | Current active register only | Archive, exact viewer-to-PDF resolution and generic equipment leads | 195 official rows | 4 | Official files on all four historical candidates | Current independent amendments and submission status vary by notice |
| Haryana | UHSR / PGIMS Rohtak | UHSR tender table | Separate public quotation pager | 16 completed checkpoints and 6 stored factual notices | 0 | Published quotation list observed | Clinical-equipment relevance and independent Haryana routes remain limited |
| Jammu and Kashmir | AIIMS Jammu / AIIMS Vijaypur | Manual historical capture | Tender and quotation registers, separate archives and labeled exact GeM references | 16 checkpoints, 413 listing rows | 23 | 29 candidates with source originals across new and existing tenders | Individual legal and attachment outcomes remain qualified |
| Jammu and Kashmir | GMC Kathua | Manual-only | Public tender table | 4 rows | 0 | First-party concession and other procurement links | No qualifying item in reviewed scope |
| Jammu and Kashmir | GMC Anantnag | Previously identified official alternatives | Public college tender register | 25 rows | 0 | Reviewed issuer document routes | No qualifying item in reviewed scope |
| Jammu and Kashmir | GMC Srinagar | Existing institutional and state evidence | Direct college tenders parser | Desktop HTTP 503 | 0 | Four dated rows captured in the earlier identified-client validation | Live Desktop endpoint temporarily unavailable in first pass |
| Jammu and Kashmir | GMC Baramulla | Manual website filter | Public tender JSON filter and official pagination | 18 checkpoints, 90 rows | 0 | Hash-verified official CT-film PDF in a separate exact check | No qualifying item in reviewed scope |
| Jammu and Kashmir | NHM Jammu and Kashmir | Named state issuer | Public direct register | 152 citations | 0 | Publisher links and titles with shared-file ambiguity recorded | Some distinct notices reuse the same document URL |
| Jammu and Kashmir | JKMSCL | Existing issuer adapter | Exact reference association of institutional amendments | 360 rows | 0 | Original and official cancellation verified for the historical case | Exact corresponding NIC identities require independent evidence |
| Jammu and Kashmir | SKIMS Soura | Three registers and first four Deep pages per register | Complete published listing pagination and individual HTML article checks beyond the first three | 93 listing checkpoints | 6 | Historical linked metadata | Sampled PDF route excluded by robots, legal and equipment evidence still required |
| Chandigarh UT | UT Health, GMSH Sector 16, GMCH Sector 32 and PGIMER procurement | State portal, selected GeM/CPPP publications and direct access limits | Exact named authority and supporting official evidence reviewed | See regional review | Unmeasured in this scoped institutional pass | Official authority associations and historical references | State maintenance and source-specific robot or permission restrictions |
| Himachal Pradesh | AIIMS Bilaspur | GeM, CPPP and NIQ tabs | Other notices, proprietary objections and official two-page archive | 942 archive rows and 37 objection rows checked independently | Unmeasured in this first Desktop pass | Historical PDFs confirm five ICU ventilators and seven defibrillators | Dated archive leads remain separate from verified opportunities |
| Uttarakhand | GMC Almora | Manual-only college register | First-party listing and direct PDF shape | 1 public library notice | 0 | Official listing and permitted attachment shape | No qualifying item in reviewed scope |
| Uttarakhand | AIIMS Rishikesh and AIIMS Kichha | Current tenders and exact GeM references | Public quotations, historical tenders and quotations, and proprietary notices | 2,058 historical tender rows, 43 old quotations and 52 proprietary rows checked independently | Unmeasured in this first Desktop pass | Official historical Kichha PDF confirms five defibrillators with regional delivery | Independent legal evidence for individual tenders is still required |

The institutional reports cover the remaining explicitly requested buyers, facilities, district scopes and each source’s access rules, including PHSC Medical Wing and ambulance procurement, Haryana Medical Services Corporation, Chandigarh UT versus New Chandigarh in Punjab, and the Himachal and Uttarakhand authorities. [Punjab and Haryana](additive-expansion-punjab-haryana.md) · [Jammu and Kashmir, Chandigarh, Himachal Pradesh and Uttarakhand](additive-expansion-jk-chd-hp-uk.md) · [National sources and the full manual-only and permission-required inventory](additive-expansion-manual-and-national.md)

## AIIMS Jammu

The existing source key is active in Quick, Standard Deep and Comprehensive Deep, and Verify Existing can revisit supported pages with known records. Quick checks current tenders and quotations. The Deep modes add the official tender and quotation archives. The publisher’s table pager operates over rows supplied in the HTML. A separate procurement path that returned placeholder download links was reviewed without treating those links as originals.

The first Desktop pass read 91 current tender rows, 23 current quotation rows, 216 archive tender rows and 83 archive quotation rows. It created 23 candidate UUIDs and linked seven previously seen candidate UUIDs from the app’s measured scan scope. Twelve GeM mirrors yielded reference evidence in the identity checkpoints. Exact GeM and CPPP/NIC references now share an existing UUID whichever reviewed publication arrives first. A newly attributable standalone legal notice places the same tender under a legal hold even when its original is subsequently found through GeM. Historical manual capture observations remain separately attributable. Fetch, identity, equipment, contractual delivery, exact submission window and applicable legal evidence are independently checked.

Standalone corrigenda and cancellation notices are linked by exact identity when the issuer states one. Unresolved dates, ambiguous relationships and unsupported attachments remain under review. An official register publication alone does not establish a current official opening. The historical capture remains accessible, and the schedule stayed off throughout the measured pass.

## Change preservation and regression checks

| Component | Necessary additive change | Compatibility and evidence |
|---|---|---|
| Source registry and institution coverage | Register reviewed direct publishers and distinguish listing, document and source-specific validations | Same source IDs for previously implemented connectors and unchanged public API structure. New zero-candidate listing routes remain partial pending qualifying evidence. |
| Source adapters | Add Jammu, HITES and northern direct routes. Extend reviewed Haryana, Punjab, Bilaspur, Rishikesh, HLL, ICMR, GeM, SKIMS and JKMSCL scopes | Existing checkpoints and access policies are retained. New dynamic work uses the existing page contract. |
| Shared identity and scan worker | Reciprocal exact-ID lookup, existing-worker followups, and binding of earlier official amendments to a later exact canonical | Unit, isolated PostgreSQL, and independent checks cover both publication orders, independent file timeouts, exact legal holds, and HITES document activation. |
| Verification and attachments | Recognize the new official document routes and Jammu legal listing stage. Apply checksum-matched HLL Bathinda supporting evidence to the exact original | Existing extraction, OCR, equipment, geography, document storage, and history paths are reused. HLL Bathinda’s three central-monitoring workstations remain under item-scope review. |
| Database migrations | Amend the existing view predicates for revalidated Jammu records and permit its listing stage | No tender, observation, document or checkpoint tables were replaced. Original legal, equipment, delivery and effective deadline requirements still apply. Independent PostgreSQL tests held a changed tender out of Verified Active through unchecked amendments. |
| Dashboard and operation checks | Report new source methods and their effects using the existing dashboard and Scan Monitor | No dashboard redesign. Browser checks cover persisted scan state, tender filters, saved views, official document launch, review, settings and storage. |

After the first run, all 294 original tender UUIDs and all 1,271 initially completed checkpoint rows were preserved. Every one of the 571 initial protected files matched its stored SHA-256 and size, covering 405,797,528 bytes. Each of the 88 historical Jammu observations retained its original row digest. The current schedule remained off. The Documents checkout and older GeM Tracker repositories were outside this work. [Pre-change PostgreSQL backup](/Users/harshkhurdi/Desktop/critical-app/.runtime/backups/pre-additive-source-expansion-20261203T144218Z.dump)

The independent Astra Max audit reproduced and verified corrections for exact identity, amendment ordering, labeled PDF references, HITES verification recovery, regional attribution, and the difference between a successful listing check and source readiness. The older 27 unfinished Comprehensive checkpoints remain processable only where their original official scopes become accessible. No partial or blocked source is counted as a completed result.

## Official historical regression evidence

| Case | Checked evidence | Verification boundary |
|---|---|---|
| HLL Bathinda `GEM/2025/B/6731967` | Official bid, BOQ, technical schedule and buyer terms. Section P of the official terms gives Advanced Cancer Institute, Bathinda, Punjab 151001. The Kerala address is HLL’s reporting address. Item 7 calls for three central monitoring systems. | The technical schedule establishes a central workstation that controls existing bedside monitors. It does not establish a purchased bedside-monitor quantity. |
| PHSC ICU ventilator `2026_DHFW_162060_1` | The official state record names PHSC Medical Wing, an ICU ventilator, published NIT, technical and BOQ controls, and an extension to 24 August 2026. | The reopened state route did not yield downloadable official original and BOQ bytes for this expired bid. The portal work location does not establish contractual facility-level delivery. |
| HITES NCI Jhajjar `2026_HITE_290734_4` | The official historical PSU eTender identifies the ICU ventilator, HITES purchaser, and NCI-AIIMS Jhajjar in Haryana. The amended submission clock was 26 November 2026 at 13:00 IST. | The shared HITES program number spans multiple lots. It is unsafe as a canonical link to a particular NIC amendment or BOQ. |
| JKMSCL `NIT/JKMSCL/2026/699` | The original and the separate scanned cancellation identify the same procurement. OCR recovered the signed cancellation and its chronology. | A corresponding NIC entry requires its own exact relationship. |
| AIIMS Jammu / Vijaypur | The official institutional tender and quotation archives were retrieved, and labeled GeM IDs were recovered from publisher originals. Isolated regressions confirm both CPPP/NIC and GeM cross-publication direction and legal holds from earlier same-reference notices. | Publication date and issuer aliases alone supply no purchased-item consignee or current legal status. |
| HLL Himachal `GEM/2026/B/8315522` | The earlier protected original, buyer terms and BOQ identify 164 devices across four facilities. Existing tests and the protected data check preserved this evidence. | The verified allocation remains specific to the original linked documents. |

The regional reports contain exact source URLs, capture details and unresolved steps. [Punjab and Haryana evidence](additive-expansion-punjab-haryana.md) · [Regional attachment and delivery evidence](additive-expansion-jk-chd-hp-uk.md)

## Settled Desktop measurements on 5 December

The exact continuation completed 272 of 273 checkpoints on the original scope. The one saved HITES Haryana parser failure remains in that report as historical evidence. A subsequent scoped run on the corrected adapter completed all 60 checkpoints at 15:34 IST on 4 December, including the exact Haryana query. GMC Srinagar recovered its four published rows. The live browser rendered the Jammu and HITES source evidence, the completed 60-checkpoint Scan Monitor, and all ten readiness checks without page errors.

| Desktop measure | 3 Dec 20:13 IST | 5 Dec 08:32 IST |
|---|---:|---:|
| Discovered candidates | 293 | 368 |
| Confirmed equipment | 228 | 231 |
| Equipment linked to verified target delivery | 38 | 38 |
| Tenders with verified target delivery | 47 | 51 |
| Verified Active | 16 | 13 |
| Verified Upcoming | 0 | 0 |
| Published Upcoming | 1 | 0 |
| Awaiting Verification | 3 | 37 |
| Bulk reconciliation eligible / queued / running | 0 / 0 / 0 | 0 / 0 / 0 |
| Tenders with a retryable stage | 0 | 0 |
| Deadline unknown | 20 | 88 |
| Delivery geography unknown | 57 | 125 |
| Validated automated scopes | 9 | 8 |
| Partial automated scopes | 14 | 24 |
| Manual-only requirements | 32 | 27 |
| Permission-required requirements | 9 | 9 |
| AIIMS Jammu observations | 88 | 449 |
| Protected originals | 571 | 630 |

The measured register gained 75 candidates, including historical and ambiguous equipment leads. No newly added candidate was Verified Active at this check. The closed verification queue and 37 Awaiting Verification records measure different things. The latter still need an official field, document, or legal disposition. The runs linked 61 distinct official document hashes to 56 tenders, including eight existing tenders. The protected store gained 59 distinct files. The same preservation checks retained all original rows, hashes, and completed checkpoints.

| Region | Follow-up route | Actual Desktop result |
|---|---|---|
| Jammu and Kashmir | AIIMS Jammu | All 18 checkpoints across both runs completed. The 31 scoped candidates comprise 23 new and eight existing UUIDs, and 30 have institution-hosted originals saved in this validation period. Thirteen observation snapshots record issuer IDs proved from the original. The new clinical monitor check proved that the previously saved capture UUID for the issuer file `GeM-Bidding-8975222-2.pdf` belongs to `GEM/2026/B/7229740`. |
| Jammu and Kashmir | GMC Srinagar | The earlier 503 recovered through the saved checkpoint. Four rows, zero scoped equipment candidates. |
| Punjab, Haryana and national | HITES | The follow-up completed 43 checkpoints and 225 observations across current, Bathinda, Haryana and Jhajjar scopes. Across both runs there were nine scoped candidates and two saved HITES originals. The document flow repaired one older HTML placeholder. Three older placeholders still needed exact publisher evidence at the measurement time. |
| Himachal Pradesh | AIIMS Bilaspur | Four additional checkpoints completed with 980 observations across the archive, other notices and objections. The historical archive observations stayed separate from newly qualified opportunities. |
| Uttarakhand | AIIMS Rishikesh | Five registers completed with 2,339 observations and six existing candidate links. The follow-up created zero new Rishikesh UUIDs. |
| National across the six regions | ICMR | Six official title searches completed with six rows, three new leads and official originals on each of the three. |

The 27 older Comprehensive checkpoints remain preserved under their original run ID. The 5 December identified-client checks observed maintenance redirects from CPPP, CPPP ePublishing, Chandigarh, Himachal Pradesh and Haryana, a redirect from Punjab’s reviewed route, a timeout from Jammu and Kashmir, and a 403 from Uttarakhand. The requirements inventory retains each restricted, manual, and partly automated source separately.

### Final exact HITES recovery

The 5 December exact follow-up completed both document checkpoints. HITES now recognizes the first-party Tender Enquiry Document label and the observed legacy PDF route. `GEM/2026/B/8299683` retained its canonical UUID and now has the publisher’s original, which identifies the exact GeM bid. `HITES/PCD/NCI-AIIMS/51/22-23` also retained its UUID. Its original and 12 related official files are saved. The latest verification remains partial because equipment and the relationship of some amendments to specific lots require review. Neither record became Verified Active.

One earlier HITES HTML-only record remains for archive group `1061`. The publisher provides a ZIP containing 16 separate GeM files. Three filenames name portable ventilation, high-frequency ventilation and defibrillation. The sampled members have four leading spaces before the PDF header. A local read of all three, including an OCR-enabled pass on copies, did not establish the bid number, exact submission deadline, purchased item or consignee through the existing extractor. The filename alone does not establish those fields. Automatic ingestion still needs per-lot evidence and archive-to-member provenance. The group remains under its original historical UUID. [Official archive bundle](https://api.hllhites.com/data/HITES/tenders/_36078429.zip)

At 08:40 IST, the settled Desktop totals remained **368 discovered**, **231 equipment-confirmed**, **38 with the confirmed item tied to target delivery**, and **13 Verified Active**. The verification queue and retryable-stage count were zero. The runs linked **74 distinct official document hashes across 58 tenders**, including **eight existing tenders**. The protected store held **643 files**. The historical 88 Jammu observations, 294 original tender UUIDs, 571 starting file hashes, and 1,271 baseline completed checkpoints all matched again. The saved schedule remained off.

### Final regression results

The completed suite passed **549 backend tests** in the dedicated PostgreSQL test database, **12 browser tests**, and the TypeScript check. The opt-in broad external browser scan stayed skipped. The direct browser check confirmed the live source registry methods, 60 completed checkpoints in the reviewed follow-up, and ten subsystem readiness checks without browser page errors. The independent review passed 71 targeted checks. The final exact HITES file formats were verified separately by the normal live worker and backend suite.
