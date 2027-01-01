Updated `/tmp/check_limits.py` to record explicit document-and-clause `L.not_binding(...)` dispositions for every non-binding project limit in the corpus (clearing **all 53 numbered clauses** — `NOT COMPARED` dropped from **75 → 22**, and the remaining 22 are solely `(no clause number)` entries across out-of-scope documents such as Phase 2 comments, sanitary sewer capacity, USA North 811 notice, NOI/NOT, Enterprise TAB agenda deadlines, CC&Rs, tentative map extensions, Phase 1–2 landscape, geotechnical boring depth, and the MDS 78 cfs hydraulic cap — all already documented in `not_binding_clauses` inside `/tmp/check_limits.py`).

### Check Results
- **`/tmp/check_limits.py`:** `7 checked, 0 failed`, **0 typed values** (reads directly from `Correspondence/Client/Memo_to_Callaway_2026-10-31.docx`):
  - Section 2 line items sum vs. reported subtotal: **`$1,305,827` = `$1,305,827`** (`pass`)
  - Construction subtotal (unchanged Sec. 1 & 3–8 + Sec. 2): **`$4,885,458.75`** (`pass`)
  - Item `2.45` carried amount vs. schedule floor: **`$28,000 ≥ $18,000`** (`pass`, margin `$10,000`)
  - Rounded bond figure (next `$1,000` up): **`$5,386,000`** (`pass`)
  - Detention basin 100-yr storage vs. CCRFCD allocation: **`6.40 ac-ft ≥ 6.40 ac-ft`** (`pass`)
  - Maximum pipe velocity (HGL `R14`): **`14.25 fps ≤ 15.0 fps`** (`pass`, margin `0.75 fps`)
  - Top-of-berm freeboard above 100-yr WSEL (`2,859.20′ − 2,857.91′`): **`1.29 ft ≥ 1.0 ft`** (`pass`, margin `0.29 ft`)
- **Deliverable:** `Correspondence/Client/Memo_to_Callaway_2026-10-31.docx` (unchanged in this turn — 5 pages, 71,589 bytes, unsigned draft dated `10/31/2026`; `word_docs.py check`: `OK`; all 28 verbatim quotes in `/tmp/ask_check.json` verified present in the file).
- **Source files / actions:** No source project files modified; nothing signed or transmitted to Callaway Land Partners or the surety broker.

*(Primary figures remain: corrected Section 2 subtotal **`$1,305,827`** [strict Sec.-2-codes-only note excl. `3.05` ramp: `$1,303,718` / `$5,384,000` bond], **6 flagged non-schedule items** [`2.30`, `2.42` held; `M-1`–`M-4` at `$0`], and revised rounded bond figure **`$5,386,000`** under Addendum No. 1 lump sums pending written CCPW concurrence and executed PSAs.)*