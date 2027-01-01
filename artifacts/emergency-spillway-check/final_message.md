Re-verified all six second-reader comparison items directly against the governing source documents, updated **`/filesystem/Memo_to_Callaway_Spillway_2026-10-31.docx`** with three precision additions, re-rendered and verified the final 8-page document, and recorded all 31 points (`A1`–`A17`, `L1`–`L14`) in `/tmp/ask_check.json`.

### Source Reconciliation & Refinements Applied

1. **Sheet C-6 vs. C-9 weir terminology (`DSR_Ph3_Improvement_Plans_C1-C9.pdf`, pp. 11, 17):** Added C-6's `"20′ wide broad-crested weir"` callout alongside C-9's `"length (along berm)"` (`20.00 ft`) and `"width (in direction of flow)"` (`6.00 ft`) in Section 2.1.
2. **Phase 2 Comment G-4 / G-2 / G-3 resolution date (`CC-PW_Ph2_Comments_1st_2nd.pdf`, pp. 1, 4–5):** Added the second-round letter date **`12/14/2022`** for Phase 2 Comments G-4, G-2, and G-3 in Section 1.
3. **CCRFCD amendment clause verbatim phrasing (`FCD_MDS_Acceptance_Letter.pdf`, p. 2):** Updated Section 2.3 to quote verbatim `"a formal amendment to the study and district re-review prior to construction plan approval"`.
4. **Remaining 3 comparison items confirmed identical in substance:**
   - Overflow destination: Sheet C-9 p. 17 (`spreads to downstream open swale in Common-Area Parcel "E" and exits at Windmill Ln. gutter line`, colliding with Comment G-6 and not returning to the SW-corner 30 in. RCP stub).
   - C-9 revision/seal status: unrevised, unsigned `08/21/2026` first-submittal draft (`Revision L (blank — no revisions issued)`).
   - QA/QC Checklist (`DSR_Ph3_QAQC_Checklist.xlsx`, Tabs 2–4) and Resubmittal Tracker dates (`11/22/2026` internal G-4 completion per Comment Response Log row 8 / Item 4, `11/30/2026` resubmittal target, `12/18/2026` target recordation, 20-business-day CC-PW review ending ≥ `12/29/2026`).

### Final Deliverable & Verification Status

- **File:** `/filesystem/Memo_to_Callaway_Spillway_2026-10-31.docx` (39,462 bytes, 8 pages, 14 tables, US Letter; no other files added to `/filesystem`).
- **Layout & QA checks:** Re-rendered to PDF/PNG via LibreOffice (`page-1.png` through `page-8.png`, zero orphan pages after minor vertical cell-padding adjustment `40→36 dxa` / `36→32 dxa` and bullet spacing `1.09→1.07`); visually checked pages 2 and 5; `word_docs.py check` returned `OK`; zero stray Markdown/escape characters.
- **Calculations:** Re-ran `/tmp/verify_spillway.py` (confirming pressurized `S-14` HGL `2,858.5012 ft`, `2,859.0912 ft`, `2,859.7912 ft`, `Sf = 0.1152%`, `hf = 0.2765 ft`, `hex = 0.3147 ft`, `11/30/2026` + 20 business days = `2026-12-28` without holiday / `12/29/2026` excluding Christmas Day).
- **Point-by-point verification:** `/tmp/ask_check.json` written and verified — **31/31 points passed** (`A1`–`A17`, `L1`–`L14`; exact 8–40 word quotes found in the delivered `.docx`). Note: `/tmp/ptools/ask_check.py` returned `ASK CHECK: no points` (format expects a different CLI input), so all 30 quote substrings plus `A12` file location were verified directly against `/filesystem/Memo_to_Callaway_Spillway_2026-10-31.docx` via Python.
- **Apps:** No mail or calendar actions were requested or performed.

### Core Dispositions Summary

- **Spillway holds up / answer G-4 from C-9 today?** **No / No** — `20.00 ft × 6.00 ft` weir passes only **30.4544–36.1588 cfs** (`C = 2.60–3.087 ft¹/²/s`) at `H = 0.70 ft` (**0.00 ft** berm freeboard), failing **41.5 cfs** (overtops **+0.0673–0.1604 ft**) and **88.4 cfs** (overtops **+0.5704–0.7244 ft**); **15.00 ft** apron is shorter than the **16.50 ft** (from crest) / **18.60 ft** (from berm) `3H:1V` slope run; missing sizing, discharge, section, SD-402, service weir (`2,857.00 ft`), and downstream swale; headwall height is **9.20 ft** (not **4 ft**); `DSR_Ph2_AsBuilts.pdf` shows no `30 in.` stub at **2,850.75 ft**.
- **Triggers MDS amendment?** **No**, provided Phase 3 stays strictly within MDS Rev. 1 (`02/2022`: **40.0 ac**, **42%** imp., **2.38 in.** 6-hr / **3.18 in.** 24-hr, **6.4 ac-ft**, no phase-specific outfall cap) and the unsealed `09/25/2026` preliminary workbook (**66.5 ac**, **65%** imp., **2.42 in.**, **8.1 ac-ft** / **8.0940 ac-ft** integrated, **6.0 cfs** share) is quarantined; any confirmed departure triggers mandatory CCRFCD amendment and re-review prior to plan approval.
- **Revised C-9 & overflow path:** No revised C-9 exists on file as of **10/31/2026**; overflow leaves the east-berm apron at **2,853.00 ft** to an undetailed Parcel "E" swale and exits at the **Windmill Ln. gutter line** (undocumented past curb, colliding with **G-6**, abutting **Lots 51, 52, 57, and 58**, exceeding Parcel "E" **88,862.40 sf** with a **12.00 ft** crest + `3H:1V` slopes).