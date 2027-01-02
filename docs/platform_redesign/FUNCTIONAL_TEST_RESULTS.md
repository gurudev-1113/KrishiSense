# KrishiSense — Functional & QA Test Results

## Automated Regression Suite
```powershell
python -m unittest discover -s qa_tests -v
```
- **Total Tests Executed:** `86`
- **Passed:** `86`
- **Failed:** `0`
- **Errors:** `0`
- **Skipped:** `0`
- **Duration:** `50.849s` (`OK`)

## Live Browser Verification (`http://localhost:5000`)
- Verified HTTP 200 across `/`, `/login/admin`, `/admin/applications`, `/admin/ai`, `/admin/training-dev`, `/solutions`, `/agristore/farmer`, `/agristore/operator/billing`, and `/operator/dashboard`.
- Verified host-observed screenshot evidence at `C:/Users/GURUDEV/.gemini/antigravity/brain/a8e01907-caed-4471-bc4a-b2252b469a34/browser_evidence/0783a399-a1df-4121-b328-3fe5c2e52c72/final_step_18.png`.
- Fixed 404 logo asset path (`static/krishisense-logo.png` -> `static/img/logo.png?v=3`) in `admin_applications.html`, `agristore_billing.html`, `agristore_payments.html`, and `operator_dashboard.html`.
