# Phase 5 evidence audit

Snapshot from the app’s PostgreSQL database on **27 November 2026 at 11:55:15 IST**, read in one repeatable read, read-only transaction. The tables preserve the asset and deadline state at that time. Only explicit procurement destinations were used. Source listings are linked where a saved original was unavailable.

- The app had 231 discovered tenders, 170 with confirmed equipment, 34 with target delivery, 92 with outside delivery and 105 with unknown delivery. There were 137 with official open evidence, 125 with exact future deadlines and 10 verified active.
- All 224 distinct protected official originals matched their stored SHA-256 and byte counts, totaling 36,561,428 bytes. The database retained 88 AIIMS Jammu institutional listing observations.
- There were 60 current recovery records, consisting of 54 with originals, five requiring an original and one requiring judgment. The 208 historical latest partial, failed or blocked checks describe a broader group. Zero jobs were queued or running and zero unfinished stages were eligible for automatic retry.
- The 105 unknown records comprised 45 with past exact deadlines, 44 with future exact deadlines and 16 without exact deadlines. Twenty-seven had both confirmed equipment and a future deadline. Ninety-two had saved originals and 87 had extracted consignee rows. Twenty-six had multiple extracted rows. Three had multiple distinct printed addresses.
- The retained originals in the two cohorts exposed 154 distinct unreviewed linked files on known GeM attachment routes. The per-record counts deduplicate repeated links. They include possible BOQs, specifications, buyer terms and amendments. An unreviewed link identifies available evidence to inspect if its access is permitted.

## Evidence recovered from retained originals

