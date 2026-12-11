# CriticalCare evidence-first continuation

## Selected Desktop instance and verified starting baseline

Measured 5 December 2026 at 09:42 IST before code changes. The selected checkout is `/Users/harshkhurdi/Desktop/critical-app` on the initial `main` branch. Its local web port is 3001, API port is 8766, and PostgreSQL database and role are both `criticalcare` on the checkout’s private Unix socket at port 55432. The database was at revision `0039_jammu_listing_recheck`. The web and verification worker were stopped at entry. Only the private PostgreSQL service was started for the baseline. The runtime, protected documents and backups are `.runtime`, `.runtime/documents`, and `.runtime/backups`. There were no active scans or verification jobs. Scheduled scanning was off with Quick and 09:00 IST retained as saved settings.

| Starting measure | Actual |
|---|---:|
| Verified Active | 13 |
| Verified Upcoming | 0 |
| Confirmed equipment | 231 |
| Verified target-region delivery | 51 |
| Confirmed equipment tied to verified regional delivery | 38 |
| Awaiting Verification | 37 |
| Unknown deadline | 88 |
| Unknown geography | 125 |
| Eligible, queued or running verification | 0 |
| Discovered | 368 |
| Canonical tender rows including the separately excluded row | 369 |
| Protected files | 643 |
| AIIMS Jammu observations | 449 |
| Completed scan checkpoints in the starting manifest | 1,606 |
| Official source observations in the starting manifest | 13,228 |

The historical 294-record preservation manifest includes one tender excluded from the earlier 293-record dashboard count. The exact 75 new candidate IDs were recovered by comparing current discovered records with that manifest. The current 37 Awaiting Verification records overlap the new cohort on 34 records. The dedicated read-only inspection recorded both sets, each official document, verification result and stage, source observations, evidence, schedule and baseline manifests in `.runtime/continuation-before.json`. The pre-change database backup was created and passed the archive listing check. [Desktop backup](/Users/harshkhurdi/Desktop/critical-app/.runtime/backups/pre-evidence-continuation-20261205T041154Z.dump)

## Initial verification findings

Of the 75, 37 were in Human Review, 34 were Awaiting Verification, three were outside the target regions, and one was Likely Active. Of the 37 Awaiting Verification, 30 had a saved original, six SKIMS records had never had a verification job, and one older HLL original had returned an HTTP error. The six SKIMS records are associated with archived notices and a previously observed PDF robots restriction. A source-specific check is needed before any retrieval is queued. The current queue’s retry and reconciliation rules both returned zero. This distinction explains the idle worker; the pending work is to determine which missing evidence the current extractor or source routing can legitimately recover.

The headline measures for this continuation are new Verified Active and Verified Upcoming, qualifying equipment evidence, confirmed contractual delivery linked to that equipment, verified source capabilities, and unexplained cases. Candidate counts remain a discovery measure.

## Desktop outcome on 6 December 2026 at 03:38 IST

| Measure | Starting | Latest |
| --- | ---: | ---: |
| Verified Active | 13 | 13 |
| Verified Upcoming | 0 | 0 |
| Confirmed equipment records | 231 | 234 |
| Verified target-region delivery records | 51 | 52 |
| Confirmed equipment tied to verified regional delivery | 38 | 39 |
| Awaiting Verification | 37 | 35 |
| Unknown deadline | 88 | 87 |
| Unknown geography | 125 | 122 |
| Eligible, queued or running verification | 0 | 0 |
| Validated automated scopes | 8 | 8 |
| Partial automated scopes | 24 | 25 |
| Manual-only requirements | 27 | 26 |
| Permission-required requirements | 9 | 9 |
| Requirements still classified as missing dedicated validated coverage | 9 | 9 |
| Unfinished older Comprehensive checkpoints | 27 | 27 |
| HITES 1061 original members awaiting individual archival review | 16 | 0 |
| Protected originals | 643 | 695 |
| AIIMS Jammu observations | 449 | 449 |
| Discovered candidates | 368 | 368 |

