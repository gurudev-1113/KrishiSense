# KrishiSense — Unified Platform Architecture

## 1. Scoped Design System (`static/css/krishisense-platform.css`)
- All new redesign styles are scoped under `.ks-platform` and never loaded by `landing.html` or `login.html`, guaranteeing zero visual regression on the starting 3-role entry screen.

## 2. Central Module Registry & Future Extensibility
- `app.py::PLATFORM_FEATURES` registers modules centrally with `id`, `app`, `name`, `status`, `deps`, and `desc`.
- Future AI or AgriStore modules reuse the existing session authentication, RBAC guards, `lang-toggle.js` localization, and `PLATFORM_FEATURES` registry without creating separate auth systems.

## 3. Bilingual Localization (`static/js/lang-toggle.js`)
- Extended centralized English (`en`) and Kannada (`kn`) dictionary with `redesign.*`, `opws.*`, `train.*`, and `ai.*` keys.
