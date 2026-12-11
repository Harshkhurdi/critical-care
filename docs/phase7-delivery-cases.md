# Phase 7 delivery evidence

The frozen PostgreSQL snapshot at 16:02 IST on 28 November 2026 contained 76 discovered records with unknown delivery geography. Of those, 41 had confirmed equipment, 11 had both a future exact closing and a saved open status, and two met all three conditions. A twelfth record had a future exact closing and unknown status. Fifty-two had a past closing and 12 had no established closing in the snapshot.

The local review selected each record's own primary document, checked its complete SHA-256 against the saved official document record, and ran the PDF parser on its original bytes. This covered 67 records. Eight institutional AIIMS Jammu observations and the GMC Chamba candidate had no primary document under their own record in the snapshot. The institutional AIIMS Rishikesh copy of the Kichha procurement had its own saved original.

| Source of the 76 baseline records | Records | With a retained original |
| --- | ---: | ---: |
| GeM | 58 | 58 |
| AIIMS Jammu institutional observations | 8 | 0 |
| JKMSCL | 4 | 4 |
| HLL Lifecare | 3 | 3 |
| GeM Global Tender Enquiry | 1 | 1 |
| AIIMS Rishikesh | 1 | 1 |
| Himachal Pradesh eTenders | 1 | 0 |

## Offline results for the same 76 records

The initial offline pass returned 374 delivery rows. A second checksum-verified pass with parser `official-layout-11` returned 377, including three page 2 contractual delivery clauses. The table groups records by all addresses returned for that record. The database cohort began with unknown geography for all 76. These offline results measure what each original supports. Live tender status and persisted changes are reported separately.

| Result for the printed delivery addresses | Initial offline pass, records | Revised offline pass, records | Revised delivery rows |
| --- | ---: | ---: | ---: |
| Every returned row in a target region | 1 | 4 | 11 |
| Every returned row outside the six target regions | 7 | 42 | 264 |
| Every returned row geographically unresolved | 49 | 14 | 20 |
| Both outside and unresolved rows | 1 | 1 | 82 |
| Original present, no delivery row returned | 9 | 6 | 0 |
| No original under this record | 9 | 9 | 0 |
| **Total** | **76** | **76** | **377** |

Three of the six originals with no returned row specify the Bemina warehouse in their contract clauses, documented below. The other three are two reverse-auction schedules and the JKMSCL rate contract. The 14 records with wholly unresolved addresses all had past closings at the baseline. Their GeM bid suffixes are 8030113, 8074428, 8200724, 8209880, 8212244, 8216581, 8221969, 8222684, 8233822, 8234368, 8252309, 8252481, 8271036 and 8276126. Each has a printed consignee address requiring further corroboration. The mixed record, 8090611, has 13 corroborated outside rows and 69 unresolved rows.