Four selected document jobs completed their document stages. Their overall verification jobs remained partial. HITES identified 15 multiparameter monitors and 10 ICU ventilators assigned to NCI-AIIMS Jhajjar. Its two exact CPPP lot records both show a 26 November 2026 closing at 13:00 IST. The shared programme still has no verified effective deadline. This is the one additional tender with equipment tied to verified regional delivery. [HITES original](https://api.hllhites.com/data/HITES/2026/September/ContentDocs/TF_ID_17897141807638ojhWNZ56Ykf5bq/BMTEQUIP3.pdf) · [Monitor lot](https://etenders.gov.in/eprocure/app?component=%24DirectLink&page=FrontEndViewTender&service=direct&sp=SGOJ1GHl57QPnWLQv1ttp%2Fw%3D%3D) · [Ventilator lot](https://etenders.gov.in/eprocure/app?component=%24DirectLink&page=FrontEndViewTender&service=direct&sp=SkxFFaXy7DHtE6dPGo7V%2FFg%3D%3D)

ICMR’s protected GeM mirror established nine ICU ventilators for delivery to Bhopal and the historical 13 November 2023 original deadline. It already had a confirmed equipment category, so the recovered quantity does not add an equipment-confirmed tender. The Obra package added confirmation of two syringe infusion pumps and contractual delivery in Uttar Pradesh. The Raipur buyer DOCX added confirmation of 20 modular multiparameter monitors. Its contractual destination names Trauma & Emergency without a geographic address, so delivery remains unresolved. [ICMR original](https://www.icmr.gov.in/icmrobject/custom_data/1703069756_final_tender_23102023.pdf) · [Obra original](https://bidplus.gem.gov.in/showbidDocument/10241675) · [Raipur original](https://bidplus-global.gem.gov.in/showbidDocument/10111524/NovQ426/3)

The remaining 35 Awaiting Verification records include 28 with saved originals, six old SKIMS archive notices with no job, and one old HLL case without a protected original. The restricted SKIMS file routes need permitted originals or exact issuer mirrors. Twelve saved AIIMS Jammu quotation covers received a targeted OCR review. Several printed dates contain handwriting or spacing that prevents reliable automatic interpretation. The two HLL Himachal nephrology and medical gas tenders cite an infusion-pump mounting pole in a technical specification. Page 33 of each original lists the actual purchases as dialysis machines, RO systems, dialysis reprocessors and medical gas systems. The page 86 schedule assigns them to eight named Himachal facilities. Those are outside the tracked equipment categories. Neither version supplies qualifying pump purchase evidence. [October HLL original](https://www.lifecarehll.com/file/download/reference/9a912f218d27a625d946ed56081d9123hYSKfXw) · [November HLL original](https://www.lifecarehll.com/file/download/reference/91dacc0f5b8d3192aa89bc86db450dc1hYWCeYA)

## Verified Active change in the earlier expansion

An isolated restoration reproduced the earlier 16 records at the earlier measurement time. No records entered the 13-record set during the comparison. These three specific records left it.

| Tender | Cause |
| --- | --- |
| GEM/2026/B/8258438 · GMCH Chandigarh | Deadline passed on 4 December at 12:00 IST. |
| GEM/2026/B/8289539 · AIIMS Jammu | The December 4 institutional mirror introduced a conflicting original containing purchased-item evidence. Line and quantity reconciliation remains pending. |
| GEM/2026/B/8051265 · NCI-AIIMS Jhajjar | The HITES archive listing change opened a legal-review requirement after the earlier check. The recorded 17 December deadline alone does not meet Verified Active requirements. |

There were no cancellations or regional-scope corrections among those three.

## Source capabilities and official access

Desktop run `698a0c75-c352-4a32-853a-ee3c34cf036d` completed four checkpoints. HITES delivered 17 historical observations, including the 16 official originals, and HMSCL delivered all 58 approved equipment rate-contract records over three pages. Seven HMSCL titles matched tracked equipment, and the catalogue rows remain distinct from new tender opportunities. Scan Monitor exports the HITES procurement evidence and the HMSCL entries. [HITES lot report](criticalcare-continuation-hites-archive.md) · [HMSCL official list](https://hmscl.org.in/Page.aspx?slug=equipment-instruments)

The focused ESIC and BBMB GeM run `901de949-86f0-46da-a08b-163ee8121539` recovered two pages per buyer, 40 observed listings and zero candidates. The first ESIC page reported 178 results. BBMB reported 111 on page one and 113 at the page two retry. Each page three failed with a connection error. The result window and the valid first pages prove partial buyer discovery. More pages and exact contractual hospital delivery require further evidence. [Official GeM Advanced Search](https://bidplus.gem.gov.in/advance-search)

The nine dedicated requirements have individual outcomes in the source coverage report. Exact PHSC, PILBS, MAMC, GMSH and Garhwal buyer planning and explicit receiving-site recognition were added. Punjab and Haryana state access, Chandigarh maintenance, and Uttarakhand’s invalid result table still prevent full source validation. Kichha delivery is already demonstrated for 109 syringe pumps, with the current tender’s material terms under review. [Source outcomes and 27 old checkpoints](criticalcare-continuation-source-coverage.md) · [Chandigarh, Jammu and Kashmir, Himachal Pradesh and Uttarakhand evidence](criticalcare-continuation-jk-chd-hp-uk.md)

Punjab remains the priority. PHSC used the same textual procurement reference ending in `/80` for two distinct official tender IDs, `2026_DHFW_162060_1` for an ICU ventilator and `2026_DHFW_162062_1` for a patient monitor. The exact issuer IDs stay separate. The live state organisation entry returned access denied during the latest probe. The facility installation allocations still require the issuer originals and BOQs. AIIMS Bathinda’s working HLL evidence remains available, and further products need their own buyer and delivery documents. [Punjab and Haryana prior official routes and evidence](additive-expansion-punjab-haryana.md)

## Preservation and end-to-end checks

- All 369 original tender UUIDs persist. Four had verified factual additions. All 13,228 earlier observation fingerprints, all 1,606 completed checkpoint fingerprints and all 643 earlier protected originals matched. Every one of the current 695 files passed SHA-256 and byte-size verification. The schedule remains off with Quick and 09:00 IST saved. AIIMS Jammu remains enabled with 449 observations and a successful 93-notice current publisher read. The other app copies were outside the selected Desktop runtime.
- The earlier institutional run is recorded as 273 of 274 complete in Desktop. The failed `archive:haryana` checkpoint and the same checkpoint completed in the subsequent 60-of-60 run both remain in history. The successful run did not have a saved reconciliation parent ID. The earlier 27 unfinished checkpoints remain intact. A December 2 dated window no longer represents a current listing, and the exact retryable Jammu and Kashmir latest-tenders route still timed out.
- The independently isolated backend suite passed 601 tests. The live Desktop Chromium run passed 12 tests. Its opt-in broad live Deep Scan test was skipped. The separate real four-checkpoint source run and browser-facing report export were exercised against the selected Desktop API. The independent audit also verified baseline evidence and scanned files against a separately restored database.
- The HITES archive handler and HMSCL listing adapter are additions to the existing planner and worker. The NIC organisation adapter and source requirements register carry the new scoped paths. The delivery matcher and Rishikesh adapter recognize the precise contractual institution and satellite listing. The existing verification engine, protected-document checks, status gates and original tender identities were retained. Source-specific original and attachment matching updates only the exact checked tender. The Scan Monitor export adds source evidence to its existing JSON.

[Full 75-record and 37-record cohort ledgers](criticalcare-continuation-verification-cohorts.md)
