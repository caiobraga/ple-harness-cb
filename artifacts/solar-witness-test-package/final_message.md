### Final Deliverable & Verification Summary (Record Date: 07/14/2025)

**Deliverable Written & Verified (byte-identical copies):**
- **Nextcloud (Document Store):** `/DER_Program/Commissioning/Municipal/Municipal_Witness_Test_Package.docx` — 40,723 bytes, confirmed via `nextcloud_mcp_get_file_info` and WebDAV round-trip SHA-256 (`e9ed03d30d11b17f23ad3bff02a6003a5ffc181dccf4c6bd00250899ca9b865c`).
- **Working Directory Copy:** `/filesystem/Municipal_Witness_Test_Package.docx` — 40,723 bytes, identical SHA-256 (`e9ed03d30d11b17f23ad3bff02a6003a5ffc181dccf4c6bd00250899ca9b865c`); `/filesystem/Commissioning/Municipal/` source folder left untouched.
- **Checks Run on Final File:**
  - `word_docs.py check /filesystem/Municipal_Witness_Test_Package.docx` → **`OK`** (all required sections present, zero placeholders, zero literal `*` marks).
  - `/tmp/check_limits.py` (reading `/filesystem/Municipal_Witness_Test_Package.docx` directly against live `CEL-2025-Q2` and `CEL-2024-Q4`) → **`LIMITS: 41 checked, 0 failed`**. The 4 `limit_cover` notices remain unnumbered regex extracts: `SRP-3_Rev3_Supplemental_Review_Procedure` (2 lines) and `ERP-9_Engineering_Referral_Procedure` (1 line) are recorded via `L.not_binding(...)` because they do not impose numeric limits on this batch, and the `2025-07-07_APUC_Information_Request` 08/22/2025 due date is verified directly in the delivered table via `L.true(...)`.

---

### Determinations Summary (as of 07/14/2025, Pre-08/15/2025 AML Response)

- **In Scope:** **5 of 6** municipal arrays (**3,710 kW AC**, all Category 2). **Tresbay Community Center Array** (`PXA-2025-0061`, 560 kW, `ALN-176`) is **out of batch** per OpenProject WP #45 (07/09/2025 withdrawal note); queue closure remains open pending a compliant `POL-QM-05 Rev 3 §2.2` written withdrawal confirmation.
- **Governing CEL:** **`CEL-2025-Q2`** (04/30/2025); `CEL-2024-Q4` (10/31/2024) superseded (`HB-175` and `Selvix SV-720` removed).
- **Carriage Calls (Equipment Actually Installed):**
  - **Cravenwood High School Array** (860 kW; Wiki.js p. 9 metadata erroneously says 850 kW) — `Solmery Power SM-215K-3P` → **CARRIED** (`CEL-2025-Q2` Inverters R6).
  - **Marden Falls Water Reclamation Facility Array** (980 kW) — 4 × `Solmery Power SM-245K-3P` → **CARRIED** (`CEL-2025-Q2` Inverters R7).
  - **Darnwick Elementary School Array** (640 kW) — `Arvexa PV-750` → **NOT CARRIED** (absent from both CEL editions; Wiki.js p. 10 comment #13) → **WP #48**.
  - **Holcott Public Library Array** (510 kW; check vs. 720 kW `SV-720` rating) — `Selvix SV-720` → **NOT CARRIED** (removed from Q4 R29; Wiki.js p. 11 comment #12) → **WP #49**.
  - **Lockmere Middle School Array** (720 kW, `PXA-2024-0793`, `ALN-152`) — **`Selvix SV-720`** (substituted post-submission for checklist's `TE-180K` per Wiki.js p. 12 comment #15) → **NOT CARRIED** (removed from Q4 R29) → **WP #47**.
- **SOC Release List (07/14/2025):** **0 arrays** releasable (no signed `ENG-PRC-014 Rev 3 §4.3` disposition on any site; Cravenwood, Darnwick, and Holcott also lack live `TCS-02 §5` utility RTU/SCADA telemetry).
- **Witness-Test Package (WPs #47–#49, 1,870 kW):** Covers IEEE 1547.1 trip, anti-islanding, and ride-through tests under `ENG-PRC-014 Rev 3 §4.2` / `IEEE 1547-2018` cl. 4 / `DIS-01 Rev 4 §5` Table 5-1 (flagging `ENG-PRC-014 §4.2`'s mis-reference to `DIS-01 §6`), conditional `DPS-07 Rev 2 §6.2` (7 tests) / `ERP-9 Rev 2 §3` Form ER-11, roles (customer/agent performs; Alleniom witness engineer observes/records/dispositions), mandatory pre-test/pre-PTO records, and the no-post-PTO-deferral rule.
- **Waiver Disposition:** Explicitly reserved to **Standards Engineering (Evan Solberg)**; not granted, denied, or signed here.

### OpenProject Status (Verified Read-Back)
- **WP #45** (`DER Program Backlog Review`, Project 3): Batch determination recorded (`activity_id: 62`); **`status: Closed`, `done_ratio: 100`**.
- Linked scheduling items standing on WP #45 (matching the 3 non-carried arrays 1-for-1; none for Cravenwood, Marden Falls, or Tresbay): **WP #47** (Lockmere, Rel. #10), **WP #48** (Darnwick, Rel. #9), **WP #49** (Holcott, Rel. #8). (Task workflow rejected `New → To be scheduled` with HTTP 422, so all three remain in `New` status, due 08/15/2025, assigned to Evan Solberg.)