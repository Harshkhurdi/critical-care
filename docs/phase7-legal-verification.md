# Phase 7 legal evidence checks

The checks below used anonymous, publicly offered search controls on 29 November 2026, India Standard Time. Each result identified a single exact issuer reference. The application records the source location, response SHA-256 and wording for each supported field.

## Global Tender Enquiry

At 10:55 IST the GTE portal returned one ongoing result for **GEM/2026/B/7942368**. Its card identifies a global tender and links to document 9784325, the same original held locally. The portal displayed a start of 24 September at 11:18 IST and an end of **3 December at 15:00 IST**. The site formats the UTC components of its response as the displayed Indian clock time. A second time-zone conversion would add 5 hours 30 minutes in error. [GTE public search](https://bidplus-global.gem.gov.in/) · [GTE original](https://bidplus-global.gem.gov.in/showbidDocument/9784325/AugQ326/3)

The original carries 21 October at 19:00 IST on page 1. It describes a flat-panel mobile C-arm and fluoroscopy system. Page 2 directs the supplier to deliver specifically to the Department of Pulmonary Medicine, AIIMS Raipur, within 120 days of the purchase order. The search result listed one unit. This delivery site is in Chhattisgarh. The dated search observation and the original have separate meanings and provenance. [GTE original](https://bidplus-global.gem.gov.in/showbidDocument/9784325/AugQ326/3)

| GTE check | Observed result |
| --- | --- |
| First ongoing page | 27 results reported across the listing. The first row was GEM/2026/B/8257085. Response SHA-256 `582fcaf4ea4361f9db40fbd6779fee568fba81b195a00f09925a427264860229`. |
| Exact ongoing control, GEM/2026/B/8257085 | One matching result. Response SHA-256 `366dfb4705b273441a45bea036213b22cf9107561d2b50f348b14f58af2a5c27`. |
| Exact ongoing target, GEM/2026/B/7942368 | One matching global result. Response SHA-256 `b274f0d311be76edeb45da9922b0e3558782573cb69f14f080d830652a3a50c1`. Protected original SHA-256 `a1337d9dae770b7120d8f6f1d61c307ef0e8601e3163b0a388e3ab81c000140a`. |
| Separate exact Bid Status lookup for the target | The official response reported no data, SHA-256 `f6446b57d60205f9b66c37cf217e5ff87f26cb123be770f3b0d08b545faf4e09`. The form offers technical evaluation, financial evaluation and award filters. |
| Corrigenda, cancellation, withdrawal and replacement | The checked GTE page displayed a generic corrigendum disclaimer. Its public result rendering offered no tender-specific amendment, cancellation or withdrawal action. The dated cause of the October–December change, its effect on technical terms or quantities, and any later notices remain unverified. |

The GTE exact lookup uses the published form submission at `https://bidplus-global.gem.gov.in/all-bids-data`. It accepts only an unambiguous global bid and the published quarter-specific original route. Its observations cannot clear an amendment review or promote a GTE-only record. The original submission window, ongoing search result, and independently established legal status remain separately attributable. [GTE public search](https://bidplus-global.gem.gov.in/)

## Reverse auctions

At 10:55–10:58 IST GeM returned one exact Bid/RA Status result per auction. Each card named the same parent as the protected auction cover. Both cards displayed **Financial Evaluation**. Their individual result pages displayed **RA Status “Active”**, the later end times below and a table of financially qualified sellers. Those labels establish what the portal displayed. Effective live participation, completed-auction status and a procurement award remain unconfirmed. [GeM public search](https://bidplus.gem.gov.in/all-bids)

| Auction and parent | Cover schedule, IST | Official result, IST | Evidence |
| --- | --- | --- | --- |
| GEM/2026/R/775309 → GEM/2026/B/7966330 | 24 Nov 11:00 to 25 Nov 11:00 | Start 24 Nov 11:00:00, end 25 Nov 12:19:43 | [Auction cover](https://bidplus.gem.gov.in/showradocumentPdf/10202852) · [RA result](https://bidplus.gem.gov.in/bidding/bid/getBidResultView/10202852) · [Parent bid](https://bidplus.gem.gov.in/showbidDocument/9812144) |
| GEM/2026/R/775808 → GEM/2026/B/7991814 | 24 Nov 17:00 to 25 Nov 17:00 | Start 24 Nov 17:00:00, end 25 Nov 18:40:42 | [Auction cover](https://bidplus.gem.gov.in/showradocumentPdf/10206177) · [RA result](https://bidplus.gem.gov.in/bidding/bid/getBidResultView/10206177) · [Parent bid](https://bidplus.gem.gov.in/showbidDocument/9841503) |

Both covers state that late participation can automatically extend the auction, with no cap on successive extensions. The initial schedule, exact later result clocks, status wording and evaluation stage have distinct evidence fields. The checks require the expected result panel, auction number, hyperlink to the exact original and clocks agreeing with the corresponding public card. Both procurement records stay outside ordinary open-tender counts. [First RA result](https://bidplus.gem.gov.in/bidding/bid/getBidResultView/10202852) · [Second RA result](https://bidplus.gem.gov.in/bidding/bid/getBidResultView/10206177)

Both parent bids state the highest-priced-bidder elimination rule on page 2. The full conditions are on page 5 of GEM/2026/B/7966330 and page 4 of GEM/2026/B/7991814. Participation is limited to technically qualified bidders from the original bid. The highest-priced bidder can participate under five specified exceptions involving only two or three qualified bidders, allocation among multiple suppliers, a sole remaining OEM, MSE price preference or Make in India price preference. These are the original published participation conditions. Neither the rule nor the public ranking establishes an individual supplier's present eligibility. [First parent, pages 2 and 5](https://bidplus.gem.gov.in/showbidDocument/9812144) · [Second parent, pages 2 and 4](https://bidplus.gem.gov.in/showbidDocument/9841503)

| Evidence SHA-256 | GEM/2026/R/775309 | GEM/2026/R/775808 |
| --- | --- | --- |
| Auction cover | `e170fa777d6ffa34ac599c013ddf223abf559f6e6d3eb7e6e63b44b462e8830b` | `421f2663ec1739642b51588e181757072db47586914e7c4ebece2b08ad22f004` |
| Exact status-card response | `816913872a142f6fb036b1797cf5f2e3b941f969b1dad6e65a1400319b8e0ddd` | `ea091a7142ae95a3f1b7d4f5a7ee6efa9af12d4f928db230b421f45898b8352e` |
| RA result page | `db49ad3b6df7e751c357c3c0b66b317f202a1c3fe38440a5116e58a7a9492f93` | `2e0f4e6e57e8e465e86a05860d72f80c43c50b2012b33ed07ad2742f7683f72e` |
| Original parent bid | `503b80908370c1d54c5e321ed8d96ae233fdb8679bcb3e3b14cef4c71fdba2dd` | `4cbea9c3dd0e5f1a0bd9874815b9ef9a7a1503100564e85b98c39b38fef7c9bd` |

## Cancellation and possible replacement

SKIMS Soura published article 10719 on **31 August 2026 at 14:49** for its cancelled mid-end ventilator bid of 23 June. The article prints the identifier as `GEM/B/2026/7610104`. Its earlier pre-bid publication prints `GEM/2026/B/7610104` with the same bid date and numeric identity. The GeM Cancelled Bids/RA filter independently returned the exact original as **Bid Cancelled** on 29 November at 10:55 IST. GeM linked original document 9407843. The institution's cancellation attachment is under a robots-excluded path. Its contents and any unlinked successor remain unverified. [SKIMS cancellation notice](https://skims.ac.in/index.php/tenders/51-materials-management-imports/10719-cancellation-notice-for-gem-bid-no-gemb20267610104-dated-23062026-for-procurement-of-mid-end-ventilators-at-skims-soura-srinagar.html) · [SKIMS pre-bid notice](https://skims.ac.in/index.php/tenders/51-materials-management-imports/10593-pre-bid-meeting-reference-gem-bid-vide-no-gem2026b7610104-dated-23062026.html) · [GeM public search](https://bidplus.gem.gov.in/all-bids) · [Original GeM bid](https://bidplus.gem.gov.in/showbidDocument/9407843)

SKIMS article SHA-256 is `ebd2935fb84cc31a16337a19e38da773de642f550f4f421dba33d97c7b117bff`. The exact GeM cancellation response is `6f240b39a080926b22cef6bdd51ee659b22d219a148a0bfdfcc829fc967ffb32`. The cancellation lookup records the exact original and card wording. Establishing a replacement still requires an official reference connecting the original and replacement IDs and their publication chronology. Similar equipment descriptions and an absent ongoing search do not establish that relationship. [GeM public search](https://bidplus.gem.gov.in/all-bids)

A separate saved notice illustrates the opposite evidentiary gap. Chhattisgarh Medical Services Corporation's 44-page additional terms for **GEM/2026/B/8172525** identify the infusion-pump procurement as a second call on page 1. The retained attachment, SHA-256 `95a4661973c6e5841171b24e7583cdd187a79c935c9f52ed2161f53c855d8e41`, supplies no exact predecessor bid number. The corporation publishes the same successor GeM bid with syringe and volumetric infusion pumps. The predecessor remains unlinked. [Institution-published GeM bid](https://www.cgmsc.gov.in/cgmscl/Upload/GeM-Bidding-10048370202610000001.pdf) · [Official second-call terms](https://fulfilment.gem.gov.in/contract/slafds?fileDownloadPath=SLA_UPLOAD_PATH/2026/Oct/GEM_2026_B_8172525/CLM0010/Infusionfi_10d10a29-28a4-4cdd-8cf81792151705132_eqpbme02@cgmsc.pdf)