Several repeated historical destinations now have official references, including the medical college in Kushinagar, AIIMS Jodhpur, the procurement corporation at Namkum, ACTREC in Kharghar, and the West Bengal Medical Services Corporation at Salt Lake. An exact postal match establishes a state or locality. Naming a campus additionally requires the institution to appear in the consignee address. A masked address that retains only “Baramulla” supports its district. A masked “Kamrup” supports Assam, whose official directory distinguishes rural and metro districts. [Kushinagar](https://kushinagar.nic.in/public-utility-category/hospitals/) · [Jodhpur](https://aiimsjodhpur.edu.in/residents_rec/result/JR%20SELECTED%20LIST%20%282022%29-19222.pdf) · [Namkum](https://jmhidpcl.jharkhand.gov.in/aboutus.php) · [Kharghar](https://actrec.gov.in/governing-council) · [Salt Lake](https://www.wbmsc.gov.in/contact_us.php) · [Assam divisions](https://gad.assam.gov.in/about-us/divisions-0)

## Priority original schedules

The closing times below are IST. Each quantity comes from a purchased line and its consignee schedule. Geography identifies the printed delivery destination. Establishing an ultimate installation hospital requires a separate published allocation when the consignee is a central store or procurement office.

| Official bid | Purchased equipment and consignee | Published closing |
| --- | --- | --- |
| GEM/2026/B/8031498 | Five ICU ventilators with proportional assist ventilation. The item and consignee heading are on page 5. The first page 6 table allocates all five to the Institute of Medical Sciences, Banaras Hindu University, PIN 221005, in 180 days. The other five schedules cover annual maintenance. The supplier BOQ independently records five devices on row 2. [GeM original](https://bidplus.gem.gov.in/showbidDocument/9886933) · [BOQ](https://mkp.gem.gov.in/uploaded_documents/51/16/877/OrderItem/BoqLineItemsDocument/2026/9/12/boq_item_sample_file_ventilator_2026-09-12-14-41-06_c359dda99901c5859b8cf8428f8a40fb.csv) | 2 Dec, 17:00 |
| GEM/2026/B/8062874 | One high-frequency oscillatory neonatal ventilator. Page 5 and the first page 6 row link the device to the same BHU institute for delivery in 180 days. The BOQ records one device on row 2. Both BHU notices deliver to Varanasi, Uttar Pradesh. [GeM original](https://bidplus.gem.gov.in/showbidDocument/9923176) · [BOQ](https://mkp.gem.gov.in/uploaded_documents/51/16/877/OrderItem/BoqLineItemsDocument/2026/9/21/boq_item_sample_file_hfv_2026-09-21-14-13-45_d3d8c51cd4414597c3d5b712c4d3291f.csv) · [District directory](https://varanasi.nic.in/public-utility-category/universities/) · [BHU institute letterhead](https://www.bhu.ac.in/Images/files/MANUAL-4%20%282025-2026%29.pdf) | 2 Dec, 17:00 |
| GEM/2026/B/8264958 | One cardiac monitor with biphasic defibrillator. The page 7 schedule overview, the dedicated page 8 row and BOQ row 3 agree on the defibrillator. The delivery row names Pt. J.N.M. Medical College, Jail Road, Raipur 492001, Chhattisgarh, in 60 days. Page 7 wraps the quantity header after “Quan”. The original has 11 actual consignee allocations. [GeM original](https://bidplus.gem.gov.in/showbidDocument/10155331) · [Raipur district PIN table](https://raipur.gov.in/en/std-code-and-zip-code-2/) | 7 Dec, 15:00 |
| GEM/2026/B/8293851 | The 95-line BOQ and 95 consignee rows include nine target units across eight lines, detailed below. Each ships to the District Health and Family Welfare Office, Ek Minar Road, Raichur 584101, Karnataka, in 45 days. [GeM original](https://bidplus.gem.gov.in/showbidDocument/10188805) · [Original BOQ](https://mkp.gem.gov.in/uploaded_documents/51/16/877/OrderItem/BoqLineItemsDocument/2026/11/19/boq_2026-11-19-13-48-58_f646687e6e0a89982097c6a324646da9.csv) · [District PIN table](https://raichur.nic.in/en/std-pin-codes/) | 4 Dec, 19:00 |
| GEM/2026/B/8090611 | The Gujarat Medical Services Corporation printed 547 low-end monitors and two high-end monitor sections totalling 401. The 82 rows on pages 7–20 allocate 513 low-end and all 401 high-end units. The remaining **34 low-end units have no reconciled allocation**. The printed Gujarat destinations and the buyer's state cannot establish those 34 destinations. [GeM original](https://bidplus.gem.gov.in/showbidDocument/9954929) | 2 Dec, 16:00 |

### Raichur item allocation

| BOQ item number | Purchased equipment | Units | Original consignee page |
| --- | --- | ---: | ---: |
| 11 | Defibrillator, printed “Defibrilator”. The linked technical specification names item 11 as a defibrillator on page 4. | 1 | 10 |
| 13 | Portable ventilator | 1 | 11 |
| 14 | Infusion pump | 1 | 11 |
| 22 | Multipara monitor | 1 | 15 |
| 54 | Multipara monitor with stand | 1 | 31 |
| 69 | Multipara monitor with stand, printed “Mulitpara Monitor with Stand” | 1 | 39 |
| 77 | Multipara monitor with stand | 1 | 43 |
| 79 | Infusion pump | 2 | 44 |

The heading for BOQ item 11 begins on page 9, the ventilator heading begins on page 10, and the headings for BOQ items 69, 77 and 79 begin on pages 38, 42 and 43. The schedule keeps the original BOQ sequence through the page breaks. The resulting totals are one defibrillator, one ventilator, three infusion pumps and four patient monitors. The complete package also includes unrelated supplies. [GeM original](https://bidplus.gem.gov.in/showbidDocument/10188805) · [Buyer BOQ](https://mkp.gem.gov.in/uploaded_documents/51/16/877/OrderItem/BoqLineItemsDocument/2026/11/19/boq_2026-11-19-13-48-58_f646687e6e0a89982097c6a324646da9.csv)

### AIIMS Vijaypur

GEM/2026/B/8249367 already had target-region delivery at baseline. The original, SHA-256 `7409712958764275e2bdd9d69dc49ff5a03f65a0c72f4a63781498c66389cc78`, identifies AIIMS as buyer and Jammu as its office. The page 6 schedule allocates **21 integrated ICU monitoring and charting sets** to Shagun Ganotra at AIIMS Vijaypur, PIN 181134, Samba district, Jammu and Kashmir, in 90 days. Page 7 allocates a separate three centralized monitoring stations in 90 days. The original is dated 13 November 2026 and prints a closing of 11 December at 18:00 and bid opening of 12 December at 18:00. Page 1 gives no separate bid submission start. [GeM original](https://bidplus.gem.gov.in/showbidDocument/10137208) · [Official campus address](https://www.aiimsjammu.edu.in/address-2/) · [Samba and PIN corroboration](https://www.aiimsjammu.edu.in/wp-content/uploads/2026/11/GeM-Bidding-10094986.pdf)

The two page 6 specification links return the same four-page PDF, SHA-256 `68101fedcf5bafd6a58738875df50d264b54378be0d176e1623faae1088fb94e`. The rendered first page identifies a high-end multiparameter monitor with a transport module. Clause 1 describes the physical patient monitor and clause 4 lists the vital signs it must measure. This corroborates 21 target monitor sets. The three central stations have their own purchased line. [Specification linked to the monitoring sets](https://mkp.gem.gov.in/catalog_data/catalog_support_document/buyer_documents/6406566/54/78/703/CatalogAttrs/SpecificationDocument/2026/11/5/specs_2026-11-05-15-54-06_a7a0185e693fab97b265750436488b8b.pdf) · [Specification linked to the central stations](https://mkp.gem.gov.in/catalog_data/catalog_support_document/buyer_documents/6406566/54/78/703/CatalogAttrs/SpecificationDocument/2026/11/5/specs_2026-11-05-15-57-42_1a6b043adf18382988526b97b48da730.pdf)

## Other future closings in the unknown-geography cohort

| Bid | Finding in its retained original or directly linked specification |
| --- | --- |
| GEM/2026/B/8228893 | Page 4 orders two anaesthesia workstations with multipara monitor and anaesthetic gas monitor. Page 5 allocates the two workstations to South Eastern Railway at 11 Garden Reach Road, Kolkata 700043, West Bengal. The package supports no separate count of standalone monitors. [GeM original](https://bidplus.gem.gov.in/showbidDocument/10114017) · [Railway stores address](https://ser.indianrailways.gov.in/ministry/our-department/preview/421) |
| GEM/2026/B/8263099 | Pages 3–4 order two automated external defibrillators for Puran Pandit at NTPC Stores, Barh, Patna 803213, Bihar, in 30 days. Page 1 of the directly linked specification requires a biphasic AED. [GeM original](https://bidplus.gem.gov.in/showbidDocument/10153241) · [Buyer specification](https://mkp.gem.gov.in/catalog_data/catalog_support_document/buyer_documents/3797668/54/78/703/CatalogAttrs/SpecificationDocument/2026/11/11/aed_specification_2026-11-11-12-59-40_61a4d0f3846eb36ad392f6c46c0bb560.pdf) · [NTPC address](https://ntpctender.ntpc.co.in/NITDetails/NITs/2099) |
| GEM/2026/B/8273919 | Page 4 describes a lump-sum service contract to supply medical equipment for Kalyan Hospital Arki, Khunti. Page 5 identifies the district collectorate, PIN 835210, Jharkhand, as the reporting address. An equipment list is needed to establish any target units. [GeM original](https://bidplus.gem.gov.in/showbidDocument/10165532) · [District collectorate](https://khunti.nic.in/service/revenue/) |
| GEM/2026/B/8290374 | Page 5 allocates one dual syringe pump to ONGC Chandkheda 380005, Gujarat. The directly linked specification, page 1, describes a high-pressure pump used to inject fluids into laboratory displacement and pressure-volume-temperature instruments. Its intended use excludes it from clinical infusion pumps. [GeM original](https://bidplus.gem.gov.in/showbidDocument/10184763) · [Buyer specification](https://mkp.gem.gov.in/catalog_data/catalog_support_document/buyer_documents/1831698/54/78/703/CatalogAttrs/SpecificationDocument/2026/11/18/specifications_2026-11-18-15-40-28_e7aecfe59b6f823eda8c41e60634caf1.pdf) · [ONGC address](https://ongcindia.com/en/web/eng/about-ongc/contact-us-1) |
| GEM/2026/B/8294053 | Pages 6–7 allocate colour Doppler systems, mammography equipment and a CR viewer to HLL at Thiruvananthapuram 695012 and Ernakulam 683556, Kerala. All three purchased lines fall outside the five target families. [HLL official original](https://www.lifecarehll.com/file/download/reference/8c2290e2857508c014bfd88baaaefbbchYSLgH8) · [HLL locations](https://www.lifecarehll.com/contact) |
| GEM/2026/B/8306528 | Pages 5–7 allocate X-ray film, ventilator flow and oxygen sensors, and dental supplies to the Civil Surgeon Store at Barwani 451551, Madhya Pradesh. The acquired ventilator components are sensors. [GeM original](https://bidplus.gem.gov.in/showbidDocument/10203663) · [District PIN table](https://barwani.nic.in/en/std-pin-codes/) |
| HLL/PSD/2026-27/TENDER/110 & GEM/2026/8300546 | Pages 7–9 allocate a biochemistry analyser, haematology analyser, digital microscope, dental X-ray and 12-channel ECG machine to HLL Bhavan, Thiruvananthapuram 695012. The snapshot had a future closing with unknown legal status. [HLL official original](https://www.lifecarehll.com/file/download/reference/c51c69da77c98612490b49ed6d146a80hYSLgng) · [HLL locations](https://www.lifecarehll.com/contact) |

## Historical regional deliveries

| Bid | Equipment, destination and evidence |
| --- | --- |
| GEM/2026/B/8205981 | Eight neonatal multipara monitors to Government Medical College and Associated Hospital, Kantbagh, Baramulla 193103, page 6. The Medical Counselling Committee's associated-hospital profile gives the printed PIN. The college lists the main campus at 193101. The closing was 14 November. [GeM original](https://bidplus.gem.gov.in/showbidDocument/10087502) · [MCC hospital profile](https://mcc.admissions.nic.in/Applicant/Handler/ViewInstituteProfileDetailsDynamic.ashx?InstituteId=700761&boardId=140012621) · [College directory](https://www.gmcbaramulla.ac.in/nmcinfo) |
| GEM/2026/B/8244284 | One C-arm fluoroscope to the Community Health Centre, Ramgarh 181141, Samba, page 5. The closing was 25 November. [GeM original](https://bidplus.gem.gov.in/showbidDocument/10131486) · [Samba health department](https://samba.gov.in/health-dept/) · [District PIN](https://samba.gov.in/public-utility-category/tehsil/) |
| GEM/2026/B/8278925 | One multipara patient monitor to Baramulla, page 6. The address masks the premises but prints the district. The closing was 26 November. [GeM original](https://bidplus.gem.gov.in/showbidDocument/10171615) · [District authority](https://baramulla.nic.in/) |
| JKMSCL/Criticalcare/2025-26/New/02 | Page 63 lists 200 multi-channel patient monitors. Page 89 specifies the final destination as the Regional Drug Warehouse in Bemina, Srinagar 190018. Page 92 confirms the warehouse delivery. The closing was 27 May. [JKMSCL original](https://www.jkmsclbusiness.com/pdf/monitor.pdf) |
| JKMSCL/Criticalcare/2025-26/New/03 | Page 63 lists 300 infusion pumps. Pages 89 and 92 specify the same Bemina warehouse. The closing was 27 May. [JKMSCL original](https://www.jkmsclbusiness.com/pdf/infsbd.pdf) |
| JKMSCL/Criticalcare/2025-26/New/06 | Page 63 lists 100 adult and paediatric ventilators. Pages 91 and 94 specify the same Bemina warehouse. The closing was 27 May. [JKMSCL original](https://www.jkmsclbusiness.com/pdf/vansbd.pdf) |

The fourth JKMSCL original, NIT/JKMSCL/M&E/2026/689, is a rate contract. Page 7 guarantees no minimum quantity and page 51 refers to installation at an end-user site. The reviewed clauses leave both a named receiving site and a called-off quantity unresolved. Its closing was 5 June. [JKMSCL rate contract](https://www.jkmsclbusiness.com/pdf/sbd24042026.pdf)

The three historical GeM originals GEM/2026/B/7914955, /7938670 and /7942368 explicitly direct delivery to AIIMS Raipur departments in their page 2 delivery terms. They name Trauma and Emergency, CCU and Surgical Gastroenterology, and Pulmonary Medicine respectively. All three closed in September or October. The hospital confirms its Chhattisgarh location. [Trauma and Emergency](https://bidplus.gem.gov.in/showbidDocument/9752974) · [CCU and Surgical Gastroenterology](https://bidplus.gem.gov.in/showbidDocument/9780161) · [Pulmonary Medicine](https://bidplus-global.gem.gov.in/showbidDocument/9784325/AugQ326/3) · [AIIMS Raipur address](https://www.aiimsraipur.edu.in/user/contact.php)

The Rishikesh institution-published original in this cohort specifies 109 syringe pumps for Kichha, Uttarakhand. The matching GeM record represents the same procurement. The case-specific amendment review records its supporting documents and legal chronology. [Institutional original](https://aiimsrishikesh.edu.in/images/upload_documents/GeM-Bidding-9856752%20%281%29.pdf) · [Amendment review](phase7-evidence-resolution.md)