- **GEM/2026/B/8270154** lists one complete C-arm with a flat-panel detector on page 1 and its Chandigarh Central Stores consignee on page 5. Official GeM Marketplace robots checks permitted the linked BOQ request. The single bounded retrieval returned a 1,558-byte CSV and corroborated quantity **1**, unit **Number** and delivery period **90 days**. The CSV lists protective equipment on separate lines. [Official original](https://bidplus.gem.gov.in/showbidDocument/10161292) · [Official BOQ](<https://mkp.gem.gov.in/uploaded_documents/51/16/877/OrderItem/BoqLineItemsDocument/2026/11/13/flat_2026-11-13-09-43-49_4675c7024e83b98e69ed306c9a1335f5.csv>)
- **GEM/2026/B/8090611** has 82 extracted delivery rows across pages 7–20. The revised parser links all 82 to the printed item sections. It extracts 547 low-end and 401 high-end monitors (271 and 130 in two independently reconciled high-end sections). The tables allocate 914 units, leaving 34 units unallocated by the extracted rows. Some delivery localities still require corroboration. [Official original](https://bidplus.gem.gov.in/showbidDocument/9954929)
- **GEM/2026/B/8292298** links the defibrillator heading on page 5 to its on-page and next-page schedule structure. Page 7 gives one unit, matching the printed item quantity. Both purchase items supply Surat, Gujarat. [Official original](https://bidplus.gem.gov.in/showbidDocument/10187015) · [Surat government PIN reference](https://www.suratmunicipal.gov.in/thecity/authorities)
- **GEM/2026/B/8129042** still reconciles exactly. Page 7 gives 18 allocations and 46 transport ventilators overall. Punjab has 11 and Jammu and Kashmir has four. The 31 outside units comprise Ladakh nine, Assam seven, Rajasthan five, Uttar Pradesh four, Andaman and Nicobar Islands three and Karnataka three. [Official original](https://bidplus.gem.gov.in/showbidDocument/9998873)
- **GEM/2026/B/8270646** gains official PIN support for Bemina, Srinagar. The listed purchases include disposable ventilator tubing and other accessories, so the extracted destinations do not confirm a qualifying ventilator. [Official original](https://bidplus.gem.gov.in/showbidDocument/10161877) · [District hospital PIN reference](https://srinagar.gov.in/public-utility-category/hospitals/)
- **GEM/2026/B/8005002** has two database records for the same issuer ID. The GeM original establishes 109 syringe infusion pumps for Rishikesh and the original deadline on 9 November. An institutional print shows a 4 November change to 17 November. A newer print shows a 16 November change to 7 December at 11:00 IST and opening on 8 December at 11:00 IST. Apply any confirmed extension once to the canonical GeM record after reconciling authoritative status and the intervening technical corrigendum. [GeM original](https://bidplus.gem.gov.in/showbidDocument/9856752) · [Earlier print](https://aiimsrishikesh.edu.in/images/upload_documents/GeM%20_%20Bid%20Finalization%20%289%29.pdf) · [Newer print](https://aiimsrishikesh.edu.in/images/upload_documents/GeM%20_%20Bid%20Finalization%20%2810%29.pdf) · [Technical corrigendum](https://aiimsrishikesh.edu.in/images/upload_documents/GeM-Bidding-Corr-9856752-3.pdf)

No other saved original in these cohorts established verified delivery of target equipment to Himachal Pradesh, Haryana or Uttarakhand. The appendix records unresolved status and geography independently so that newly available attachments can advance the appropriate record.

## Unknown delivery geography

| Official reference | Confirmed equipment | Deadline (IST) | Saved originals / extracted delivery rows | Unreviewed linked files | Evidence finding |
| --- | --- | --- | ---: | ---: | --- |
| [GEM/2026/B/8249397](<https://bidplus.gem.gov.in/showbidDocument/10137241>) | Yes | 27 Nov 13:00 | 1 / 1 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8280949](<https://bidplus.gem.gov.in/showbidDocument/10173955>) | Yes | 27 Nov 15:00 | 1 / 1 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8273101](<https://bidplus.gem.gov.in/showbidDocument/10164633>) | Yes | 27 Nov 17:00 | 1 / 1 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8233364](<https://bidplus.gem.gov.in/showbidDocument/10119237>) | Yes | 28 Nov 13:00 | 1 / 1 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8279707](<https://bidplus.gem.gov.in/showbidDocument/10172546>) | Yes | 28 Nov 16:00 | 1 / 1 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8278452](<https://bidplus.gem.gov.in/showbidDocument/10171055>) | Yes | 28 Nov 18:00 | 1 / 1 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8292298](<https://bidplus.gem.gov.in/showbidDocument/10187015>) | Yes | 30 Nov 11:00 | 1 / 2 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8234589](<https://bidplus.gem.gov.in/showbidDocument/10120613>) | Yes | 30 Nov 16:00 | 1 / 1 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8301010](<https://bidplus.gem.gov.in/showbidDocument/10197000>) | Yes | 30 Nov 21:00 | 1 / 1 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8301183](<https://bidplus.gem.gov.in/showbidDocument/10197206>) | Yes | 30 Nov 21:00 | 1 / 1 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8295859](<https://bidplus.gem.gov.in/showbidDocument/10191037>) | Yes | 01 Dec 14:00 | 1 / 1 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8090611](<https://bidplus.gem.gov.in/showbidDocument/9954929>) | Yes | 02 Dec 16:00 | 1 / 82 | 1 | Improved scope links 82 rows. Some printed addresses remain geographically unresolved. |
| [GEM/2026/B/7987632](<https://bidplus.gem.gov.in/showbidDocument/9836827>) | Yes | 02 Dec 18:00 | 1 / 1 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8268274](<https://bidplus.gem.gov.in/showbidDocument/10159129>) | Yes | 03 Dec 11:00 | 1 / 2 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8266587](<https://bidplus.gem.gov.in/showbidDocument/10157253>) | Yes | 03 Dec 13:00 | 1 / 1 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8312713](<https://bidplus.gem.gov.in/showbidDocument/10210727>) | Yes | 05 Dec 13:00 | 1 / 5 | 2 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8214792](<https://bidplus.gem.gov.in/showbidDocument/10097589>) | Yes | 05 Dec 17:00 | 1 / 1 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8214890](<https://bidplus.gem.gov.in/showbidDocument/10097689>) | Yes | 05 Dec 18:00 | 1 / 1 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8246013](<https://bidplus.gem.gov.in/showbidDocument/10133401>) | Yes | 05 Dec 21:00 | 1 / 1 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8316618](<https://bidplus.gem.gov.in/showbidDocument/10215267>) | Yes | 07 Dec 13:00 | 1 / 1 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8246477](<https://bidplus.gem.gov.in/showbidDocument/10133913>) | Yes | 07 Dec 21:00 | 1 / 1 | 2 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8304054](<https://bidplus.gem.gov.in/showbidDocument/10200593>) | Yes | 08 Dec 12:00 | 1 / 6 | 3 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8132842](<https://bidplus.gem.gov.in/showbidDocument/10003172>) | Yes | 08 Dec 13:00 | 1 / 1 | 2 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8229525](<https://bidplus.gem.gov.in/showbidDocument/10114760>) | Yes | 08 Dec 16:00 | 1 / 1 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8289699](<https://bidplus.gem.gov.in/showbidDocument/10184011>) | Yes | 09 Dec 16:00 | 1 / 1 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8276482](<https://bidplus.gem.gov.in/showbidDocument/10168531>) | Yes | 10 Dec 11:00 | 1 / 1 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8305837](<https://bidplus.gem.gov.in/showbidDocument/10202797>) | Yes | 14 Dec 15:00 | 1 / 1 | 1 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8271036](<https://bidplus.gem.gov.in/showbidDocument/10162317>) | No | 28 Nov 13:00 | 1 / 2 | 1 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8276126](<https://bidplus.gem.gov.in/showbidDocument/10168138>) | No | 28 Nov 15:00 | 1 / 1 | 0 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8283839](<https://bidplus.gem.gov.in/showbidDocument/10177337>) | No | 28 Nov 15:00 | 1 / 14 | 2 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8273919](<https://bidplus.gem.gov.in/showbidDocument/10165532>) | No | 30 Nov 13:00 | 1 / 1 | 1 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8228893](<https://bidplus.gem.gov.in/showbidDocument/10114017>) | No | 30 Nov 16:00 | 1 / 1 | 2 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8258205](<https://bidplus.gem.gov.in/showbidDocument/10147668>) | No | 01 Dec 12:00 | 1 / 1 | 2 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8091934](<https://bidplus.gem.gov.in/showbidDocument/9956481>) | No | 01 Dec 14:00 | 1 / 1 | 2 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8031498](<https://bidplus.gem.gov.in/showbidDocument/9886933>) | No | 02 Dec 17:00 | 1 / 6 | 2 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8062874](<https://bidplus.gem.gov.in/showbidDocument/9923176>) | No | 02 Dec 17:00 | 1 / 6 | 2 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8263099](<https://bidplus.gem.gov.in/showbidDocument/10153241>) | No | 03 Dec 11:00 | 1 / 1 | 1 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8232888](<https://bidplus.gem.gov.in/showbidDocument/10118713>) | No | 03 Dec 16:00 | 1 / 5 | 6 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8293851](<https://bidplus.gem.gov.in/showbidDocument/10188805>) | No | 04 Dec 19:00 | 1 / 95 | 3 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8264958](<https://bidplus.gem.gov.in/showbidDocument/10155331>) | No | 07 Dec 15:00 | 1 / 12 | 3 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8286896](<https://bidplus.gem.gov.in/showbidDocument/10180824>) | No | 10 Dec 11:00 | 1 / 2 | 3 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [GEM/2026/B/8306528](<https://bidplus.gem.gov.in/showbidDocument/10203663>) | No | 14 Dec 13:00 | 1 / 5 | 3 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8290374](<https://bidplus.gem.gov.in/showbidDocument/10184763>) | No | 14 Dec 15:00 | 1 / 1 | 2 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8202782](<https://bidplus.gem.gov.in/showbidDocument/10083692>) | No | 14 Dec 17:00 | 1 / 7 | 8 | Official references corroborate the printed delivery addresses outside monitored regions. |
| [Final-GeM-Bidding-10137208.pdf](<https://www.aiimsjammu.edu.in/wp-content/uploads/2026/11/Final-GeM-Bidding-10137208.pdf>) | No | — | 0 / 0 | 0 | Institutional connector excluded from automation. Use national discovery or permitted manual import. |
| [GEM/2026/B/8005002](<https://aiimsrishikesh.edu.in/images/upload_documents/GeM-Bidding-9856752%20%281%29.pdf>) | No | 2026-11-10 (listing) | 4 / 1 | 3 | Original schedule on page 6. Duplicate issuer record and different amendment deadlines need judgment. |
| [GEM/2026/B/8249367](<https://bidplus.gem.gov.in/showbidDocument/10137208>) | No | 2026-12-11 (listing) | 0 / 0 | 0 | National GeM original route available. Prior verification applied an institutional exclusion. |
| [GEM/2026/R/775309](<https://bidplus.gem.gov.in/showradocumentPdf/10202852>) | No | 2026-11-25 (listing) | 1 / 0 | 0 | Reverse-auction original refers to the parent bid for technical terms. Consignee schedule absent. |
| [GEM/2026/R/775808](<https://bidplus.gem.gov.in/showradocumentPdf/10206177>) | No | 2026-11-25 (listing) | 1 / 0 | 0 | Reverse-auction original refers to the parent bid for technical terms. Consignee schedule absent. |
| [GeM-Bidding-10167158-3.pdf](<https://www.aiimsjammu.edu.in/wp-content/uploads/2026/11/GeM-Bidding-10167158-3.pdf>) | No | — | 0 / 0 | 0 | Institutional connector excluded from automation. Use national discovery or permitted manual import. |
| [GeM-Bidding-10183834.pdf](<https://www.aiimsjammu.edu.in/wp-content/uploads/2026/11/GeM-Bidding-10183834.pdf>) | No | — | 0 / 0 | 0 | Institutional connector excluded from automation. Use national discovery or permitted manual import. |
| [GeM-Bidding-8483966.pdf](<https://www.aiimsjammu.edu.in/wp-content/uploads/2025/11/05/GeM-Bidding-8483966.pdf>) | No | — | 0 / 0 | 0 | Institutional connector excluded from automation. Use national discovery or permitted manual import. |
| [GeM-Bidding-8485742-1-1.pdf](<https://www.aiimsjammu.edu.in/wp-content/uploads/2025/10/GeM-Bidding-8485742-1-1.pdf>) | No | — | 0 / 0 | 0 | Institutional connector excluded from automation. Use national discovery or permitted manual import. |
| [GeM-Bidding-8975222-2.pdf](<https://www.aiimsjammu.edu.in/wp-content/uploads/2026/02/GeM-Bidding-8975222-2.pdf>) | No | — | 0 / 0 | 0 | Institutional connector excluded from automation. Use national discovery or permitted manual import. |
| [GeM-Bidding-9180770-1-1.pdf](<https://www.aiimsjammu.edu.in/wp-content/uploads/2026/04/GeM-Bidding-9180770-1-1.pdf>) | No | — | 0 / 0 | 0 | Institutional connector excluded from automation. Use national discovery or permitted manual import. |
| [GeM-Bidding-9925584.pdf](<https://www.aiimsjammu.edu.in/wp-content/uploads/2026/10/GeM-Bidding-9925584.pdf>) | No | — | 0 / 0 | 0 | Institutional connector excluded from automation. Use national discovery or permitted manual import. |
| [JKMSCL/Criticalcare/2025-26/New/02](<https://www.jkmsclbusiness.com/pdf/monitor.pdf>) | No | 2026-05-27 (listing) | 0 / 0 | 0 | Official PDF route listed. The recorded April or May closing makes retrieval historical. |
| [JKMSCL/Criticalcare/2025-26/New/03](<https://www.jkmsclbusiness.com/pdf/infsbd.pdf>) | No | 2026-05-27 (listing) | 0 / 0 | 0 | Official PDF route listed. The recorded April or May closing makes retrieval historical. |
| [JKMSCL/Criticalcare/2025-26/New/06](<https://www.jkmsclbusiness.com/pdf/vansbd.pdf>) | No | 2026-05-27 (listing) | 0 / 0 | 0 | Official PDF route listed. The recorded April or May closing makes retrieval historical. |
| [NIT/JKMSCL/M&E/2026/689](<https://www.jkmsclbusiness.com/pdf/sbd24042026.pdf>) | No | 2026-04-25 (listing) | 0 / 0 | 0 | Official PDF route listed. The recorded April or May closing makes retrieval historical. |
| [GEM/2026/B/7245643](<https://bidplus.gem.gov.in/showbidDocument/8993338>) | Yes | 09 Mar 15:00 (past) | 1 / 1 | 1 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/7245876](<https://bidplus.gem.gov.in/showbidDocument/8993596>) | Yes | 09 Mar 15:00 (past) | 1 / 1 | 1 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/7679368](<https://bidplus.gem.gov.in/showbidDocument/9485029>) | Yes | 30 Jul 15:00 (past) | 1 / 1 | 1 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/7880706](<https://bidplus.gem.gov.in/showbidDocument/9713790>) | Yes | 07 Sep 15:00 (past) | 1 / 1 | 2 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/7722618](<https://bidplus.gem.gov.in/showbidDocument/9533842>) | Yes | 17 Sep 15:00 (past) | 1 / 1 | 1 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/7986174](<https://bidplus.gem.gov.in/showbidDocument/9835190>) | Yes | 23 Sep 15:00 (past) | 1 / 1 | 1 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/7986969](<https://bidplus.gem.gov.in/showbidDocument/9836083>) | Yes | 23 Sep 15:00 (past) | 1 / 1 | 1 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/8156236](<https://bidplus.gem.gov.in/showbidDocument/10029975>) | Yes | 27 Oct 16:00 (past) | 1 / 1 | 1 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/8156050](<https://bidplus.gem.gov.in/showbidDocument/10029773>) | Yes | 27 Oct 17:00 (past) | 1 / 1 | 1 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/8053337](<https://bidplus.gem.gov.in/showbidDocument/9912090>) | Yes | 28 Oct 19:00 (past) | 1 / 2 | 1 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/8044124](<https://bidplus.gem.gov.in/showbidDocument/9901781>) | Yes | 28 Oct 20:00 (past) | 1 / 1 | 1 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/8050192](<https://bidplus.gem.gov.in/showbidDocument/9908524>) | Yes | 29 Oct 14:00 (past) | 1 / 2 | 1 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/8045068](<https://bidplus.gem.gov.in/showbidDocument/9902803>) | Yes | 29 Oct 20:00 (past) | 1 / 2 | 1 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/8172525](<https://bidplus.gem.gov.in/showbidDocument/10048370>) | Yes | 02 Nov 12:00 (past) | 1 / 2 | 1 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/8025940](<https://bidplus.gem.gov.in/showbidDocument/9880594>) | Yes | 05 Nov 15:00 (past) | 1 / 1 | 1 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8200724](<https://bidplus.gem.gov.in/showbidDocument/10081273>) | Yes | 05 Nov 16:00 (past) | 1 / 1 | 0 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/8047276](<https://bidplus.gem.gov.in/showbidDocument/9905290>) | Yes | 06 Nov 16:00 (past) | 1 / 1 | 1 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8048046](<https://bidplus.gem.gov.in/showbidDocument/9906151>) | Yes | 06 Nov 16:00 (past) | 1 / 1 | 1 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8187936](<https://bidplus.gem.gov.in/showbidDocument/10066538>) | Yes | 12 Nov 14:00 (past) | 1 / 1 | 1 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/8074428](<https://bidplus.gem.gov.in/showbidDocument/9936224>) | Yes | 12 Nov 16:00 (past) | 1 / 1 | 1 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/8190016](<https://bidplus.gem.gov.in/showbidDocument/10068826>) | Yes | 13 Nov 15:00 (past) | 1 / 1 | 1 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8215966](<https://bidplus.gem.gov.in/showbidDocument/10098911>) | Yes | 19 Nov 15:00 (past) | 1 / 1 | 1 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/8216581](<https://bidplus.gem.gov.in/showbidDocument/10099611>) | Yes | 19 Nov 18:00 (past) | 1 / 1 | 1 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/8222684](<https://bidplus.gem.gov.in/showbidDocument/10106594>) | Yes | 21 Nov 19:00 (past) | 1 / 1 | 1 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8221969](<https://bidplus.gem.gov.in/showbidDocument/10105778>) | Yes | 23 Nov 12:00 (past) | 1 / 1 | 1 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8233822](<https://bidplus.gem.gov.in/showbidDocument/10119752>) | Yes | 24 Nov 16:00 (past) | 1 / 1 | 1 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8234844](<https://bidplus.gem.gov.in/showbidDocument/10120886>) | Yes | 24 Nov 16:00 (past) | 1 / 1 | 1 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/8260473](<https://bidplus.gem.gov.in/showbidDocument/10150245>) | Yes | 24 Nov 17:00 (past) | 1 / 8 | 3 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8030113](<https://bidplus.gem.gov.in/showbidDocument/9885336>) | Yes | 25 Nov 11:00 (past) | 1 / 1 | 0 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8244284](<https://bidplus.gem.gov.in/showbidDocument/10131486>) | Yes | 25 Nov 13:00 (past) | 1 / 1 | 1 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8263130](<https://bidplus.gem.gov.in/showbidDocument/10153273>) | Yes | 25 Nov 14:00 (past) | 1 / 5 | 3 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8149859](<https://bidplus.gem.gov.in/showbidDocument/10022807>) | Yes | 25 Nov 15:00 (past) | 1 / 1 | 2 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/8234368](<https://bidplus.gem.gov.in/showbidDocument/10120368>) | Yes | 25 Nov 19:00 (past) | 1 / 6 | 3 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8196446](<https://bidplus.gem.gov.in/showbidDocument/10076192>) | Yes | 27 Nov 10:00 (past) | 1 / 1 | 1 | Printed delivery place or PIN needs official corroboration. Some pages have limited readable text. |
| [GEM/2026/B/7914955](<https://bidplus.gem.gov.in/showbidDocument/9752974>) | No | 15 Sep 15:00 (past) | 1 / 0 | 1 | No labeled delivery schedule recovered. Buyer office remains insufficient. |
| [GEM/2026/B/7942368](<https://bidplus-global.gem.gov.in/showbidDocument/9784325/AugQ326/3>) | No | 21 Oct 19:00 (past) | 1 / 0 | 1 | No delivery rows extracted. Some pages have limited readable text. |
| [GEM/2026/B/7938670](<https://bidplus.gem.gov.in/showbidDocument/9780161>) | No | 22 Oct 12:00 (past) | 1 / 0 | 1 | No labeled delivery schedule recovered. Buyer office remains insufficient. |
| [GEM/2026/B/7928573](<https://bidplus.gem.gov.in/showbidDocument/9768893>) | No | 05 Nov 13:00 (past) | 1 / 3 | 4 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/8205981](<https://bidplus.gem.gov.in/showbidDocument/10087502>) | No | 14 Nov 12:00 (past) | 1 / 4 | 4 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/8212244](<https://bidplus.gem.gov.in/showbidDocument/10094627>) | No | 18 Nov 17:00 (past) | 1 / 1 | 1 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/8252309](<https://bidplus.gem.gov.in/showbidDocument/10140578>) | No | 21 Nov 10:00 (past) | 1 / 1 | 0 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/8252481](<https://bidplus.gem.gov.in/showbidDocument/10140797>) | No | 21 Nov 11:00 (past) | 1 / 1 | 0 | Stored fields or identity conflict. Resolve concordance before promoting geography. |
| [GEM/2026/B/8215312](<https://bidplus.gem.gov.in/showbidDocument/10098167>) | No | 26 Nov 12:00 (past) | 1 / 78 | 3 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8209880](<https://bidplus.gem.gov.in/showbidDocument/10091937>) | No | 26 Nov 14:00 (past) | 1 / 1 | 2 | Printed delivery place or PIN needs official corroboration. |
| [GEM/2026/B/8278925](<https://bidplus.gem.gov.in/showbidDocument/10171615>) | No | 26 Nov 14:00 (past) | 1 / 5 | 2 | Printed delivery place or PIN needs official corroboration. |

## Current outstanding evidence

These are the recovery records at the same snapshot. Deadline and status can change during the day. A local parser replay uses the hash-matched originals and can only establish the evidence present in those documents.

| Official reference | Geography | Missing verified-active requirements | Unreviewed linked files | Next evidence step |
| --- | --- | --- | ---: | --- |
| [GEM/2026/B/8249397](<https://bidplus.gem.gov.in/showbidDocument/10137241>) | unknown | target delivery | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8280949](<https://bidplus.gem.gov.in/showbidDocument/10173955>) | unknown | target delivery | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8273101](<https://bidplus.gem.gov.in/showbidDocument/10164633>) | unknown | target delivery | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8233364](<https://bidplus.gem.gov.in/showbidDocument/10119237>) | unknown | target delivery | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8279707](<https://bidplus.gem.gov.in/showbidDocument/10172546>) | unknown | target delivery, amendment review | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8278452](<https://bidplus.gem.gov.in/showbidDocument/10171055>) | unknown | target delivery | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8292298](<https://bidplus.gem.gov.in/showbidDocument/10187015>) | unknown | target delivery | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8234589](<https://bidplus.gem.gov.in/showbidDocument/10120613>) | unknown | target delivery | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8301010](<https://bidplus.gem.gov.in/showbidDocument/10197000>) | unknown | target delivery | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8301183](<https://bidplus.gem.gov.in/showbidDocument/10197206>) | unknown | target delivery | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8295859](<https://bidplus.gem.gov.in/showbidDocument/10191037>) | unknown | target delivery | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8090611](<https://bidplus.gem.gov.in/showbidDocument/9954929>) | unknown | target delivery | 1 | Parser replay can improve item or delivery evidence |
| [GEM/2026/B/7987632](<https://bidplus.gem.gov.in/showbidDocument/9836827>) | unknown | target delivery | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8268274](<https://bidplus.gem.gov.in/showbidDocument/10159129>) | unknown | target delivery | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8266587](<https://bidplus.gem.gov.in/showbidDocument/10157253>) | unknown | target delivery | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8312713](<https://bidplus.gem.gov.in/showbidDocument/10210727>) | unknown | target delivery | 2 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8214792](<https://bidplus.gem.gov.in/showbidDocument/10097589>) | unknown | target delivery | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8214890](<https://bidplus.gem.gov.in/showbidDocument/10097689>) | unknown | target delivery | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8246013](<https://bidplus.gem.gov.in/showbidDocument/10133401>) | unknown | target delivery | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8316618](<https://bidplus.gem.gov.in/showbidDocument/10215267>) | unknown | target delivery | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8246477](<https://bidplus.gem.gov.in/showbidDocument/10133913>) | unknown | target delivery | 2 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8304054](<https://bidplus.gem.gov.in/showbidDocument/10200593>) | unknown | target delivery | 3 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8132842](<https://bidplus.gem.gov.in/showbidDocument/10003172>) | unknown | target delivery | 2 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8229525](<https://bidplus.gem.gov.in/showbidDocument/10114760>) | unknown | target delivery | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8289699](<https://bidplus.gem.gov.in/showbidDocument/10184011>) | unknown | target delivery | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8276482](<https://bidplus.gem.gov.in/showbidDocument/10168531>) | unknown | target delivery, official open status, fresh status | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8305837](<https://bidplus.gem.gov.in/showbidDocument/10202797>) | unknown | target delivery | 1 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8271036](<https://bidplus.gem.gov.in/showbidDocument/10162317>) | unknown | equipment, target delivery | 1 | Inspect linked purchase files if they can supply the missing evidence |
| [GEM/2026/B/8276126](<https://bidplus.gem.gov.in/showbidDocument/10168138>) | unknown | equipment, target delivery | 0 | New official delivery or purchased-item evidence needed |
| [GEM/2026/B/8283839](<https://bidplus.gem.gov.in/showbidDocument/10177337>) | unknown | equipment, target delivery | 2 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8292887](<https://bidplus.gem.gov.in/showbidDocument/10187697>) | target | equipment | 1 | Current purchase lines show non-target goods or equipment parts |
| [GEM/2026/B/8273919](<https://bidplus.gem.gov.in/showbidDocument/10165532>) | unknown | equipment, target delivery | 1 | Inspect linked purchase files if they can supply the missing evidence |
| [GEM/2026/B/8293369](<https://bidplus.gem.gov.in/showbidDocument/10188247>) | target | equipment | 1 | Current purchase lines show non-target goods or equipment parts |
| [GEM/2026/B/8228893](<https://bidplus.gem.gov.in/showbidDocument/10114017>) | unknown | equipment, target delivery | 2 | Inspect linked purchase files if they can supply the missing evidence |
| [GEM/2026/B/8258205](<https://bidplus.gem.gov.in/showbidDocument/10147668>) | unknown | equipment, target delivery | 2 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8091934](<https://bidplus.gem.gov.in/showbidDocument/9956481>) | unknown | equipment, target delivery | 2 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8304866](<https://bidplus.gem.gov.in/showbidDocument/10201572>) | target | equipment | 3 | Current purchase lines show non-target goods or equipment parts |
| [GEM/2026/B/8031498](<https://bidplus.gem.gov.in/showbidDocument/9886933>) | unknown | equipment, target delivery | 2 | Inspect linked purchase files if they can supply the missing evidence |
| [GEM/2026/B/8062874](<https://bidplus.gem.gov.in/showbidDocument/9923176>) | unknown | equipment, target delivery | 2 | Inspect linked purchase files if they can supply the missing evidence |
| [GEM/2026/B/8156522](<https://bidplus.gem.gov.in/showbidDocument/10030292>) | target | equipment | 3 | Current purchase lines show non-target goods or equipment parts |
| [GEM/2026/B/8263099](<https://bidplus.gem.gov.in/showbidDocument/10153241>) | unknown | equipment, target delivery | 1 | Inspect linked purchase files if they can supply the missing evidence |
| [GEM/2026/B/8232888](<https://bidplus.gem.gov.in/showbidDocument/10118713>) | unknown | equipment, target delivery | 6 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8310386](<https://bidplus.gem.gov.in/showbidDocument/10208084>) | target | equipment | 2 | Current purchase lines show non-target goods or equipment parts |
| [GEM/2026/B/8298167](<https://bidplus.gem.gov.in/showbidDocument/10193787>) | target | equipment | 3 | Current purchase lines show non-target goods or equipment parts |
| [GEM/2026/B/8293851](<https://bidplus.gem.gov.in/showbidDocument/10188805>) | unknown | equipment, target delivery | 3 | Inspect linked purchase files if they can supply the missing evidence |
| [GEM/2026/B/8270646](<https://bidplus.gem.gov.in/showbidDocument/10161877>) | target | equipment, official open status, fresh status | 2 | Parser replay can improve delivery rows. Purchase remains accessories |
| [GEM/2026/B/8264958](<https://bidplus.gem.gov.in/showbidDocument/10155331>) | unknown | equipment, target delivery | 3 | Parser replay can improve item or delivery evidence |
| [GEM/2026/B/8270154](<https://bidplus.gem.gov.in/showbidDocument/10161292>) | target | equipment | 2 | Protected-original replay can establish the qualifying C-arm |
| [GEM/2026/B/8286896](<https://bidplus.gem.gov.in/showbidDocument/10180824>) | unknown | equipment, target delivery | 3 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8306528](<https://bidplus.gem.gov.in/showbidDocument/10203663>) | unknown | equipment, target delivery | 3 | Current purchase lines show non-target goods or equipment parts |
| [GEM/2026/B/8290374](<https://bidplus.gem.gov.in/showbidDocument/10184763>) | unknown | equipment, target delivery | 2 | Inspect linked purchase files if they can supply the missing evidence |
| [GEM/2026/B/8202782](<https://bidplus.gem.gov.in/showbidDocument/10083692>) | unknown | equipment, target delivery | 8 | Protected-original replay can establish outside delivery |
| [GEM/2026/B/8005002](<https://aiimsrishikesh.edu.in/images/upload_documents/GeM-Bidding-9856752%20%281%29.pdf>) | unknown | equipment, target delivery, future exact deadline, official open status, fresh status, consistent evidence, amendment review | 3 | Manual judgment on the GeM issuer record and extensions |
| [GEM/2026/B/8249367](<https://bidplus.gem.gov.in/showbidDocument/10137208>) | unknown | equipment, target delivery, future exact deadline, official open status, fresh status | 0 | Needs a fresh check through national GeM |
| [GEM/2026/R/775309](<https://bidplus.gem.gov.in/showradocumentPdf/10202852>) | unknown | equipment, target delivery, future exact deadline, official open status, fresh status, amendment review | 0 | Review the parent purchase and legal status separately |
| [GEM/2026/R/775808](<https://bidplus.gem.gov.in/showradocumentPdf/10206177>) | unknown | equipment, target delivery, future exact deadline, official open status, fresh status | 0 | Review the parent purchase and legal status separately |
| [JKMSCL/Criticalcare/2025-26/New/02](<https://www.jkmsclbusiness.com/pdf/monitor.pdf>) | unknown | equipment, target delivery, future exact deadline, official open status, fresh status | 0 | Original route known. Historical listed closing |
| [JKMSCL/Criticalcare/2025-26/New/03](<https://www.jkmsclbusiness.com/pdf/infsbd.pdf>) | unknown | equipment, target delivery, future exact deadline, official open status, fresh status | 0 | Original route known. Historical listed closing |
| [JKMSCL/Criticalcare/2025-26/New/06](<https://www.jkmsclbusiness.com/pdf/vansbd.pdf>) | unknown | equipment, target delivery, future exact deadline, official open status, fresh status | 0 | Original route known. Historical listed closing |
| [NIT/JKMSCL/M&E/2026/689](<https://www.jkmsclbusiness.com/pdf/sbd24042026.pdf>) | unknown | equipment, target delivery, future exact deadline, official open status, fresh status | 0 | Original route known. Historical listed closing |
