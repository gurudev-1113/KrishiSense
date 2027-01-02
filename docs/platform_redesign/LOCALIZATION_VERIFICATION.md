# KrishiSense — Localization Verification (English & Kannada)

- **Central Dictionary:** `static/js/lang-toggle.js` provides unified `en` and `kn` translations across:
  - Auth & Navigation (`nav.*`, `auth.*`, `app.*`)
  - Global Roles & Workspaces (`role.*`, `op.*`, `adm.*`, `opws.*`, `train.*`, `ai.*`, `redesign.*`)
  - AgriStore Inventory, Withdrawals, Billing & Payments (`inv.*`, `wd.*`, `bill.*`, `pay.*`)
- **Persistence:** `localStorage` (`krishisense_lang`) persists selected language across page navigation and reloads.
- **Verification:** `test_agristore_day4_withdrawals.py::test_03_admin_access_and_bilingual_ui` and `test_role_based_architecture.py::test_05_unauthenticated_protection_and_kannada_keys` pass.
