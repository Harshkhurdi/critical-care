# Review of the two remaining OCR files

On 30 November 2026, the local attachment inventory had two files marked `ocr_required`. Both protected originals matched their stored SHA-256. This review read the originals and saved checkpoints locally. The results below come from a read-only replay of `attachment-pdf-ocr-2` with PyMuPDF and local Tesseract English data. The inspected pages use English.

## GEM/2026/B/8234844

The saved buyer terms have SHA-256 `874e59bdc7ad7848fdfed6e3e548dd746a0b0786d1fa73984841bdf348b74d3e`. Pages 1–5 had no text layer and each contained a full-page image. The previous parser skipped all five because their PDF dimensions put the bounded render below 100 PDF DPI. The new parser bounds the render to four million pixels and sets the raster DPI separately for Tesseract. [GeM parent notice](https://bidplus.gem.gov.in/showbidDocument/10120886)

| Page | OCR characters | Content checked against the scan |
| --- | ---: | --- |
| 1 | 4,244 | Multipara monitor specification for a multiparameter bedside patient monitor, with a table of required features. |
| 2 | 3,250 | Technical requirements for QT analysis, pacemaker detection, respiration, pulse oximetry, blood pressure, temperature and trend storage. |
| 3 | 2,562 | Clinical calculations, analysis features and data interfaces. |
| 4 | 3,476 | PC review, central monitoring, networking, power and the five-parameter configuration. |
| 5 | 3,821 | Feature summary and suggested tender wording. |

All five pages yielded review text in a single 4.96 second local run. The source scans are the reference for exact table cells and signatures. The specification pages establish the type of equipment and its required features, with no purchase quantity, delivery location or amendment stated. The replay kept the existing item and tender fields intact.

## GEM/2026/B/8015198

The saved buyer terms have SHA-256 `d4aa34228139d6594c93e765b684758f277bd1eec108b897b03437170bbc0925`. Page 4 was the only unfinished page. It has no selectable text and consists of one full-page image and two tiny overlays, with PDF rotation set to 90 degrees. The original render shows mostly white paper, scanner-edge marks and sparse specks. Pages 1–3 and 5–10 reused their existing successful checkpoints. [AIIMS Rishikesh parent notice](https://aiimsrishikesh.edu.in/images/upload_documents/24361.pdf)

The previous English full-page and sectioned OCR yielded zero characters on page 4. The replay skipped those same settings and tried a cropped grayscale render with contrast enhancement. It also returned zero characters. Dark pixels made up about 0.0053% of the enhanced page interior. Stronger contrast and rotation probes exposed specks and isolated artifacts without a readable line. Page 4 remains flagged `near_blank_scan_no_readable_text` for manual review against a clearer official copy or confirmation from the source that the page is blank.
