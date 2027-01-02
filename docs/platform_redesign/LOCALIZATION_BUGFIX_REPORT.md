# Global Bilingual Localization Bugfix Report (English / Kannada)

## Root Causes Identified
1. **Segmented Language Buttons Ignored (`static/js/lang-toggle.js`):** `wireButtons()` and `applyLang()` only queried `.lang-btn`, ignoring `.lang-seg button[data-lang]` used across Operator, Billing, Cash Collection, and Warehouse templates.
2. **Missing Script Includes:** `agristore_admin_dev.html`, `agristore_inventory.html`, `admin_ai.html`, and `admin_monitoring.html` did not load `lang-toggle.js`.
3. **Hardcoded Dynamic JS Strings:** Dynamic payment, charge, refund, and receipt tables in `agristore_farmer.html` used hardcoded English strings instead of centralized dictionary lookups, and did not re-render on `krishisense:langchange`.
4. **Kannada Font Fallback:** `.ks-platform` / `html[lang="kn"]` lacked explicit `'Noto Sans Kannada'` / `'Tunga'` font fallback.

## Fixes Applied
- Updated `static/js/lang-toggle.js` to wire both `.lang-btn` and `.lang-seg button[data-lang]`, expose `window.ksT(key, fallback)` + `window.ksLang()`, and add Kannada/English translations for all `pay.*`, `status.*`, `video.*`, `wd.printReceipt`, and `common.*` keys.
- Loaded `lang-toggle.js?v=20270102_1` in `agristore_admin_dev.html`, `agristore_inventory.html`, `admin_ai.html`, `admin_monitoring.html`, and updated `agristore_farmer.html` to re-render dynamic tables on `krishisense:langchange`.
- Added `'Noto Sans Kannada', 'Tunga'` font fallback in `static/css/krishisense-platform.css`.
- Preserved `templates/landing.html` and `templates/login.html` starting role-selection UI unchanged.
