# KrishiSense — QA Bug Report (Post-Fix)

**Audit Branch:** `qa_audit`  
**Target Environment:** Isolated temporary SQLite fixtures (`qa_tests/test_helpers.py`) & local Flask app

---

## Summary by Severity

| Severity | Total Found | Fixed & Verified | Fixed (Pending Browser Re-Check) | Low-Priority Open |
|---|---|---|---|---|
| Critical | 1 | 1 | 0 | 0 |
| High | 5 | 5 | 0 | 0 |
| Medium | 6 | 3 | 3 (`BUG-009`, `BUG-010`, `BUG-011`) | 0 |
| Low | 3 | 0 | 1 (`BUG-014`) | 2 (`BUG-013`, `BUG-015`) |
| **Total** | **15** | **9** | **4** | **2** |

---

## Bug Resolution Summary

- **BUG-001 (Critical) — Unsalted SHA-256 Password Hashing (`app.py`)**
  - **Fix Applied:** Upgraded `hash_password()` / `verify_user()` to `werkzeug.security.generate_password_hash` and `check_password_hash`, with transparent non-destructive upgrade on login for legacy SHA-256 hashes.
  - **Fix Status:** Fixed
  - **Retesting Status:** Passed (`test_user_crud_and_duplicate`, `test_e2e_register_login_dashboard_and_logout`)

- **BUG-002 (High) — Missing CSRF Protection (`app.py`, `login.html`, `register.html`)**
  - **Fix Applied:** Added `SESSION_COOKIE_HTTPONLY=True`, `SESSION_COOKIE_SAMESITE="Lax"`, `_csrf_token` session generation + context injection, hidden `_csrf_token` inputs on `/login` and `/register`, and `@app.before_request` `csrf_and_cookie_guard()` (exempting `/api/telemetry` device endpoint and `TESTING` mode).
  - **Fix Status:** Fixed
  - **Retesting Status:** Passed (`test_e2e_register_login_dashboard_and_logout`, `test_sqli_login_and_markets`)

- **BUG-003 (High) — Unauthenticated `200` on `/api/alerts` & `/api/assistant/*` (`blueprints/telemetry_module.py`, `blueprints/assistant_module.py`)**
  - **Fix Applied:** Added `if "user_id" not in session: return ..., 401` guards on `/api/alerts`, `/api/assistant/chat`, `/api/assistant/activity`, and `/api/assistant/activities`.
  - **Fix Status:** Fixed
  - **Retesting Status:** Passed (`{'/api/alerts': 401, '/api/assistant/activities': 401, '/api/assistant/chat': 401}`)

- **BUG-004 (High) — XGBoost Feature-Name Mismatch (`app.py`)**
  - **Fix Applied:** Updated `_BoosterPredictAdapter.predict` to preserve `feature_names=list(X.columns)` in `xgboost.DMatrix`.
  - **Fix Status:** Fixed
  - **Retesting Status:** Passed (no `XGB prediction failed` errors in `/api/predict` regression run)

- **BUG-005 (High) — LSTM Scaler 29 vs 24 Feature Mismatch (`app.py`)**
  - **Fix Applied:** Aligned `build_lstm_sequence` to exclude the 5 `Commodity_*` columns when `sx.n_features_in_` is 24.
  - **Fix Status:** Fixed
  - **Retesting Status:** Passed (`✅ LSTM prediction: 33427.07` with zero scaler errors)

- **BUG-006 (High) — `KeyError: 'humidity_pct'` in `_evaluate_conditions` (`blueprints/telemetry_module.py`)**
  - **Fix Applied:** Replaced `reading[key]` indexing with `reading.get(key)`.
  - **Fix Status:** Fixed
  - **Retesting Status:** Passed (`test_telemetry_ranges_and_rules`)

- **BUG-007 (Medium) — Undefined `price_diff_abs` / `action` / `seasonal_tip` in `/api/predict` (`app.py`)**
  - **Fix Applied:** Defined `price_diff_abs`, `pct_change_val`, `action = recommendation`, and `seasonal_tip = response.get("seasonal_insight")` before `log_activity`.
  - **Fix Status:** Fixed
  - **Retesting Status:** Passed (zero `Could not log predict activity` errors)

- **BUG-008 (Medium) — Missing HTTP Security Headers (`app.py`)**
  - **Fix Applied:** Added `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy`, and `Content-Security-Policy` in `@app.after_request`.
  - **Fix Status:** Fixed
  - **Retesting Status:** Passed (`[QA_SEC] Missing security headers on /: []`)

- **BUG-009 (Medium) — Low Contrast on Inactive `ಕನ` Toggle (`static/js/lang-toggle.js`)**
  - **Fix Applied:** Added high-contrast `#0a3d24` foreground & pill border rules for `.login-card .lang-toggle` and `.register-card .lang-toggle`.
  - **Fix Status:** Fixed in source
  - **Retesting Status:** Pending live browser reload verification

- **BUG-010 (Medium) — Inaccessible File Input & Non-Semantic Avatar Controls (`templates/register.html`)**
  - **Fix Applied:** Added `for="profileImageInput"` on label, `aria-label` on file input, and converted preview circle + 5 preset avatars to native `<button type="button">` elements.
  - **Fix Status:** Fixed in source
  - **Retesting Status:** Pending live browser reload verification

- **BUG-011 (Medium) — Mobile PWA Banner Truncation & Hardware Card Header Wrapping (`templates/landing.html`, `static/js/pwa-install.js`)**
  - **Fix Applied:** Added `@media (max-width: 480px)` rules for navbar spacing, `.hw-node-top` flex wrapping, and wrapped `.pwa-dock-title`/`.pwa-dock-sub` text.
  - **Fix Status:** Fixed in source
  - **Retesting Status:** Pending live browser reload verification

- **BUG-012 (Medium) — Bare `except:` Clause (`app.py:313`)**
  - **Fix Applied:** Changed `except:` to `except Exception:`.
  - **Fix Status:** Fixed
  - **Retesting Status:** Passed (`[QA_QUALITY] Python files parsed: 11, bare excepts: 0`)

- **BUG-013 (Low) — Initial `net::ERR_ABORTED` Range Pre-Flight on `/static/videos/krishisense.mp4`**
  - **Fix Status:** Open (Low — video plays cleanly via `206`)

- **BUG-014 (Low) — Thin Gold/Amber Strip on Right Edge of `/register` (`templates/register.html`)**
  - **Fix Applied:** Added `overflow-x: hidden;` on `body`.
  - **Fix Status:** Fixed in source (Pending live browser reload verification)

- **BUG-015 (Low) — Narrow (<300px) Viewport Button Clipping (`templates/landing.html`)**
  - **Fix Status:** Open (Low — standard `390×844` mobile has zero overflow)
