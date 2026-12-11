# Phase 9 procurement source coverage

## Original Comprehensive Deep Scan

The Desktop run `5d401632-eb0e-4957-b285-91856b6408bb` started on 2 December at 09:50 IST and settled at 15:58 IST after an interruption and a targeted retry. At the Phase 9 starting snapshot, 160 of 218 checkpoints had committed. The operator retried 31 eligible GeM pages and two Jammu and Kashmir pages under the same run identity. GeM's public result pagination added 58 more checkpoints during recovery. All 160 previously committed pages retained their status, attempt count, completion time and fingerprint.

The final report contains **249 of 276 completed checkpoints**, 21 failed and six deferred. It records **3,551 listing-row observations** across the completed pages and **143 distinct saved tender IDs** observed during the run. Several sources can publish the same bid. Neither count measures how many newly discovered or verified active tenders this run created. GeM finished every one of its 212 planned pages. Twenty-five state and national portal checkpoints remained failed or deferred after redirects. Two Jammu and Kashmir requests timed out on the targeted retry.

## Individual outcomes for the Phase 9 opening cohort

| Connector | Original Desktop run | Phase 9 engineering and remaining scope |
| --- | --- | --- |
| GeM | 212 of 212 | The public date-window and buyer/category/consignee results completed after the eligible network retry. The run retained full dynamic paging within the selected forms and windows. Additional buyer-specific and longitudinal discovery remain separate from this result. [GeM](https://bidplus.gem.gov.in/advance-search) |
| CPPP | 0 of 2, redirects | Exact same-origin maintenance detection now reports the interruption. Named central buyers and tender detail or legal forms require a reachable public route. [CPPP](https://eprocure.gov.in/eprocure/app) |
| CPPP ePublishing | 0 of 2, redirects | Separate application, source ID and checkpoints are preserved. Review the official publication archive and referenced submission portal once reachable. [ePublishing](https://eprocure.gov.in/epublish/app) |
| Punjab eProcurement | 0 of 2, redirects | The public landing and date route stay independently tracked. Use the named PHSC, DMER and institution routes when official access returns. [Punjab eProcurement](https://eproc.punjab.gov.in/nicgep/app) |
| Chandigarh eTenders | 0 of 2, redirects | The public landing and date route stay independently tracked. GMCH and GMSH searches require their reachable issuer paths. [Chandigarh eTenders](https://etenders.chd.nic.in/nicgep/app) |
| Himachal Pradesh eTenders | 0 of 6, four redirects and two deferred | Confirmed maintenance separately. The organisation index and seven-day route remain available in the plan, subject to access. Chamba exact-original and corrigendum retrieval still require official publication. [HP eTenders](https://hptenders.gov.in/nicgep/app) |
| Jammu and Kashmir eTenders | 0 of 2, two timeouts | Both eligible pages were retried on the existing run. Exact issuer checks remain possible once the site responds. [JK eTenders](https://jktenders.gov.in/nicgep/app) |
| Haryana eTenders | 0 of 3, redirects | The seven-day scope is included. The issuer organisation routes require a usable public listing. [Haryana eTenders](https://etenders.hry.nic.in/nicgep/app) |
| Uttarakhand eTenders | 0 of 8, four redirects and four deferred | Confirmed maintenance separately. The five verified buyer controls remain planned. Doon, Almora, Srinagar Garhwal and additional district buyers require access to their reviewed issuer routes. [Uttarakhand eTenders](https://uktenders.gov.in/nicgep/app) |
| HLL Lifecare | 4 of 4 | Expanded Deep through nine current-register pages. Pages five through nine yielded 72 observations and three matching historical equipment detail records in official validation. The ninth page carried the final 12 records at the check. Archives and separate E-Tender publications remain distinct. [HLL](https://www.lifecarehll.com/tender) |
| ICMR | 6 of 6 | Expanded Deep to pages seven and eight. The two newly checked pages held 100 observations and no configured equipment candidates. The observed pager extended to page 77. [ICMR](https://www.icmr.gov.in/tenders) |
| GMC Patiala | 1 of 1 | The official table showed 94 rows at the controlled check. Reused file links require exact identity validation, with a separate state publication route. [GMC Patiala](https://tenders.gmcpatiala.edu.in/) |
| NHM Punjab | 1 of 1 | The official Active and Closed sections showed 24 rows at the controlled check. Official state publication and issuer-specific extensions remain separate. [NHM Punjab](https://nhm.punjab.gov.in/nhmwebsite/tender.php) |
| SKIMS Soura | 9 of 9 | Expanded Imports, Purchase I and Purchase II to page four each. The new pages supplied 60 observations with no configured equipment candidate. The observed archives were longer. [SKIMS tenders](https://skims.ac.in/index.php/tenders.html) |

The five partial institutional requirements reported in Phase 7 were HLL, ICMR, GMC Patiala, NHM Punjab and SKIMS. The Phase 9 starting live classification added GeM and eight CPPP or state connectors because their most recent scope was incomplete. The registry still holds 43 registered sources and 23 implemented connectors. The code and live observations distinguish latest run coverage from connector implementation and from the completeness of public procurement. [NIC access and manual routes](phase9-nic-sources.md) · [Institutional live checks and replay](phase9-institution-sources.md)

## Scoped production validation

Desktop worker run `2fa597c9-2dee-4cf9-8e6d-0447f867de3a` completed at 16:04 IST. It committed five HLL pages with 72 observations and three candidate IDs, two ICMR pages with 100 observations, three SKIMS pages with 60 observations and two GeM pages with 11 observations. The live scoped total was **12 of 12 pages** and **243 observations**. The three HLL cases were historical. There were zero configured equipment candidates on the scoped ICMR, SKIMS or GeM pages. HLL and ICMR page identity is shared across their numbered listing sequences so page-boundary diagnostics use the actual adjacent pages.

The GeM searches used exact `ALMORA` and `NAINITAL` values verified in the official public Uttarakhand consignee control. The live sample covered 2–4 December. The new searches use the existing 30-day split-window plan and preserve the earlier query ordinals. They supplement the existing Dehradun consignee search, Uttarakhand Health and Family Welfare buyer search, AIIMS/Rishikesh issuer publications and exact Kichha review. The sample does not establish an active Uttarakhand opportunity. [GeM Advanced Search](https://bidplus.gem.gov.in/advance-search) · [Uttarakhand public routes](phase9-nic-sources.md)

At 21:25 IST the live matrix reported ten validated latest scopes and 13 partial. GeM moved from partial to validated for the completed latest scope. The other 13 entries retain their measured limitations above.
