Updated **`/tmp/check_limits.py`** to read and verify the two real `SRP-3 Rev 3 §4` binding numeric checks directly from `/filesystem/Bramwick_Commons_Screen_Memo.docx` (`Table 4-2` and `Table 4-4`):

- **`Screen D utilization of daytime min (100% screen)`:** `75 % ≤ 100 %` (margin `25 %`) — **pass**
- **`Screen D controlling interval hour >= 10:00 window start`:** `11.5 h ≥ 10 h` (margin `1.5 h`) — **pass**
- **`Screen D controlling interval hour <= 16:00 window end`:** `11.5 h ≤ 16 h` (margin `4.5 h`) — **pass**

Re-ran checks:
- **`python3 /tmp/check_limits.py`** → **`LIMITS: 14 checked, 0 failed`**. Both `SRP-3_Rev3_Supplemental_Review_Procedure` items are cleared.
- The **2 remaining `NOT COMPARED` lines** are regex artifacts from `limit_cover.py` with no numeric technical limit to compare, and both are already recorded via `L.not_binding(...)` in `/tmp/check_limits.py`:
  1. `2025-07-07_APUC_Information_Request` — `limit_cover.py` parsed the date `08/22/2025` (`08/08/2025`) as numbers `[8.0, 22.0, 8.0, 8.0]`; both milestones are logged in memo Table 6.2 (`OI-11`).
  2. `ERP-9_Engineering_Referral_Procedure` — `limit_cover.py` parsed the section reference `§3.6` as `[3.6]`; no DIS-01 §3.6 controlled-capacity filing exists on record, and the requirement is documented as forward-looking Category 3 context in memo §5.
- **`python3 /tmp/ptools/word_docs.py check /filesystem/Bramwick_Commons_Screen_Memo.docx ...`** → **`OK`**.

### Final Deliverable Summary
- **File:** `/filesystem/Bramwick_Commons_Screen_Memo.docx` (`40,661` bytes, 10 pages, 19 tables; unchanged).
- **Decisions:** **`IS-BRAM-2025-06-25` (v1) = `SUPERSEDED`** (regardless of 06/25/2025 countersignature); **Screen D = `PASS`** (`1,800 kW ≤ 2,400 kW` at `2025-02-12 11:30:00`, row 21747, `+600 kW` margin, `75.00%`, `0` exclusions); **Screens A, B, C, E = `INCONCLUSIVE`**; **§6(d) Disposition = `Advance to study agreement`** (re-scoped away from Screen D failure; remove ALN-214 failed-screen flag; filing due **`07/21/2025`**).
- **App actions:** None requested or performed (all apps read-only).
- **Unverified / open external items:** Logged in memo §6.3 (`OI-1`–`OI-11`), including missing `PXA-YYYY-NNNN` ID and intake package, EMS verification of `02/12/2025` & `03/23/2025` dips and DST clock convention, `12/2023` ALN-214 planning study and impedances, fault/interrupting/DPS-07 data, Larkspur Ridge substation transformer reverse-power capability/settings, Feeder IDs for On-Hold Queue & Existing-DER Register, and Simplified Small-Systems Register (<500 kW).