/*
 * KrishiSense language toggle (EN / ಕನ್ನಡ)
 * ------------------------------------------
 * Replaces the old Google Translate widget with a simple in-house
 * toggle. Mark any text you want translated with a data-i18n="key"
 * attribute (or data-i18n-placeholder="key" for input placeholders),
 * and add the English/Kannada pair to the DICT object below.
 *
 * The chosen language is remembered (localStorage) and re-applied on
 * every page automatically -- no per-page wiring needed beyond
 * including this script and dropping in a `.lang-toggle` button pair:
 *
 *   <div class="lang-toggle" id="langToggle">
 *     <button type="button" class="lang-btn active" data-lang="en">EN</button>
 *     <button type="button" class="lang-btn" data-lang="kn">ಕನ</button>
 *   </div>
 *
 * NOTE ON COVERAGE: this dictionary currently covers the shared
 * navigation, landing page and auth-form copy. Page-specific dashboard
 * text (e.g. deep inside the price/model-comparison tables) still
 * displays in English until keys + translations are added for it --
 * ask and it's easy to extend, this file is the single place to edit.
 */
(function () {
    const STORAGE_KEY = "krishisense_lang";

    const DICT = {
        // Shared nav / footer
        "nav.modules": { en: "Modules", kn: "ಮಾಡ್ಯೂಲ್‌ಗಳು" },
        "nav.hardware": { en: "Hardware", kn: "ಹಾರ್ಡ್‌ವೇರ್" },
        "nav.dashboard": { en: "Open Dashboard", kn: "ಡ್ಯಾಶ್‌ಬೋರ್ಡ್ ತೆರೆಯಿರಿ" },
        "nav.login": { en: "Login", kn: "ಲಾಗಿನ್" },
        "nav.getstarted": { en: "Get Started", kn: "ಪ್ರಾರಂಭಿಸಿ" },
        "nav.logout": { en: "Logout", kn: "ಲಾಗ್ ಔಟ್" },
        "nav.pricedss": { en: "Price DSS", kn: "ಬೆಲೆ ಸಲಹೆ" },
        "nav.cropadvisor": { en: "Crop Advisor", kn: "ಬೆಳೆ ಸಲಹೆಗಾರ" },
        "nav.leafscan": { en: "Leaf Scan", kn: "ಎಲೆ ಸ್ಕ್ಯಾನ್" },
        "nav.sensornode": { en: "Sensor Node", kn: "ಸೆನ್ಸಾರ್ ನೋಡ್" },
        "nav.insights": { en: "Insights", kn: "ಒಳನೋಟಗಳು" },
        "nav.clientdashboard": { en: "Dashboard", kn: "ಡ್ಯಾಶ್‌ಬೋರ್ಡ್" },
        "cd.navSub": { en: "Farmer Dashboard", kn: "ರೈತರ ಡ್ಯಾಶ್‌ಬೋರ್ಡ್" },
        "cd.heroSub": {
            en: "Your All-in-One Farm Performance & Activity Intelligence Center. Track every price check, crop consultation, leaf scan, and field sensor reading in one place.",
            kn: "ನಿಮ್ಮ ಸಮಗ್ರ ಕೃಷಿ ಸಾಧನೆ ಮತ್ತು ಚಟುವಟಿಕೆ ಕೇಂದ್ರ. ಪ್ರತಿಯೊಂದು ಬೆಲೆ ತಪಾಸಣೆ, ಬೆಳೆ ಸಲಹೆ, ಎಲೆ ಸ್ಕ್ಯಾನ್ ಮತ್ತು ಫೀಲ್ಡ್ ಸೆನ್ಸಾರ್ ವರದಿಯನ್ನು ಒಂದೇ ಸ್ಥಳದಲ್ಲಿ ಟ್ರ್ಯಾಕ್ ಮಾಡಿ."
        },
        "cd.smartScoreTitle": { en: "Farm Intelligence Score", kn: "ಕೃಷಿ ಜಾಣ್ಮೆ ಅಂಕ" },
        "cd.kpiPrice": { en: "Price Intelligence", kn: "ಬೆಲೆ ವಿಶ್ಲೇಷಣೆ" },
        "cd.kpiCrop": { en: "Crop Advisor", kn: "ಬೆಳೆ ಸಲಹೆಗಾರ" },
        "cd.kpiLeaf": { en: "Leaf Disease Sentinel", kn: "ಎಲೆ ರೋಗ ಪತ್ತೆ" },
        "cd.kpiSensor": { en: "IoT Sensor Node", kn: "ಐಒಟಿ ಸೆನ್ಸಾರ್ ನೋಡ್" },
        "cd.chartActivityTitle": { en: "Module Utilization Breakdown", kn: "ಮಾಡ್ಯೂಲ್ ಬಳಕೆ ವಿಶ್ಲೇಷಣೆ" },
        "cd.chartTrendTitle": { en: "Daily Activity Frequency (Last 14 Days)", kn: "ದೈನಂದಿನ ಚಟುವಟಿಕೆ ಆವರ್ತನ (ಕಳೆದ 14 ದಿನಗಳು)" },
        "cd.historyTitle": { en: "Your Farming History by Date", kn: "ದಿನಾಂಕವಾರು ನಿಮ್ಮ ಕೃಷಿ ಇತಿಹಾಸ" },
        "cd.historySubtitle": {
            en: "All actions, recommendations, leaf diagnoses, and sensor audits saved chronologically. Click any record to inspect full inputs & results.",
            kn: "ಎಲ್ಲಾ ಕ್ರಿಯೆಗಳು, ಸಲಹೆಗಳು, ಎಲೆ ರೋಗ ಪತ್ತೆ ಮತ್ತು ಸೆನ್ಸಾರ್ ತಪಾಸಣೆಗಳು ಕಾಲಾನುಕ್ರಮದಲ್ಲಿ ಉಳಿಸಲಾಗಿದೆ. ಪೂರ್ಣ ವಿವರಗಳನ್ನು ನೋಡಲು ಯಾವುದೇ ದಾಖಲೆಯನ್ನು ಕ್ಲಿಕ್ ಮಾಡಿ."
        },

        // Landing page hero
        "hero.badge": { en: "POT-SCALE SMART FARMING KIT · IOT + MACHINE LEARNING", kn: "ಪಾಟ್-ಪ್ರಮಾಣದ ಸ್ಮಾರ್ಟ್ ಕೃಷಿ ಕಿಟ್ · IOT + ಯಂತ್ರ ಕಲಿಕೆ" },
        "hero.title": { en: "One plant pot. Four decisions, no longer made blind.", kn: "ಒಂದು ಸಸ್ಯದ ಪಾಟ್. ನಾಲ್ಕು ನಿರ್ಧಾರಗಳು, ಇನ್ನು ಕುರುಡಾಗಿ ಅಲ್ಲ." },
        "hero.desc": {
            en: "KrishiSense closes the loop on what to sow, when to water, whether a leaf spot matters, and when to sell -- with a live sensor node, a crop recommender, a leaf disease detector and a mandi price forecaster in one integrated system.",
            kn: "ಏನನ್ನು ಬಿತ್ತಬೇಕು, ಯಾವಾಗ ನೀರು ಹಾಕಬೇಕು, ಎಲೆ ಚುಕ್ಕೆ ಮುಖ್ಯವೇ, ಮತ್ತು ಯಾವಾಗ ಮಾರಬೇಕು ಎಂಬುದನ್ನು KrishiSense ಒಂದೇ ವ್ಯವಸ್ಥೆಯಲ್ಲಿ ನಿರ್ಧರಿಸುತ್ತದೆ -- ಲೈವ್ ಸೆನ್ಸಾರ್ ನೋಡ್, ಬೆಳೆ ಸಲಹೆಗಾರ, ಎಲೆ ರೋಗ ಪತ್ತೆ ಮತ್ತು ಮಂಡಿ ಬೆಲೆ ಮುನ್ಸೂಚಕದೊಂದಿಗೆ."
        },

        // Auth forms
        "auth.login": { en: "Login", kn: "ಲಾಗಿನ್" },
        "auth.register": { en: "Register", kn: "ನೋಂದಣಿ" },
        "auth.username": { en: "Username", kn: "ಬಳಕೆದಾರ ಹೆಸರು" },
        "auth.password": { en: "Password", kn: "ಪಾಸ್‌ವರ್ಡ್" },
        "auth.submit": { en: "Submit", kn: "ಸಲ್ಲಿಸಿ" },
        "auth.subtitle": { en: "Smart Farming | Better Tomorrow", kn: "ಸ್ಮಾರ್ಟ್ ಕೃಷಿ | ಉತ್ತಮ ನಾಳೆ" },
        "auth.enterUsername": { en: "Enter your username", kn: "ನಿಮ್ಮ ಬಳಕೆದಾರ ಹೆಸರನ್ನು ನಮೂದಿಸಿ" },
        "auth.enterPassword": { en: "Enter your password", kn: "ನಿಮ್ಮ ಪಾಸ್‌ವರ್ಡ್ ನಮೂದಿಸಿ" },
        "auth.signIn": { en: "Sign In", kn: "ಸೈನ್ ಇನ್" },
        "auth.noAccount": { en: "Don't have an account?", kn: "ಖಾತೆ ಇಲ್ಲವೇ?" },
        "auth.registerHere": { en: "Register here", kn: "ಇಲ್ಲಿ ನೋಂದಾಯಿಸಿ" },
        "auth.footnote": {
            en: "Smart Decision Support System for Agricultural Price Prediction",
            kn: "ಕೃಷಿ ಬೆಲೆ ಮುನ್ಸೂಚನೆಗಾಗಿ ಸ್ಮಾರ್ಟ್ ನಿರ್ಧಾರ ಬೆಂಬಲ ವ್ಯವಸ್ಥೆ"
        },

        // Application Selection page
        "app.chooseTitle": { en: "Choose Your Application", kn: "ನಿಮ್ಮ ಅಪ್ಲಿಕೇಶನ್ ಆಯ್ಕೆಮಾಡಿ" },
        "app.chooseSubtitle": {
            en: "One platform. Two intelligent agricultural solutions.",
            kn: "ಒಂದೇ ವೇದಿಕೆ. ಎರಡು ಬುದ್ಧಿವಂತ ಕೃಷಿ ಪರಿಹಾರಗಳು."
        },
        "app.welcomePrefix": { en: "Welcome,", kn: "ಸ್ವಾಗತ," },
        "app.welcomeSuffix": {
            en: "Select a product workspace to continue.",
            kn: "ಮುಂದುವರಿಯಲು ಒಂದು ವೇದಿಕೆಯನ್ನು ಆಯ್ಕೆಮಾಡಿ."
        },
        "app.adminConsole": { en: "Admin Console", kn: "ನಿರ್ವಾಹಕ ಕನ್ಸೋಲ್" },
        "app.editProfile": { en: "Edit Profile", kn: "ಪ್ರೊಫೈಲ್ ಸಂಪಾದಿಸಿ" },
        "app.livePlatform": { en: "LIVE PLATFORM", kn: "ಕಾರ್ಯನಿರ್ವಹಿಸುತ್ತಿದೆ" },
        "app.underProcessing": { en: "UNDER PROCESSING", kn: "ಅಭಿವೃದ್ಧಿಯಲ್ಲಿದೆ" },
        "app.aiTitle": { en: "KrishiSense AI", kn: "KrishiSense AI" },
        "app.aiSubtitle": {
            en: "AI-Powered Precision Agriculture",
            kn: "AI-ಆಧಾರಿತ ನಿಖರ ಕೃಷಿ"
        },
        "app.aiDesc": {
            en: "Access your intelligent farming platform with its existing AI, machine learning and IoT capabilities.",
            kn: "ಲಭ್ಯವಿರುವ AI, ಯಂತ್ರ ಕಲಿಕೆ ಮತ್ತು IoT ಸೌಲಭ್ಯಗಳೊಂದಿಗೆ ನಿಮ್ಮ ಬುದ್ಧಿವಂತ ಕೃಷಿ ವೇದಿಕೆಯನ್ನು ಬಳಸಿ."
        },
        "app.openKrishiSense": { en: "Open KrishiSense", kn: "KrishiSense ತೆರೆಯಿರಿ" },
        "app.aiF1": { en: "Crop Recommendation", kn: "ಬೆಳೆ ಶಿಫಾರಸು" },
        "app.aiF2": { en: "Plant Disease Detection", kn: "ಸಸ್ಯ ರೋಗ ಪತ್ತೆ" },
        "app.aiF3": { en: "Market Price Prediction", kn: "ಮಾರುಕಟ್ಟೆ ಬೆಲೆ ಮುನ್ಸೂಚನೆ" },
        "app.aiF4": { en: "Regional Farming Advisory", kn: "ಪ್ರಾದೇಶಿಕ ಕೃಷಿ ಸಲಹೆ" },
        "app.aiF5": { en: "IoT Plant Monitoring", kn: "IoT ಸಸ್ಯ ಮೇಲ್ವಿಚಾರಣೆ" },
        "app.aiF6": { en: "Farmer Dashboard", kn: "ರೈತರ ಡ್ಯಾಶ್‌ಬೋರ್ಡ್" },
        "app.aiF7": { en: "Farmer Identity QR", kn: "ರೈತರ ಗುರುತಿನ QR" },
        "app.aiF8": { en: "AI Farming Assistant", kn: "AI ಕೃಷಿ ಸಹಾಯಕ" },

        "app.storeTitle": { en: "KrishiSense AgriStore", kn: "KrishiSense AgriStore" },
        "app.storeSubtitle": {
            en: "Smart Agricultural Warehouse Management",
            kn: "ಸ್ಮಾರ್ಟ್ ಕೃಷಿ ಗೋದಾಮು ನಿರ್ವಹಣೆ"
        },
        "app.storeDesc": {
            en: "A dedicated platform for managing agricultural storage, warehouse capacity, inventory and produce tracking.",
            kn: "ಕೃಷಿ ಸಂಗ್ರಹಣೆ, ಗೋದಾಮು ಸಾಮರ್ಥ್ಯ, ದಾಸ್ತಾನು ಮತ್ತು ಬೆಳೆ ಉತ್ಪನ್ನಗಳ ಟ್ರ್ಯಾಕಿಂಗ್‌ಗಾಗಿ ಮೀಸಲಾದ ವೇದಿಕೆ."
        },
        "app.exploreAgriStore": { en: "Explore AgriStore", kn: "AgriStore ವೀಕ್ಷಿಸಿ" },
        "app.stF1": { en: "Warehouse Discovery", kn: "ಗೋದಾಮು ಹುಡುಕಾಟ" },
        "app.stF2": { en: "Storage Booking", kn: "ಸಂಗ್ರಹಣೆ ಬುಕಿಂಗ್" },
        "app.stF3": { en: "Warehouse Capacity", kn: "ಗೋದಾಮು ಸಾಮರ್ಥ್ಯ" },
        "app.stF4": { en: "Product Intake", kn: "ಉತ್ಪನ್ನ ಸ್ವೀಕೃತಿ" },
        "app.stF5": { en: "Storage Lot Tracking", kn: "ಲಾಟ್ ಟ್ರ್ಯಾಕಿಂಗ್" },
        "app.stF6": { en: "Storage Lot QR", kn: "ಸಂಗ್ರಹಣೆ ಲಾಟ್ QR" },
        "app.stF7": { en: "Inventory Management", kn: "ದಾಸ್ತಾನು ನಿರ್ವಹಣೆ" },
        "app.stF8": { en: "Storage Charges", kn: "ಸಂಗ್ರಹಣೆ ಶುಲ್ಕಗಳು" },
        "app.stF9": { en: "Payments and Receipts", kn: "ಪಾವತಿ ಮತ್ತು ರಸೀದಿಗಳು" },
        "app.stF10": { en: "Product Withdrawal", kn: "ಉತ್ಪನ್ನ ಹಿಂಪಡೆಯುವಿಕೆ" },
        "app.stF11": { en: "Warehouse IoT Monitoring", kn: "ಗೋದಾಮು IoT ಮೇಲ್ವಿಚಾರಣೆ" },

        // AgriStore Under Processing page
        "agristore.backToApps": { en: "Back to Applications", kn: "ಅಪ್ಲಿಕೇಶನ್‌ಗಳಿಗೆ ಹಿಂತಿರುಗಿ" },
        "agristore.heroDesc": {
            en: "KrishiSense AgriStore is currently under development. We are building a smart and reliable agricultural storage platform to help farmers store, monitor and manage their produce securely. Stay tuned for its launch.",
            kn: "KrishiSense AgriStore ಪ್ರಸ್ತುತ ಅಭಿವೃದ್ಧಿ ಹಂತದಲ್ಲಿದೆ. ರೈತರು ತಮ್ಮ ಬೆಳೆ ಉತ್ಪನ್ನಗಳನ್ನು ಸುರಕ್ಷಿತವಾಗಿ ಸಂಗ್ರಹಿಸಲು, ಮೇಲ್ವಿಚಾರಣೆ ಮಾಡಲು ಮತ್ತು ನಿರ್ವಹಿಸಲು ಸ್ಮಾರ್ಟ್ ಹಾಗೂ ವಿಶ್ವಾಸಾರ್ಹ ಕೃಷಿ ಸಂಗ್ರಹಣಾ ವೇದಿಕೆಯನ್ನು ನಾವು ನಿರ್ಮಿಸುತ್ತಿದ್ದೇವೆ."
        },
        "agristore.plannedHeading": { en: "Planned Warehouse Capabilities", kn: "ಯೋಜಿತ ಗೋದಾಮು ಸೌಲಭ್ಯಗಳು" },

        // Day 4 Withdrawals & Farmer Portal
        "wd.title": { en: "Warehouse Withdrawals & Release", kn: "ಗೋದಾಮು ಹಿಂಪಡೆಯುವಿಕೆ ಮತ್ತು ಬಿಡುಗಡೆ" },
        "wd.farmerPortal": { en: "AgriStore Farmer Portal", kn: "AgriStore ರೈತರ ಪೋರ್ಟಲ್" },
        "wd.reqTitle": { en: "Request Produce Withdrawal", kn: "ಉತ್ಪನ್ನ ಹಿಂಪಡೆಯುವಿಕೆ ವಿನಂತಿ" },
        "wd.histTitle": { en: "My Withdrawal History", kn: "ನನ್ನ ಹಿಂಪಡೆಯುವಿಕೆ ಇತಿಹಾಸ" },
        "wd.selectLot": { en: "Select Active Storage Lot", kn: "ಸಕ್ರಿಯ ಸಂಗ್ರಹಣೆ ಲಾಟ್ ಆಯ್ಕೆಮಾಡಿ" },
        "wd.reqQty": { en: "Withdrawal Quantity (kg)", kn: "ಹಿಂಪಡೆಯುವ ಪ್ರಮಾಣ (kg)" },
        "wd.prefDate": { en: "Preferred Withdrawal Date", kn: "ಆದ್ಯತೆಯ ಹಿಂಪಡೆಯುವ ದಿನಾಂಕ" },
        "wd.notes": { en: "Optional Note", kn: "ಐಚ್ಛಿಕ ಟಿಪ್ಪಣಿ" },
        "wd.submitBtn": { en: "Submit Withdrawal Request", kn: "ಹಿಂಪಡೆಯುವಿಕೆ ವಿನಂತಿ ಸಲ್ಲಿಸಿ" },
        "wd.approve": { en: "Approve", kn: "ಅನುಮೋದಿಸಿ" },
        "wd.reject": { en: "Reject", kn: "ತಿರಸ್ಕರಿಸಿ" },
        "wd.markReady": { en: "Ready for Collection", kn: "ಸಂಗ್ರಹಣೆಗೆ ಸಿದ್ಧ" },
        "wd.releaseBtn": { en: "Verify QR & Release", kn: "QR ಪರಿಶೀಲಿಸಿ ಮತ್ತು ಬಿಡುಗಡೆ ಮಾಡಿ" },
        "wd.receiptTitle": { en: "Withdrawal Release Receipt", kn: "ಹಿಂಪಡೆಯುವಿಕೆ ಬಿಡುಗಡೆ ರಸೀದಿ" },
        "wd.printReceipt": { en: "Print / Save PDF", kn: "ಮುದ್ರಿಸಿ / PDF ಉಳಿಸಿ" },
        "wd.statusPending": { en: "Pending", kn: "ಬಾಕಿ ಇದೆ" },
        "wd.statusApproved": { en: "Approved", kn: "ಅನುಮೋದಿಸಲಾಗಿದೆ" },
        "wd.statusReady": { en: "Ready for Collection", kn: "ಸಂಗ್ರಹಣೆಗೆ ಸಿದ್ಧ" },
        "wd.statusReleased": { en: "Released", kn: "ಬಿಡುಗಡೆಯಾಗಿದೆ" },
        "wd.statusRejected": { en: "Rejected", kn: "ತಿರಸ್ಕರಿಸಲಾಗಿದೆ" },
        "wd.statusCancelled": { en: "Cancelled", kn: "ರದ್ದುಪಡಿಸಲಾಗಿದೆ" },

        // AgriStore Day 6: Storage Billing & Extensions
        "bill.title": { en: "Storage Billing & Charges", kn: "ಸಂಗ್ರಹಣೆ ಬಿಲ್ಲಿಂಗ್ ಮತ್ತು ಶುಲ್ಕಗಳು" },
        "bill.farmerSection": { en: "Storage Billing & Extensions", kn: "ಸಂಗ್ರಹಣೆ ಬಿಲ್ಲಿಂಗ್ ಮತ್ತು ವಿಸ್ತರಣೆಗಳು" },
        "bill.estimatedLabel": { en: "Current Estimated Charges", kn: "ಪ್ರಸ್ತುತ ಅಂದಾಜು ಶುಲ್ಕಗಳು" },
        "bill.finalizedLabel": { en: "Finalized Charges (Invoiced)", kn: "ಅಂತಿಮಗೊಳಿಸಿದ ಶುಲ್ಕಗಳು (ಇನ್‌ವಾಯ್ಸ್)" },
        "bill.ratePerBagDay": { en: "Rate / Bag / Day", kn: "ದರ / ಚೀಲ / ದಿನ" },
        "bill.billableBags": { en: "Billable Bags", kn: "ಬಿಲ್ ಮಾಡಬಹುದಾದ ಚೀಲಗಳು" },
        "bill.billableDays": { en: "Billable Days", kn: "ಬಿಲ್ ಮಾಡಬಹುದಾದ ದಿನಗಳು" },
        "bill.depositDate": { en: "Deposit Date", kn: "ಠೇವಣಿ ದಿನಾಂಕ" },
        "bill.endDate": { en: "Approved End Date", kn: "ಅನುಮೋದಿತ ಅಂತ್ಯದ ದಿನಾಂಕ" },
        "bill.requestExtension": { en: "Request Storage Extension", kn: "ಸಂಗ್ರಹಣೆ ವಿಸ್ತರಣೆ ವಿನಂತಿ" },
        "bill.newEndDate": { en: "Requested New End Date", kn: "ಕೋರಿದ ಹೊಸ ಅಂತ್ಯದ ದಿನಾಂಕ" },
        "bill.reason": { en: "Reason for Extension", kn: "ವಿಸ್ತರಣೆಗೆ ಕಾರಣ" },
        "bill.submitExt": { en: "Submit Extension Request", kn: "ವಿಸ್ತರಣೆ ವಿನಂತಿ ಸಲ್ಲಿಸಿ" },
        "bill.extRequests": { en: "Extension Requests", kn: "ವಿಸ್ತರಣೆ ವಿನಂತಿಗಳು" },
        "bill.periodsTitle": { en: "Billing Periods Ledger", kn: "ಬಿಲ್ಲಿಂಗ್ ಅವಧಿಗಳ ಲೆಡ್ಜರ್" },
        "bill.approveExt": { en: "Approve Extension", kn: "ವಿಸ್ತರಣೆ ಅನುಮೋದಿಸಿ" },
        "bill.rejectExt": { en: "Reject Extension", kn: "ವಿಸ್ತರಣೆ ತಿರಸ್ಕರಿಸಿ" },
        "bill.noAgreements": { en: "No billing agreements yet. Billing begins only after confirmed physical intake.", kn: "ಇನ್ನೂ ಯಾವುದೇ ಬಿಲ್ಲಿಂಗ್ ಒಪ್ಪಂದಗಳಿಲ್ಲ. ದೃಢೀಕರಿಸಿದ ಭೌತಿಕ ಒಳಬರುವಿಕೆಯ ನಂತರವೇ ಬಿಲ್ಲಿಂಗ್ ಪ್ರಾರಂಭವಾಗುತ್ತದೆ." },
        "bill.noExtensions": { en: "No extension requests found.", kn: "ಯಾವುದೇ ವಿಸ್ತರಣೆ ವಿನಂತಿಗಳು ಕಂಡುಬಂದಿಲ್ಲ." },
        "bill.cropsRates": { en: "Crop Pricing & Common Rates", kn: "ಬೆಳೆ ಬೆಲೆ ನಿಗದಿ ಮತ್ತು ಸಾಮಾನ್ಯ ದರಗಳು" },
        "bill.billingOverview": { en: "Network Billing Overview", kn: "ನೆಟ್‌ವರ್ಕ್ ಬಿಲ್ಲಿಂಗ್ ಅವಲೋಕನ" },
        "bill.noteNoPayment": { en: "Billing calculation only — online payments & settlements will be enabled in Day 7.", kn: "ಬಿಲ್ಲಿಂಗ್ ಲೆಕ್ಕಾಚಾರ ಮಾತ್ರ — ಆನ್‌ಲೈನ್ ಪಾವತಿಗಳು ಮತ್ತು ಇತ್ಯರ್ಥಗಳನ್ನು ದಿನ 7 ರಲ್ಲಿ ಸಕ್ರಿಯಗೊಳಿಸಲಾಗುತ್ತದೆ." },

        // AgriStore Day 7: Payments & Cash Collections
        "pay.title": { en: "Storage Payments & Receipts", kn: "ಸಂಗ್ರಹಣೆ ಪಾವತಿಗಳು ಮತ್ತು ರಸೀದಿಗಳು" },
        "pay.cashConsole": { en: "Cash Collections", kn: "ನಗದು ಸಂಗ್ರಹಣೆಗಳು" },
        "pay.totalOwed": { en: "Total Amount Owed", kn: "ಒಟ್ಟು ಬಾಕಿ ಮೊತ್ತ" },
        "pay.totalPaid": { en: "Total Amount Paid", kn: "ಒಟ್ಟು ಪಾವತಿಸಿದ ಮೊತ್ತ" },
        "pay.remaining": { en: "Remaining Balance", kn: "ಉಳಿದ ಬಾಕಿ" },
        "pay.payOnline": { en: "Pay Online (UPI / Gateway)", kn: "ಆನ್‌ಲೈನ್ ಪಾವತಿ (UPI / ಗೇಟ್‌ವೇ)" },
        "pay.payCash": { en: "Pay Cash at Warehouse", kn: "ಗೋದಾಮಿನಲ್ಲಿ ನಗದು ಪಾವತಿ" },
        "pay.cashRefTitle": { en: "Warehouse Cash Payment Instructions", kn: "ಗೋದಾಮು ನಗದು ಪಾವತಿ ಸೂಚನೆಗಳು" },
        "pay.historyTitle": { en: "Payment History & Receipts", kn: "ಪಾವತಿ ಇತಿಹಾಸ ಮತ್ತು ರಸೀದಿಗಳು" },
        "pay.receiptTitle": { en: "Verified Payment Receipt", kn: "ಪರಿಶೀಲಿಸಿದ ಪಾವತಿ ರಸೀದಿ" },
        "pay.confirmCash": { en: "Confirm Cash Received", kn: "ನಗದು ಸ್ವೀಕೃತಿ ದೃಢೀಕರಿಸಿ" },
        "pay.noCharges": { en: "No invoiced storage charges awaiting payment.", kn: "ಪಾವತಿಗೆ ಬಾಕಿ ಇರುವ ಇನ್‌ವಾಯ್ಸ್ ಶುಲ್ಕಗಳಿಲ್ಲ." },
        "pay.noPayments": { en: "No payment transactions recorded yet.", kn: "ಇನ್ನೂ ಯಾವುದೇ ಪಾವತಿ ವಹಿವಾಟುಗಳು ದಾಖಲಾಗಿಲ್ಲ." },

        // Global Role Architecture
        "role.chooseTitle": { en: "Select Your Role to Continue", kn: "ಮುಂದುವರಿಯಲು ನಿಮ್ಮ ಪಾತ್ರವನ್ನು ಆಯ್ಕೆಮಾಡಿ" },
        "role.farmerTitle": { en: "Farmer", kn: "ರೈತ" },
        "role.farmerDesc": { en: "Access KrishiSense AI smart farming tools and AgriStore produce storage, billing & payments.", kn: "KrishiSense AI ಸ್ಮಾರ್ಟ್ ಕೃಷಿ ಸಾಧನಗಳು ಮತ್ತು AgriStore ಸಂಗ್ರಹಣೆ, ಬಿಲ್ಲಿಂಗ್ ಮತ್ತು ಪಾವತಿಗಳನ್ನು ಪ್ರವೇಶಿಸಿ." },
        "role.operatorTitle": { en: "Operator", kn: "ನಿರ್ವಾಹಕ (Operator)" },
        "role.operatorDesc": { en: "Manage assigned warehouses, bookings, physical intake, lot QR, withdrawals & cash collections.", kn: "ನಿಯೋಜಿತ ಗೋದಾಮುಗಳು, ಬುಕಿಂಗ್‌ಗಳು, ಒಳಬರುವಿಕೆ, ಲಾಟ್ QR, ಹಿಂಪಡೆಯುವಿಕೆ ಮತ್ತು ನಗದು ಸಂಗ್ರಹಣೆಯನ್ನು ನಿರ್ವಹಿಸಿ." },
        "role.adminTitle": { en: "Admin", kn: "ಆಡಳಿತಾಧಿಕಾರಿ (Admin)" },
        "role.adminDesc": { en: "Platform-wide KrishiSense AI & AgriStore administration, rates, reports & global monitoring.", kn: "ಪ್ಲಾಟ್‌ಫಾರ್ಮ್-ವ್ಯಾಪಿ KrishiSense AI ಮತ್ತು AgriStore ಆಡಳಿತ, ದರಗಳು, ವರದಿಗಳು ಮತ್ತು ಜಾಗತಿಕ ಮೇಲ್ವಿಚಾರಣೆ." },
        "op.welcomeTitle": { en: "Welcome to Warehouse Operations", kn: "ಗೋದಾಮು ಕಾರ್ಯಾಚರಣೆಗಳಿಗೆ ಸ್ವಾಗತ" },
        "op.welcomeSub": { en: "Manage your assigned warehouses and their activities.", kn: "ನಿಮ್ಮ ನಿಯೋಜಿತ ಗೋದಾಮುಗಳು ಮತ್ತು ಅವುಗಳ ಚಟುವಟಿಕೆಗಳನ್ನು ನಿರ್ವಹಿಸಿ." },
        "op.assignedTitle": { en: "My Assigned Warehouses", kn: "ನನ್ನ ನಿಯೋಜಿತ ಗೋದಾಮುಗಳು" },
        "adm.chooseTitle": { en: "Platform Admin Control Center", kn: "ಪ್ಲಾಟ್‌ಫಾರ್ಮ್ ಆಡಳಿತ ನಿಯಂತ್ರಣ ಕೇಂದ್ರ" },
        "adm.chooseSub": { en: "Choose KrishiSense AI Admin, AgriStore Admin, or open Unified Global Monitoring.", kn: "KrishiSense AI ಆಡಳಿತ, AgriStore ಆಡಳಿತ ಆಯ್ಕೆಮಾಡಿ ಅಥವಾ ಜಾಗತಿಕ ಮೇಲ್ವಿಚಾರಣೆ ತೆರೆಯಿರಿ." },

        // Complete Platform Redesign (Farmer Hybrid, Operator Workspace, Admin AI & Training)
        "redesign.storeMyCrop": { en: "Store My Crop", kn: "ನನ್ನ ಬೆಳೆ ಸಂಗ್ರಹಿಸಿ" },
        "redesign.storeMyCropDesc": { en: "Book warehouse space in 4 simple steps (single or split).", kn: "4 ಸರಳ ಹಂತಗಳಲ್ಲಿ ಗೋದಾಮು ಸ್ಥಳವನ್ನು ಬುಕ್ ಮಾಡಿ." },
        "redesign.myStoredCrops": { en: "My Stored Crops", kn: "ನನ್ನ ಸಂಗ್ರಹಿಸಿದ ಬೆಳೆಗಳು" },
        "redesign.myStoredCropsDesc": { en: "View stored quantity, charges, QR codes & request withdrawal.", kn: "ಸಂಗ್ರಹಿಸಿದ ಪ್ರಮಾಣ, ಶುಲ್ಕ, QR ಕೋಡ್ ಮತ್ತು ಹಿಂಪಡೆಯುವಿಕೆ ವಿನಂತಿ ನೋಡಿ." },
        "redesign.payments": { en: "Payments & Receipts", kn: "ಪಾವತಿಗಳು ಮತ್ತು ರಸೀದಿಗಳು" },
        "redesign.paymentsDesc": { en: "Pay online via UPI or request cash collection at warehouse.", kn: "UPI ಮೂಲಕ ಆನ್‌ಲೈನ್ ಪಾವತಿಸಿ ಅಥವಾ ಗೋದಾಮಿನಲ್ಲಿ ನಗದು ಪಾವತಿ ವಿನಂತಿಸಿ." },
        "redesign.helpSupport": { en: "Help & Support", kn: "ಸಹಾಯ ಮತ್ತು ಬೆಂಬಲ" },
        "redesign.helpSupportDesc": { en: "Step-by-step farmer guide and quick answers.", kn: "ರೈತರಿಗೆ ಹಂತ-ಹಂತದ ಮಾರ್ಗದರ್ಶಿ ಮತ್ತು ಸಹಾಯ." },
        "redesign.step1Crop": { en: "1. Choose Crop", kn: "1. ಬೆಳೆ ಆಯ್ಕೆಮಾಡಿ" },
        "redesign.step2Qty": { en: "2. Enter Quantity", kn: "2. ಪ್ರಮಾಣ ನಮೂದಿಸಿ" },
        "redesign.step3Wh": { en: "3. Choose Warehouse", kn: "3. ಗೋದಾಮು ಆಯ್ಕೆಮಾಡಿ" },
        "redesign.step4Confirm": { en: "4. Confirm Booking", kn: "4. ಬುಕಿಂಗ್ ದೃಢೀಕರಿಸಿ" },
        "redesign.splitToggle": { en: "Split across multiple warehouses (optional)", kn: "ಬಹು ಗೋದಾಮುಗಳಲ್ಲಿ ವಿಭಜಿಸಿ (ಐಚ್ಛಿಕ)" },
        "opws.overview": { en: "Overview", kn: "ಅವಲೋಕನ" },
        "opws.bookings": { en: "Bookings", kn: "ಬುಕಿಂಗ್‌ಗಳು" },
        "opws.intake": { en: "Crop Intake", kn: "ಬೆಳೆ ಒಳಬರುವಿಕೆ" },
        "opws.stored": { en: "Stored Crops", kn: "ಸಂಗ್ರಹಿಸಿದ ಬೆಳೆಗಳು" },
        "opws.withdrawals": { en: "Withdrawals", kn: "ಹಿಂಪಡೆಯುವಿಕೆಗಳು" },
        "opws.payments": { en: "Payments", kn: "ಪಾವತಿಗಳು" },
        "opws.warehouseMgmt": { en: "Warehouse Management", kn: "ಗೋದಾಮು ನಿರ್ವಹಣೆ" },
        "opws.reportsIncidents": { en: "Reports & Incidents", kn: "ವರದಿಗಳು ಮತ್ತು ಘಟನೆಗಳು" },
        "train.title": { en: "Admin Training & Developer Centre", kn: "ಆಡಳಿತ ತರಬೇತಿ ಮತ್ತು ಡೆವಲಪರ್ ಕೇಂದ್ರ" },
        "train.featureMgmt": { en: "Feature Management", kn: "ವೈಶಿಷ್ಟ್ಯ ನಿರ್ವಹಣೆ" },
        "ai.whatItDoes": { en: "What it does", kn: "ಇದು ಏನು ಮಾಡುತ್ತದೆ" },
        "ai.whatToEnter": { en: "What to enter", kn: "ಏನು ನಮೂದಿಸಬೇಕು" },
        "ai.whatYouGet": { en: "Result you get", kn: "ನೀವು ಪಡೆಯುವ ಫಲಿತಾಂಶ" },
        "ai.howItHelps": { en: "How it helps", kn: "ಇದು ಹೇಗೆ ಸಹಾಯ ಮಾಡುತ್ತದೆ" },

        // Crop Advisor page
        "crop.title": { en: "Crop Advisor", kn: "ಬೆಳೆ ಸಲಹೆಗಾರ" },
        "crop.subtitle": {
            en: "Two ways to get a recommendation: the standard 7-feature scientific model, or the Regional Advisor trained on real Karnataka-region farm data.",
            kn: "ಶಿಫಾರಸು ಪಡೆಯಲು ಎರಡು ವಿಧಾನಗಳು: ಪ್ರಮಾಣಿತ 7-ಅಂಶಗಳ ವೈಜ್ಞಾನಿಕ ಮಾದರಿ, ಅಥವಾ ನಿಜವಾದ ಕರ್ನಾಟಕ-ಪ್ರದೇಶದ ಕೃಷಿ ದತ್ತಾಂಶದಿಂದ ತರಬೇತಿ ಪಡೆದ ಪ್ರಾದೇಶಿಕ ಸಲಹೆಗಾರ."
        },
        "crop.tabScientific": { en: "Scientific (N-P-K)", kn: "ವೈಜ್ಞಾನಿಕ (N-P-K)" },
        "crop.tabRegional": { en: "Regional (Karnataka data)", kn: "ಪ್ರಾದೇಶಿಕ (ಕರ್ನಾಟಕ ದತ್ತಾಂಶ)" },
        "crop.soilInputsHeading": { en: "Soil & climate inputs", kn: "ಮಣ್ಣು ಮತ್ತು ಹವಾಮಾನ ಇನ್‌ಪುಟ್‌ಗಳು" },
        "crop.labelN": { en: "Nitrogen -- N (kg/ha)", kn: "ನೈಟ್ರೋಜನ್ -- N (kg/ha)" },
        "crop.labelP": { en: "Phosphorus -- P (kg/ha)", kn: "ಫಾಸ್ಫರಸ್ -- P (kg/ha)" },
        "crop.labelK": { en: "Potassium -- K (kg/ha)", kn: "ಪೊಟ್ಯಾಸಿಯಮ್ -- K (kg/ha)" },
        "crop.labelTemp": { en: "Temperature (°C)", kn: "ತಾಪಮಾನ (°C)" },
        "crop.labelHumidity": { en: "Humidity (%)", kn: "ತೇವಾಂಶ (%)" },
        "crop.labelPh": { en: "Soil pH", kn: "ಮಣ್ಣಿನ pH" },
        "crop.labelRainfall": { en: "Rainfall (mm)", kn: "ಮಳೆ (mm)" },
        "crop.sensorHint": { en: "Pre-fill this from the live sensor node's latest reading when available.", kn: "ಲಭ್ಯವಿರುವಾಗ ಲೈವ್ ಸೆನ್ಸಾರ್ ನೋಡ್‌ನ ಇತ್ತೀಚಿನ ರೀಡಿಂಗ್‌ನಿಂದ ಇದನ್ನು ಮುಂಚಿತವಾಗಿ ಭರ್ತಿ ಮಾಡಿ." },
        "crop.recommendBtn": { en: "Recommend Crops", kn: "ಬೆಳೆ ಶಿಫಾರಸು ಮಾಡಿ" },
        "crop.gapNote": {
            en: "Input gap, as documented in the synopsis: the agreed sensor kit measures pH, temperature and humidity live, but not N, P, K or rainfall. Those four values are entered manually here (from a soil-health card / weather API) until the optional NPK probe add-on is fitted.",
            kn: "ಸೆನ್ಸಾರ್ ಕಿಟ್ pH, ತಾಪಮಾನ ಮತ್ತು ತೇವಾಂಶವನ್ನು ಲೈವ್ ಆಗಿ ಅಳೆಯುತ್ತದೆ, ಆದರೆ N, P, K ಅಥವಾ ಮಳೆಯನ್ನು ಅಲ್ಲ. NPK ಪ್ರೋಬ್ ಸೇರಿಸುವವರೆಗೆ ಈ ನಾಲ್ಕು ಮೌಲ್ಯಗಳನ್ನು ಇಲ್ಲಿ ಕೈಯಾರೆ ನಮೂದಿಸಲಾಗುತ್ತದೆ."
        },
        "crop.top3Heading": { en: "Top 3 recommended crops", kn: "ಟಾಪ್ 3 ಶಿಫಾರಸು ಮಾಡಿದ ಬೆಳೆಗಳು" },
        "crop.placeholder": { en: "Fill in the readings and click Recommend to see results.", kn: "ರೀಡಿಂಗ್‌ಗಳನ್ನು ಭರ್ತಿ ಮಾಡಿ ಮತ್ತು ಫಲಿತಾಂಶಗಳನ್ನು ನೋಡಲು ಶಿಫಾರಸು ಕ್ಲಿಕ್ ಮಾಡಿ." },
        "crop.scoring": { en: "Scoring 22 crops…", kn: "22 ಬೆಳೆಗಳನ್ನು ಮೌಲ್ಯಮಾಪನ ಮಾಡಲಾಗುತ್ತಿದೆ…" },
        "crop.modelComparisonHeading": { en: "Model comparison", kn: "ಮಾದರಿ ಹೋಲಿಕೆ" },
        "crop.thAlgorithm": { en: "Algorithm", kn: "ಅಲ್ಗಾರಿದಮ್" },
        "crop.thAccuracy": { en: "Hold-out accuracy", kn: "ಹೋಲ್ಡ್-ಔಟ್ ನಿಖರತೆ" },
        "crop.thPrediction": { en: "Prediction for these inputs", kn: "ಈ ಇನ್‌ಪುಟ್‌ಗಳಿಗೆ ಮುನ್ಸೂಚನೆ" },
        "crop.runToCompare": { en: "Run a recommendation to compare all 5 models.", kn: "ಎಲ್ಲಾ 5 ಮಾದರಿಗಳನ್ನು ಹೋಲಿಸಲು ಶಿಫಾರಸು ಚಲಾಯಿಸಿ." },
        "crop.locationHeading": { en: "Location & field conditions", kn: "ಸ್ಥಳ ಮತ್ತು ಹೊಲದ ಪರಿಸ್ಥಿತಿಗಳು" },
        "crop.labelLocation": { en: "Location", kn: "ಸ್ಥಳ" },
        "crop.labelSoilType": { en: "Soil type", kn: "ಮಣ್ಣಿನ ಪ್ರಕಾರ" },
        "crop.labelIrrigation": { en: "Irrigation", kn: "ನೀರಾವರಿ" },
        "crop.labelRainfallYr": { en: "Rainfall (mm/yr)", kn: "ಮಳೆ (mm/ವರ್ಷ)" },
        "crop.regionalPlaceholder": { en: "Select your location and field conditions, then click Recommend.", kn: "ನಿಮ್ಮ ಸ್ಥಳ ಮತ್ತು ಹೊಲದ ಪರಿಸ್ಥಿತಿಗಳನ್ನು ಆಯ್ಕೆಮಾಡಿ, ನಂತರ ಶಿಫಾರಸು ಕ್ಲಿಕ್ ಮಾಡಿ." },
        "crop.regionalMatching": { en: "Matching against real Karnataka farm records…", kn: "ನಿಜವಾದ ಕರ್ನಾಟಕ ಕೃಷಿ ದಾಖಲೆಗಳ ವಿರುದ್ಧ ಹೊಂದಾಣಿಕೆ ಮಾಡಲಾಗುತ್ತಿದೆ…" },
        "crop.regionalUnavailable": {
            en: "Regional advisor model not found. Run train_regional_advisor.py to build it from data/karnataka_crop_data.csv.",
            kn: "ಪ್ರಾದೇಶಿಕ ಸಲಹೆಗಾರ ಮಾದರಿ ಕಂಡುಬಂದಿಲ್ಲ. data/karnataka_crop_data.csv ಇಂದ ಅದನ್ನು ನಿರ್ಮಿಸಲು train_regional_advisor.py ಚಲಾಯಿಸಿ."
        },
        "crop.serverUnreachable": { en: "Could not reach the server.", kn: "ಸರ್ವರ್ ಅನ್ನು ತಲುಪಲಾಗಲಿಲ್ಲ." },

        // Leaf Disease Scan page
        "disease.tagline": { en: "Module M3 · AI-Powered Plant Disease Detection", kn: "ಮಾಡ್ಯೂಲ್ M3 · AI-ಆಧಾರಿತ ಸಸ್ಯ ರೋಗ ಪತ್ತೆ" },
        "disease.badge": { en: "Universal Multi-Crop Sentinel · Any Plant Leaf", kn: "ಸಾರ್ವತ್ರಿಕ ಮಲ್ಟಿ-ಕ್ರಾಪ್ ಸೆಂಟಿನೆಲ್ · ಯಾವುದೇ ಸಸ್ಯದ ಎಲೆ" },
        "disease.title": { en: "Diagnose any plant leaf in seconds", kn: "ಯಾವುದೇ ಸಸ್ಯದ ಎಲೆಯನ್ನು ಸೆಕೆಂಡುಗಳಲ್ಲಿ ಪತ್ತೆ ಮಾಡಿ" },
        "disease.desc": {
            en: "Upload a clear photo of ANY plant leaf (Banana, Rice, Tomato, Mango, Cotton, Chilli, Potato, Apple & all crops) to get an instant AI-based diagnosis, complete with prevention and treatment guidance.",
            kn: "ಯಾವುದೇ ಸಸ್ಯದ ಎಲೆಯ (ಬಾಳೆ, ಭತ್ತ, ಟೊಮೇಟೊ, ಮಾವು, ಹತ್ತಿ, ಮೆಣಸಿನಕಾಯಿ, ಆಲೂಗಡ್ಡೆ, ಸೇಬು ಇತ್ಯಾದಿ) ಸ್ಪಷ್ಟ ಫೋಟೋ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ ಮತ್ತು ಚಿಕಿತ್ಸೆ ಹಾಗೂ ರೋಗ ತಡೆಗಟ್ಟುವ ಮಾರ್ಗದರ್ಶನ ಪಡೆಯಿರಿ."
        },
        "disease.step1": { en: "1. Choose your image", kn: "1. ನಿಮ್ಮ ಚಿತ್ರವನ್ನು ಆಯ್ಕೆಮಾಡಿ" },
        "disease.dragdrop": { en: "Drag & drop a leaf image here", kn: "ಎಲೆಯ ಚಿತ್ರವನ್ನು ಇಲ್ಲಿ ಎಳೆದು ಬಿಡಿ" },
        "disease.or": { en: "or", kn: "ಅಥವಾ" },
        "disease.choose": { en: "Choose Image", kn: "ಚಿತ್ರ ಆಯ್ಕೆಮಾಡಿ" },
        "disease.change": { en: "Change image", kn: "ಚಿತ್ರ ಬದಲಿಸಿ" },
        "disease.predict": { en: "Predict Diagnosis", kn: "ಪತ್ತೆ ಮಾಡಿ" },
        "disease.step2": { en: "2. Diagnosis", kn: "2. ರೋಗನಿರ್ಣಯ" },
        "disease.placeholder": { en: "Your diagnosis will appear here after you choose an image and click Predict.", kn: "ಚಿತ್ರ ಆಯ್ಕೆ ಮಾಡಿ ಮತ್ತು ಪತ್ತೆ ಮಾಡಿ ಕ್ಲಿಕ್ ಮಾಡಿದ ನಂತರ ರೋಗನಿರ್ಣಯ ಇಲ್ಲಿ ಕಾಣಿಸುತ್ತದೆ." },
        "disease.analyzing": { en: "Analyzing image…", kn: "ಚಿತ್ರ ವಿಶ್ಲೇಷಿಸಲಾಗುತ್ತಿದೆ…" },
        "disease.confidence": { en: "Model Confidence", kn: "ಮಾದರಿ ವಿಶ್ವಾಸ" },
        "disease.symptoms": { en: "Symptoms", kn: "ಲಕ್ಷಣಗಳು" },
        "disease.prevention": { en: "Prevention", kn: "ತಡೆಗಟ್ಟುವಿಕೆ" },
        "disease.treatment": { en: "Treatment", kn: "ಚಿಕಿತ್ಸೆ" },
        "disease.scanAnother": { en: "Scan Another Leaf", kn: "ಇನ್ನೊಂದು ಎಲೆ ಸ್ಕ್ಯಾನ್ ಮಾಡಿ" },
        "disease.feat1": { en: "Instant results", kn: "ತ್ವರಿತ ಫಲಿತಾಂಶಗಳು" },
        "disease.feat2": { en: "Universal crop coverage", kn: "ಎಲ್ಲಾ ಬೆಳೆಗಳ ರೋಗ ಪತ್ತೆ" },
        "disease.feat3": { en: "Multimodal AI + Vision Guard", kn: "ಮಲ್ಟಿಮೋಡಲ್ AI + ವಿಷನ್ ಗಾರ್ಡ್" },
        "disease.footer": { en: "KrishiSense Module M3 · Not a substitute for professional agronomic advice", kn: "KrishiSense ಮಾಡ್ಯೂಲ್ M3 · ವೃತ್ತಿಪರ ಕೃಷಿ ಸಲಹೆಗೆ ಪರ್ಯಾಯವಲ್ಲ" },
        "disease.healthyBadge": { en: "Healthy Leaf", kn: "ಆರೋಗ್ಯಕರ ಎಲೆ" },
        "disease.diseasedBadge": { en: "Disease Detected", kn: "ರೋಗ ಪತ್ತೆಯಾಗಿದೆ" },
        "disease.whatHappened": { en: "What Happened to Your Plant", kn: "ನಿಮ್ಮ ಸಸ್ಯಕ್ಕೆ ಏನಾಗಿದೆ?" },
        "disease.quickSteps": { en: "Action Required Today", kn: "ಇಂದು ಮಾಡಬೇಕಾದ ತುರ್ತು ಕ್ರಮಗಳು" },
        "disease.productHeading": { en: "Recommended Treatment & Disease Prevention", kn: "ಶಿಫಾರಸು ಮಾಡಿದ ಔಷಧಿ ಮತ್ತು ರೋಗ ತಡೆಗಟ್ಟುವ ಉತ್ಪನ್ನಗಳು" },
        "disease.toCure": { en: "TO CURE DISEASE", kn: "ರೋಗ ಗುಣಪಡಿಸಲು" },
        "disease.toAvoid": { en: "TO AVOID & PREVENT DISEASE", kn: "ರೋಗ ತಡೆಗಟ್ಟಲು (ಮುಖ್ಯ ಉತ್ಪನ್ನ)" },

        // Sensor Node page
        "sensor.title": { en: "Sensor Node", kn: "ಸೆನ್ಸಾರ್ ನೋಡ್" },
        "sensor.badgeSimulated": { en: "DEMO DATA -- not real hardware", kn: "ಡೆಮೊ ಡೇಟಾ -- ನೈಜ ಹಾರ್ಡ್‌ವೇರ್ ಅಲ್ಲ" },
        "sensor.badgeWaiting": { en: "WAITING FOR HARDWARE", kn: "ಹಾರ್ಡ್‌ವೇರ್‌ಗಾಗಿ ಕಾಯಲಾಗುತ್ತಿದೆ" },
        "sensor.badgeConnected": { en: "ARDUINO CONNECTED", kn: "ಆರ್ಡುಯಿನೋ ಸಂಪರ್ಕಗೊಂಡಿದೆ" },
        "sensor.subtitle": { en: "Modules M1 (live monitoring) + M5 (advisory rule engine)", kn: "ಮಾಡ್ಯೂಲ್ M1 (ಲೈವ್ ಮಾನಿಟರಿಂಗ್) + M5 (ಸಲಹಾ ನಿಯಮ ಎಂಜಿನ್)" },
        "sensor.checking": { en: "Checking node status…", kn: "ನೋಡ್ ಸ್ಥಿತಿ ಪರಿಶೀಲಿಸಲಾಗುತ್ತಿದೆ…" },
        "sensor.waitingHardware": { en: "Waiting for the sensor node to connect…", kn: "ಸೆನ್ಸಾರ್ ನೋಡ್ ಸಂಪರ್ಕಗೊಳ್ಳಲು ಕಾಯಲಾಗುತ್ತಿದೆ…" },
        "sensor.nodeOnline": { en: "Node online · last reading", kn: "ನೋಡ್ ಆನ್‌ಲೈನ್ · ಕೊನೆಯ ರೀಡಿಂಗ್" },
        "sensor.nodeUnreachable": { en: "Node unreachable · last seen", kn: "ನೋಡ್ ತಲುಪಲಾಗುತ್ತಿಲ್ಲ · ಕೊನೆಯ ಬಾರಿ ಕಂಡದ್ದು" },
        "sensor.moisture": { en: "Soil Moisture", kn: "ಮಣ್ಣಿನ ತೇವಾಂಶ" },
        "sensor.airtemp": { en: "Air Temp", kn: "ಗಾಳಿಯ ತಾಪಮಾನ" },
        "sensor.humidity": { en: "Humidity", kn: "ತೇವಾಂಶ" },
        "sensor.ph": { en: "Soil pH", kn: "ಮಣ್ಣಿನ pH" },
        "sensor.trend": { en: "24-hour trend", kn: "24-ಗಂಟೆಗಳ ಟ್ರೆಂಡ್" },
        "sensor.alertfeed": { en: "Alert feed", kn: "ಎಚ್ಚರಿಕೆ ಫೀಡ್" },
        "sensor.noAlerts": { en: "No active alerts.", kn: "ಯಾವುದೇ ಸಕ್ರಿಯ ಎಚ್ಚರಿಕೆಗಳಿಲ್ಲ." },
        "sensor.healthHeading": { en: "Plant health (10-reading average vs. trained model)", kn: "ಸಸ್ಯ ಆರೋಗ್ಯ (10-ರೀಡಿಂಗ್ ಸರಾಸರಿ vs ತರಬೇತಿ ಪಡೆದ ಮಾದರಿ)" },
        "sensor.warmingUp": { en: "Warming up...", kn: "ಬೆಚ್ಚಗಾಗುತ್ತಿದೆ..." },
        "sensor.waitingReadings": { en: "Waiting for the first 10 hardware readings.", kn: "ಮೊದಲ 10 ಹಾರ್ಡ್‌ವೇರ್ ರೀಡಿಂಗ್‌ಗಳಿಗಾಗಿ ಕಾಯಲಾಗುತ್ತಿದೆ." },

        // Model Insights page
        "insights.pageTitle": { en: "Model Insights", kn: "ಮಾದರಿ ಒಳನೋಟಗಳು" },
        "insights.pageSubtitle": { en: "Measured accuracy and trained-model graphs for every KrishiSense module in one place.", kn: "ಪ್ರತಿ ಕೃಷಿಸೆನ್ಸ್ ಮಾಡ್ಯೂಲ್‌ನ ಅಳೆದ ನಿಖರತೆ ಮತ್ತು ತರಬೇತಿ ಪಡೆದ ಮಾದರಿ ಗ್ರಾಫ್‌ಗಳು ಒಂದೇ ಸ್ಥಳದಲ್ಲಿ." },

        // Summary
        "insights.summaryHeading": { en: "Best Accuracy per Module", kn: "ಪ್ರತಿ ಮಾಡ್ಯೂಲ್‌ನ ಅತ್ಯುತ್ತಮ ನಿಖರತೆ" },
        "insights.summaryNote": { en: "Best score reached by each module: the strongest of the five price models, the strongest of the four crop algorithms, and the hold-out test accuracy for the regional advisor and the leaf-disease CNN.", kn: "ಪ್ರತಿ ಮಾಡ್ಯೂಲ್ ತಲುಪಿದ ಅತ್ಯುತ್ತಮ ಅಂಕ: ಐದು ಬೆಲೆ ಮಾದರಿಗಳಲ್ಲಿ ಅತ್ಯುತ್ತಮ, ನಾಲ್ಕು ಬೆಳೆ ಅಲ್ಗಾರಿದಮ್‌ಗಳಲ್ಲಿ ಅತ್ಯುತ್ತಮ, ಮತ್ತು ಪ್ರಾದೇಶಿಕ ಸಲಹೆಗಾರ ಹಾಗೂ ಎಲೆ-ರೋಗ CNN ಗಳ ಪರೀಕ್ಷಾ ನಿಖರತೆ." },

        // Shared table headers / labels
        "insights.thModel": { en: "Model", kn: "ಮಾದರಿ" },
        "insights.thAlgorithm": { en: "Algorithm", kn: "ಅಲ್ಗಾರಿದಮ್" },
        "insights.thAccuracy": { en: "Accuracy (%)", kn: "ನಿಖರತೆ (%)" },
        "insights.thHoldout": { en: "Hold-out Accuracy (%)", kn: "ಹೋಲ್ಡ್-ಔಟ್ ನಿಖರತೆ (%)" },
        "insights.thRmse": { en: "RMSE (Rs.)", kn: "RMSE (ರೂ.)" },
        "insights.thMae": { en: "MAE (Rs.)", kn: "MAE (ರೂ.)" },
        "insights.thMetric": { en: "Metric", kn: "ಮಾಪನ" },
        "insights.thValue": { en: "Value", kn: "ಮೌಲ್ಯ" },
        "insights.badgeBest": { en: "BEST", kn: "ಅತ್ಯುತ್ತಮ" },
        "insights.samples": { en: "Samples", kn: "ಮಾದರಿಗಳು" },
        "insights.features": { en: "Features", kn: "ಲಕ್ಷಣಗಳು" },
        "insights.engineeredFeatures": { en: "Engineered features", kn: "ರಚಿಸಿದ ಲಕ್ಷಣಗಳು" },
        "insights.cropClasses": { en: "Crop classes", kn: "ಬೆಳೆ ವರ್ಗಗಳು" },
        "insights.classes": { en: "Classes", kn: "ವರ್ಗಗಳು" },
        "insights.epochs": { en: "Epochs", kn: "ಎಪೋಕ್‌ಗಳು" },
        "insights.runtime": { en: "Runtime", kn: "ರನ್‌ಟೈಮ್" },
        "insights.bestAccuracy": { en: "Best accuracy", kn: "ಅತ್ಯುತ್ತಮ ನಿಖರತೆ" },
        "insights.trainingSamples": { en: "Training samples", kn: "ತರಬೇತಿ ಮಾದರಿಗಳು" },
        "insights.trainAccuracy": { en: "Train accuracy", kn: "ತರಬೇತಿ ನಿಖರತೆ" },
        "insights.testAccuracy": { en: "Test accuracy", kn: "ಪರೀಕ್ಷಾ ನಿಖರತೆ" },
        "insights.testF1": { en: "Test macro-F1", kn: "ಪರೀಕ್ಷಾ ಮ್ಯಾಕ್ರೋ-F1" },
        "insights.noMetricsFound": { en: "No saved metrics found.", kn: "ಯಾವುದೇ ಉಳಿಸಿದ ಮಾಪನಗಳು ಕಂಡುಬಂದಿಲ್ಲ." },

        // Module A - Mandi Price Prediction DSS
        "insights.priceHeading": { en: "Module A \u2014 Mandi Price Prediction DSS", kn: "ಮಾಡ್ಯೂಲ್ A \u2014 ಮಂಡಿ ಬೆಲೆ ಮುನ್ಸೂಚನೆ DSS" },
        "insights.priceDesc": { en: "This module predicts the modal (typical) market price for a chosen commodity and market in a given month, using five independently trained models: Linear Regression, Random Forest, XGBoost, ARIMA (a classical time-series model), and an LSTM neural network. All five run in parallel on the Model Comparison page so a user can see how much the models agree.", kn: "ಈ ಮಾಡ್ಯೂಲ್ ಆಯ್ದ ಸರಕು ಮತ್ತು ಮಾರುಕಟ್ಟೆಗೆ ನಿರ್ದಿಷ್ಟ ತಿಂಗಳಿನ ಮೋಡಲ್ (ಸಾಮಾನ್ಯ) ಮಾರುಕಟ್ಟೆ ಬೆಲೆಯನ್ನು ಐದು ಸ್ವತಂತ್ರವಾಗಿ ತರಬೇತಿ ಪಡೆದ ಮಾದರಿಗಳಿಂದ ಮುನ್ಸೂಚಿಸುತ್ತದೆ: ಲೀನಿಯರ್ ರಿಗ್ರೆಶನ್, ರ್ಯಾಂಡಮ್ ಫಾರೆಸ್ಟ್, XGBoost, ARIMA ಮತ್ತು LSTM ನ್ಯೂರಲ್ ನೆಟ್‌ವರ್ಕ್. ಎಲ್ಲಾ ಐದೂ ಮಾಡೆಲ್ ಕಂಪ್ಯಾರಿಸನ್ ಪುಟದಲ್ಲಿ ಏಕಕಾಲದಲ್ಲಿ ಚಲಿಸುತ್ತವೆ." },
        "insights.priceTableHeading": { en: "Measured accuracy", kn: "ಅಳೆದ ನಿಖರತೆ" },
        "insights.accuracyByModel": { en: "Accuracy by model", kn: "ಮಾದರಿಯ ಪ್ರಕಾರ ನಿಖರತೆ" },
        "insights.rmseMaeHeading": { en: "RMSE & MAE by model", kn: "ಮಾದರಿಯ ಪ್ರಕಾರ RMSE ಮತ್ತು MAE" },
        "insights.rmseMaeNote": { en: "Lower is better. ARIMA has the smallest error in rupees but the weakest R-squared, because it models each commodity-market series on its own without the shared features the other models use.", kn: "ಕಡಿಮೆ ಇದ್ದಷ್ಟು ಉತ್ತಮ. ARIMA ರೂಪಾಯಿಯಲ್ಲಿ ಅತಿ ಕಡಿಮೆ ದೋಷ ಹೊಂದಿದೆ ಆದರೆ ದುರ್ಬಲ R-ವರ್ಗ ಹೊಂದಿದೆ." },
        "insights.actualVsPredicted": { en: "Actual vs. predicted price", kn: "ನಿಜವಾದ vs ಅಂದಾಜು ಬೆಲೆ" },
        "insights.noRegressionSample": { en: "No regression sample saved yet -- retrain from the admin dashboard to populate this chart.", kn: "ಇನ್ನೂ ಯಾವುದೇ ರಿಗ್ರೆಶನ್ ಮಾದರಿ ಉಳಿಸಲಾಗಿಲ್ಲ." },
        "insights.noConfusionMatrix": { en: "A confusion matrix doesn't apply here -- price prediction is a regression task, not classification.", kn: "ಇಲ್ಲಿ ಗೊಂದಲ ಮ್ಯಾಟ್ರಿಕ್ಸ್ ಅನ್ವಯಿಸುವುದಿಲ್ಲ -- ಬೆಲೆ ಮುನ್ಸೂಚನೆ ರಿಗ್ರೆಶನ್ ಕೆಲಸ, ವರ್ಗೀಕರಣವಲ್ಲ." },
        "insights.noPriceMetrics": { en: "No saved metrics found (saved_models/model_metrics.json).", kn: "ಯಾವುದೇ ಉಳಿಸಿದ ಮಾಪನಗಳು ಕಂಡುಬಂದಿಲ್ಲ." },

        // Module B - Crop Recommendation Engine
        "insights.cropHeading": { en: "Module B \u2014 Crop Recommendation Engine", kn: "ಮಾಡ್ಯೂಲ್ B \u2014 ಬೆಳೆ ಶಿಫಾರಸು ಎಂಜಿನ್" },
        "insights.cropDesc": { en: "Four classifiers were trained on the updated 2,200-sample dataset (7 soil and weather features, 22 crop classes) and compared on a held-out split. Polynomial Logistic Regression is the strongest of the four.", kn: "ನವೀಕರಿಸಿದ 2,200-ಮಾದರಿ ದತ್ತಾಂಶದ ಮೇಲೆ (7 ಲಕ್ಷಣಗಳು, 22 ಬೆಳೆ ವರ್ಗಗಳು) ನಾಲ್ಕು ವರ್ಗೀಕರಣಕಾರರನ್ನು ತರಬೇತಿ ನೀಡಿ ಹೋಲಿಸಲಾಗಿದೆ. ಪಾಲಿನೋಮಿಯಲ್ ಲಾಜಿಸ್ಟಿಕ್ ರಿಗ್ರೆಶನ್ ಅತ್ಯುತ್ತಮವಾಗಿದೆ." },
        "insights.holdoutAccuracy": { en: "Hold-out accuracy by algorithm", kn: "ಅಲ್ಗಾರಿದಮ್ ಪ್ರಕಾರ ಹೋಲ್ಡ್-ಔಟ್ ನಿಖರತೆ" },
        "insights.cropTableHeading": { en: "Measured accuracy", kn: "ಅಳೆದ ನಿಖರತೆ" },

        // Module C - Regional Crop Advisor
        "insights.regionalHeading": { en: "Module C \u2014 Regional Crop Advisor (Karnataka data)", kn: "ಮಾಡ್ಯೂಲ್ C \u2014 ಪ್ರಾದೇಶಿಕ ಬೆಳೆ ಸಲಹೆಗಾರ (ಕರ್ನಾಟಕ ದತ್ತಾಂಶ)" },
        "insights.regionalDesc": { en: "A Random Forest trained on real Karnataka district-level crop records, using engineered soil, season and location features to suggest crops suited to a specific region.", kn: "ನಿಜವಾದ ಕರ್ನಾಟಕ ಜಿಲ್ಲಾ ಮಟ್ಟದ ಬೆಳೆ ದಾಖಲೆಗಳ ಮೇಲೆ ತರಬೇತಿ ಪಡೆದ ರ್ಯಾಂಡಮ್ ಫಾರೆಸ್ಟ್, ಪ್ರದೇಶಕ್ಕೆ ಸೂಕ್ತ ಬೆಳೆಗಳನ್ನು ಸೂಚಿಸುತ್ತದೆ." },
        "insights.trainVsTest": { en: "Train accuracy, test accuracy and macro-F1", kn: "ತರಬೇತಿ ನಿಖರತೆ, ಪರೀಕ್ಷಾ ನಿಖರತೆ ಮತ್ತು ಮ್ಯಾಕ್ರೋ-F1" },
        "insights.regionalTableHeading": { en: "Measured metrics", kn: "ಅಳೆದ ಮಾಪನಗಳು" },
        "insights.noRegionalMetrics": { en: "No saved metrics found -- run train_regional_advisor.py.", kn: "ಯಾವುದೇ ಉಳಿಸಿದ ಮಾಪನಗಳು ಕಂಡುಬಂದಿಲ್ಲ." },
        "insights.noConfusionRegional": { en: "The gap between train and test accuracy is the usual sign of some overfitting on the rarer crop classes, which is also why macro-F1 sits below plain accuracy.", kn: "ತರಬೇತಿ ಮತ್ತು ಪರೀಕ್ಷಾ ನಿಖರತೆಯ ನಡುವಿನ ಅಂತರವು ಅಪರೂಪದ ಬೆಳೆ ವರ್ಗಗಳಲ್ಲಿ ಸ್ವಲ್ಪ ಓವರ್‌ಫಿಟಿಂಗ್‌ನ ಸೂಚನೆ." },

        // Module D - Leaf Disease Detection
        "insights.diseaseHeading": { en: "Module D \u2014 Leaf Disease Detection", kn: "ಮಾಡ್ಯೂಲ್ D \u2014 ಎಲೆ ರೋಗ ಪತ್ತೆ" },
        "insights.diseaseDesc": { en: "This module accepts a photograph of a plant leaf and classifies it into one of seven classes across three crops using a Convolutional Neural Network exported to the ONNX runtime format for fast, framework-independent inference.", kn: "ಈ ಮಾಡ್ಯೂಲ್ ಎಲೆಯ ಚಿತ್ರವನ್ನು ಸ್ವೀಕರಿಸಿ, ONNX ರನ್‌ಟೈಮ್‌ಗೆ ರಫ್ತು ಮಾಡಿದ CNN ಬಳಸಿ ಮೂರು ಬೆಳೆಗಳ ಏಳು ವರ್ಗಗಳಲ್ಲಿ ಒಂದಾಗಿ ವರ್ಗೀಕರಿಸುತ್ತದೆ." },
        "insights.diseaseClassesHeading": { en: "Classes", kn: "ವರ್ಗಗಳು" },
        "insights.cnnAccuracyHeading": { en: "CNN training and validation accuracy", kn: "CNN ತರಬೇತಿ ಮತ್ತು ಮೌಲ್ಯಮಾಪನ ನಿಖರತೆ" },
        "insights.cnnLossHeading": { en: "CNN training and validation loss", kn: "CNN ತರಬೇತಿ ಮತ್ತು ಮೌಲ್ಯಮಾಪನ ನಷ್ಟ" },
        "insights.cnnNote": { en: "Validation loss spikes around epochs 3-6 while training loss keeps falling -- a transient divergence that settles from epoch 10 onward, where both curves converge near zero.", kn: "ಎಪೋಕ್ 3-6 ರ ಸುಮಾರಿಗೆ ಮೌಲ್ಯಮಾಪನ ನಷ್ಟ ಏರುತ್ತದೆ, ಆದರೆ ಎಪೋಕ್ 10 ರಿಂದ ಎರಡೂ ಕರ್ವ್‌ಗಳು ಶೂನ್ಯದ ಸಮೀಪ ಒಂದಾಗುತ್ತವೆ." },
        "insights.noDiseaseMetrics": { en: "No saved metrics found (saved_models/disease_model_metrics.json).", kn: "ಯಾವುದೇ ಉಳಿಸಿದ ಮಾಪನಗಳು ಕಂಡುಬಂದಿಲ್ಲ." },

        // Post-login Agricultural Solutions Hub
        "hub.title": { en: "Agricultural Solutions", kn: "ಕೃಷಿ ಪರಿಹಾರಗಳು" },
        "hub.subtitle": { en: "Smart tools designed to optimize farm yields, health, and market returns.", kn: "ಕೃಷಿ ಇಳುವರಿ, ಬೆಳೆ ಆರೋಗ್ಯ ಮತ್ತು ಮಾರುಕಟ್ಟೆ ಲಾಭವನ್ನು ಹೆಚ್ಚಿಸಲು ಸ್ಮಾರ್ಟ್ ಸಾಧನಗಳು." },
        "hub.myDashboard": { en: "My Activity & Calendar", kn: "ನನ್ನ ಚಟುವಟಿಕೆ ಮತ್ತು ಕ್ಯಾಲೆಂಡರ್" },
        "hub.logout": { en: "Logout", kn: "ಲಾಗ್ ಔಟ್" },
        "hub.c1Badge": { en: "Market Intelligence", kn: "ಮಾರುಕಟ್ಟೆ ಮಾಹಿತಿ" },
        "hub.c1Title": { en: "Price Prediction", kn: "ಬೆಲೆ ಮುನ್ಸೂಚನೆ" },
        "hub.c1Desc": { en: "Predict market price fluctuations and commodity trends using historical data and predictive AI models, helping you time your harvest for maximum profitability.", kn: "ಐತಿಹಾಸಿಕ ದತ್ತಾಂಶ ಮತ್ತು AI ಮಾದರಿಗಳನ್ನು ಬಳಸಿ ಮಾರುಕಟ್ಟೆ ಬೆಲೆ ಏರಿಳಿತಗಳನ್ನು ಮುನ್ಸೂಚಿಸಿ ಮತ್ತು ಗರಿಷ್ಠ ಲಾಭಕ್ಕಾಗಿ ಮಾರಾಟದ ಸಮಯವನ್ನು ನಿರ್ಧರಿಸಿ." },
        "hub.c1Cta": { en: "View market forecast", kn: "ಮಾರುಕಟ್ಟೆ ಮುನ್ಸೂಚನೆ ನೋಡಿ" },
        "hub.c2Badge": { en: "Agronomic Advisory", kn: "ಕೃಷಿ ಸಲಹೆ" },
        "hub.c2Title": { en: "Crop Recommendation", kn: "ಬೆಳೆ ಶಿಫಾರಸು" },
        "hub.c2Desc": { en: "Receive tailored, data-driven suggestions for optimal crop choices, rotation strategies, and fertilizer inputs based on localized soil and climate data.", kn: "ಸ್ಥಳೀಯ ಮಣ್ಣು ಮತ್ತು ಹವಾಮಾನ ದತ್ತಾಂಶದ ಆಧಾರದ ಮೇಲೆ ಉತ್ತಮ ಬೆಳೆ ಆಯ್ಕೆ ಮತ್ತು ಗೊಬ್ಬರ ಸಲಹೆಗಳನ್ನು ಪಡೆಯಿರಿ." },
        "hub.c2Cta": { en: "Get crop advisory", kn: "ಬೆಳೆ ಸಲಹೆ ಪಡೆಯಿರಿ" },
        "hub.c3Badge": { en: "AI Vision Scanner", kn: "AI ದೃಷ್ಟಿ ಸ್ಕ್ಯಾನರ್" },
        "hub.c3Title": { en: "Disease Detection", kn: "ರೋಗ ಪತ್ತೆ" },
        "hub.c3Desc": { en: "Instantly diagnose crop diseases, pests, and nutrient deficiencies through leaf scan image recognition, paired with immediate treatment guides.", kn: "ಎಲೆ ಸ್ಕ್ಯಾನ್ ಚಿತ್ರ ಗುರುತಿಸುವಿಕೆಯ ಮೂಲಕ ಬೆಳೆ ರೋಗಗಳು ಮತ್ತು ಕೀಟಗಳನ್ನು ತಕ್ಷಣ ಪತ್ತೆಹಚ್ಚಿ ಮತ್ತು ಚಿಕಿತ್ಸಾ ಮಾರ್ಗದರ್ಶಿ ಪಡೆಯಿರಿ." },
        "hub.c3Cta": { en: "Run leaf diagnosis", kn: "ಎಲೆ ಪರೀಕ್ಷೆ ಮಾಡಿ" },
        "hub.c4Badge": { en: "Real-time Telemetry", kn: "ನೇರ ಟೆಲಿಮೆಟ್ರಿ" },
        "hub.c4Title": { en: "IoT Sensor Node", kn: "IoT ಸೆನ್ಸಾರ್ ನೋಡ್" },
        "hub.c4Sub": { en: "(Plant Health Monitoring)", kn: "(ಸಸ್ಯ ಆರೋಗ್ಯ ಮೇಲ್ವಿಚಾರಣೆ)" },
        "hub.c4Desc": { en: "Monitor soil moisture, NPK levels, ambient temperature, and weather metrics directly from connected field sensors streaming live plant health analytics.", kn: "ಜೋಡಿಸಲಾದ ಕ್ಷೇತ್ರ ಸೆನ್ಸಾರ್‌ಗಳಿಂದ ಮಣ್ಣಿನ ತೇವಾಂಶ, ತಾಪಮಾನ ಮತ್ತು ಸಸ್ಯ ಆರೋಗ್ಯ ವಿಶ್ಲೇಷಣೆಯನ್ನು ನೇರವಾಗಿ ಗಮನಿಸಿ." },
        "hub.c4Cta": { en: "Monitor live sensors", kn: "ನೇರ ಸೆನ್ಸಾರ್‌ಗಳನ್ನು ನೋಡಿ" },

        // Day 9 Payments, Receipts, Refunds, Statuses & Training Videos
        "pay.title": { en: "Storage Payments & Receipts", kn: "ಸಂಗ್ರಹಣೆ ಪಾವತಿಗಳು ಮತ್ತು ರಸೀದಿಗಳು" },
        "pay.totalOwed": { en: "Total Amount Owed", kn: "ಒಟ್ಟು ಬಾಕಿ ಮೊತ್ತ" },
        "pay.totalPaid": { en: "Total Amount Paid", kn: "ಒಟ್ಟು ಪಾವತಿಸಿದ ಮೊತ್ತ" },
        "pay.remaining": { en: "Remaining Balance", kn: "ಉಳಿದ ಬಾಕಿ" },
        "pay.pendingFailed": { en: "Pending / Failed", kn: "ಬಾಕಿ / ವಿಫಲ" },
        "pay.refunds": { en: "Refund Requests", kn: "ಮರುಪಾವತಿ ವಿನಂತಿಗಳು" },
        "pay.onlineOrderTitle": { en: "Online UPI / Gateway Order Created", kn: "ಆನ್‌ಲೈನ್ UPI / ಗೇಟ್‌ವೇ ಆರ್ಡರ್ ರಚಿಸಲಾಗಿದೆ" },
        "pay.sandboxNote": { en: "Gateway verification is handled server-side via Razorpay signature & webhook. Never enter card/CVV/UPI PIN on this page.", kn: "ಗೇಟ್‌ವೇ ಪರಿಶೀಲನೆಯನ್ನು Razorpay ಸಹಿ ಮತ್ತು ವೆಬ್‌ಹುಕ್ ಮೂಲಕ ಸರ್ವರ್‌ನಲ್ಲಿ ನಿರ್ವಹಿಸಲಾಗುತ್ತದೆ. ಈ ಪುಟದಲ್ಲಿ ಕಾರ್ಡ್/CVV/UPI ಪಿನ್ ನಮೂದಿಸಬೇಡಿ." },
        "pay.cashRefTitle": { en: "Warehouse Cash Payment Instructions", kn: "ಗೋದಾಮು ನಗದು ಪಾವತಿ ಸೂಚನೆಗಳು" },
        "pay.historyTitle": { en: "Payment History & Receipts", kn: "ಪಾವತಿ ಇತಿಹಾಸ ಮತ್ತು ರಸೀದಿಗಳು" },
        "pay.refundHistoryTitle": { en: "Refund Requests & Status", kn: "ಮರುಪಾವತಿ ವಿನಂತಿಗಳು ಮತ್ತು ಸ್ಥಿತಿ" },
        "pay.receiptTitle": { en: "Verified Payment Receipt", kn: "ಪರಿಶೀಲಿಸಿದ ಪಾವತಿ ರಸೀದಿ" },
        "pay.receiptHeading": { en: "KrishiSense AgriStore — Official Payment Receipt", kn: "ಕೃಷಿಸೆನ್ಸ್ ಅಗ್ರಿಸ್ಟೋರ್ — ಅಧಿಕೃತ ಪಾವತಿ ರಸೀದಿ" },
        "pay.receiptNo": { en: "Receipt No", kn: "ರಸೀದಿ ಸಂಖ್ಯೆ" },
        "pay.paymentRef": { en: "Payment Ref", kn: "ಪಾವತಿ ಉಲ್ಲೇಖ" },
        "pay.amountReceived": { en: "Amount Received", kn: "ಸ್ವೀಕರಿಸಿದ ಮೊತ್ತ" },
        "pay.issuedAt": { en: "Issued", kn: "ನೀಡಿದ ದಿನಾಂಕ" },
        "pay.downloadPdf": { en: "Download Official PDF Receipt", kn: "ಅಧಿಕೃತ PDF ರಸೀದಿ ಡೌನ್‌ಲೋಡ್ ಮಾಡಿ" },
        "pay.cashConsole": { en: "Warehouse Cash Collections", kn: "ಗೋದಾಮು ನಗದು ಸಂಗ್ರಹಣೆ" },
        "pay.confirmCashTitle": { en: "Confirm Physical Cash Collection", kn: "ನಗದು ಸ್ವೀಕೃತಿ ದೃಢೀಕರಿಸಿ" },
        "pay.exactCashLabel": { en: "Exact Cash Received (INR)", kn: "ಸ್ವೀಕರಿಸಿದ ನಿಖರ ನಗದು (₹)" },
        "pay.notesLabel": { en: "Counter Notes", kn: "ಕೌಂಟರ್ ಟಿಪ್ಪಣಿಗಳು" },
        "pay.confirmCollectionBtn": { en: "Confirm Cash Received", kn: "ನಗದು ಸ್ವೀಕರಿಸಲಾಗಿದೆ ಎಂದು ದೃಢೀಕರಿಸಿ" },
        "pay.colLot": { en: "Lot", kn: "ಲಾಟ್" },
        "pay.colWh": { en: "Warehouse", kn: "ಗೋದಾಮು" },
        "pay.colTotal": { en: "Total", kn: "ಒಟ್ಟು" },
        "pay.colPaid": { en: "Paid", kn: "ಪಾವತಿಸಿದ" },
        "pay.colOut": { en: "Outstanding", kn: "ಬಾಕಿ" },
        "pay.colStatus": { en: "Status", kn: "ಸ್ಥಿತಿ" },
        "pay.colPay": { en: "Pay", kn: "ಪಾವತಿ" },
        "pay.colRef": { en: "Ref", kn: "ಉಲ್ಲೇಖ" },
        "pay.colMethod": { en: "Method", kn: "ವಿಧಾನ" },
        "pay.colAmount": { en: "Amount", kn: "ಮೊತ್ತ" },
        "pay.colDate": { en: "Date", kn: "ದಿನಾಂಕ" },
        "pay.colAction": { en: "Receipt / Action", kn: "ರಸೀದಿ / ಕ್ರಿಯೆ" },
        "pay.colRefundRef": { en: "Refund Ref", kn: "ಮರುಪಾವತಿ ಉಲ್ಲೇಖ" },
        "pay.colPayRef": { en: "Payment Ref", kn: "ಪಾವತಿ ಉಲ್ಲೇಖ" },
        "pay.colReason": { en: "Reason", kn: "ಕಾರಣ" },
        "pay.btnOnline": { en: "Pay Online", kn: "ಆನ್‌ಲೈನ್ ಪಾವತಿ" },
        "pay.btnCash": { en: "Cash", kn: "ನಗದು" },
        "pay.btnRefund": { en: "Request Refund", kn: "ಮರುಪಾವತಿ ವಿನಂತಿ" },
        "pay.btnRetry": { en: "Retry Payment", kn: "ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ" },
        "pay.noCharges": { en: "No invoiced storage charges awaiting payment.", kn: "ಪಾವತಿಗೆ ಬಾಕಿ ಇರುವ ಯಾವುದೇ ಸಂಗ್ರಹಣೆ ಶುಲ್ಕಗಳಿಲ್ಲ." },
        "pay.noPayments": { en: "No payment transactions recorded yet.", kn: "ಇನ್ನೂ ಯಾವುದೇ ಪಾವತಿ ವಹಿವಾಟುಗಳು ದಾಖಲಾಗಿಲ್ಲ." },
        "pay.noRefunds": { en: "No refund requests submitted.", kn: "ಯಾವುದೇ ಮರುಪಾವತಿ ವಿನಂತಿಗಳನ್ನು ಸಲ್ಲಿಸಲಾಗಿಲ್ಲ." },
        "pay.method_online_upi": { en: "Online UPI", kn: "ಆನ್‌ಲೈನ್ UPI" },
        "pay.method_cash": { en: "Cash at Warehouse", kn: "ಗೋದಾಮಿನಲ್ಲಿ ನಗದು" },
        "status.invoiced": { en: "Invoiced", kn: "ಬಿಲ್ ಮಾಡಲಾಗಿದೆ" },
        "status.paid": { en: "Paid", kn: "ಪಾವತಿಸಲಾಗಿದೆ" },
        "status.pending": { en: "Pending", kn: "ಬಾಕಿ ಇದೆ" },
        "status.completed": { en: "Successful", kn: "ಯಶಸ್ವಿ" },
        "status.failed": { en: "Failed", kn: "ವಿಫಲವಾಗಿದೆ" },
        "status.requested": { en: "Refund Requested", kn: "ಮರುಪಾವತಿ ವಿನಂತಿಸಲಾಗಿದೆ" },
        "status.approved": { en: "Refund Approved", kn: "ಮರುಪಾವತಿ ಅನುಮೋದಿಸಲಾಗಿದೆ" },
        "status.rejected": { en: "Refund Rejected", kn: "ಮರುಪಾವತಿ ತಿರಸ್ಕರಿಸಲಾಗಿದೆ" },
        "status.processed": { en: "Refund Processed", kn: "ಮರುಪಾವತಿ ಪೂರ್ಣಗೊಂಡಿದೆ" },
        "status.pendingFinal": { en: "Pending Finalization", kn: "ಅಂತಿಮಗೊಳ್ಳುವ ಹಂತದಲ್ಲಿದೆ" },
        "wd.printReceipt": { en: "Print / Save PDF", kn: "ಮುದ್ರಿಸಿ / PDF ಉಳಿಸಿ" },
        "common.cancel": { en: "Cancel", kn: "ರದ್ದುಮಾಡಿ" },
        "common.close": { en: "Close", kn: "ಮುಚ್ಚಿ" },
        "video.sectionTitle": { en: "Training & Walkthrough Videos", kn: "ತರಬೇತಿ ಮತ್ತು ಮಾರ್ಗದರ್ಶಿ ವೀಡಿಯೊಗಳು" },
        "video.watchBtn": { en: "Watch Video", kn: "ವೀಡಿಯೊ ನೋಡಿ" },
        "video.unavailable": { en: "Video is currently unavailable. Please use the written training guide below.", kn: "ವೀಡಿಯೊ ಪ್ರಸ್ತುತ ಲಭ್ಯವಿಲ್ಲ. ದಯವಿಟ್ಟು ಕೆಳಗಿನ ಲಿಖಿತ ಮಾರ್ಗದರ್ಶಿಯನ್ನು ಬಳಸಿ." },
        "video.overviewTitle": { en: "KrishiSense Platform Walkthrough", kn: "ಕೃಷಿಸೆನ್ಸ್ ಪ್ಲಾಟ್‌ಫಾರ್ಮ್ ಪರಿಚಯ" },
        "video.overviewDesc": { en: "Complete overview of AI advisory, Mandi price forecast, and AgriStore storage workflows.", kn: "AI ಸಲಹೆ, ಮಂಡಿ ಬೆಲೆ ಮುನ್ಸೂಚನೆ ಮತ್ತು ಅಗ್ರಿಸ್ಟೋರ್ ಸಂಗ್ರಹಣೆ ಪ್ರಕ್ರಿಯೆಯ ಸಂಪೂರ್ಣ ಪರಿಚಯ." }
    };

    function currentLang() {
        return localStorage.getItem(STORAGE_KEY) || "en";
    }

    function applyLang(lang) {
        // If this page already ships its own richer setLanguage(lang)
        // function (index.html / price dashboard does), defer to it --
        // it covers far more than the shared dictionary below.
        if (typeof window.setLanguage === "function") {
            window.setLanguage(lang);
        }
        document.querySelectorAll("[data-i18n]").forEach((el) => {
            const entry = DICT[el.getAttribute("data-i18n")];
            if (entry && entry[lang]) {
                const icon = el.querySelector("i, svg");
                if (icon) {
                    el.innerHTML = icon.outerHTML + " " + entry[lang];
                } else {
                    el.textContent = entry[lang];
                }
            }
        });
        document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
            const entry = DICT[el.getAttribute("data-i18n-placeholder")];
            if (entry && entry[lang]) el.setAttribute("placeholder", entry[lang]);
        });
        document.querySelectorAll("[data-i18n-title]").forEach((el) => {
            const entry = DICT[el.getAttribute("data-i18n-title")];
            if (entry && entry[lang]) el.setAttribute("title", entry[lang]);
        });
        document.querySelectorAll(".lang-btn, .lang-seg button[data-lang]").forEach((btn) => {
            btn.classList.toggle("active", btn.getAttribute("data-lang") === lang);
        });
        document.documentElement.setAttribute("lang", lang === "kn" ? "kn" : "en");
        window.dispatchEvent(new CustomEvent("krishisense:langchange", { detail: { lang } }));
    }

    // Exposed so page-specific scripts can look up a shared string
    // (used by crop_recommend.html, agristore_farmer.html, etc.).
    window.ksT = function (key, fallback) {
        const entry = DICT[key];
        if (!entry) return fallback || key;
        return entry[currentLang()] || entry.en || fallback || key;
    };
    window.ksLang = currentLang;
    window.KrishiI18n = {
        t: function (key, fallback) {
            return window.ksT(key, fallback);
        },
        lang: currentLang,
    };

    function injectStyles() {
        if (document.getElementById("lang-toggle-styles")) return;
        const style = document.createElement("style");
        style.id = "lang-toggle-styles";
        style.textContent = `
            :where(.lang-toggle) { display:inline-flex; align-items:center; background:rgba(255,255,255,0.12);
                border-radius:30px; padding:3px; margin-right:6px; }
            :where(.lang-toggle .lang-btn) { border:none; background:transparent; color:#f0e6d2; font-weight:700;
                font-size:0.72rem; padding:5px 11px; border-radius:24px; cursor:pointer; transition:all .15s; }
            :where(.lang-toggle .lang-btn.active) { background:#b9822a; color:#fff; }
            .login-card .lang-toggle, .register-card .lang-toggle {
                background:rgba(10,61,36,0.08); border:1px solid rgba(10,61,36,0.18);
            }
            .login-card .lang-toggle .lang-btn, .register-card .lang-toggle .lang-btn {
                color:#0a3d24;
            }
            .login-card .lang-toggle .lang-btn.active, .register-card .lang-toggle .lang-btn.active {
                background:#0a3d24; color:#fff;
            }
        `;
        document.head.appendChild(style);
    }

    function wireButtons() {
        document.querySelectorAll(".lang-btn, .lang-seg button[data-lang]").forEach((btn) => {
            btn.addEventListener("click", () => {
                const lang = btn.getAttribute("data-lang");
                if (!lang) return;
                localStorage.setItem(STORAGE_KEY, lang);
                applyLang(lang);
            });
        });
    }

    function wireNavPrefetch() {
        const prefetched = new Set();
        document.querySelectorAll("a.btn-nav, a.quick-pill").forEach((link) => {
            const prefetch = () => {
                const href = link.getAttribute("href");
                if (!href || !href.startsWith("/") || prefetched.has(href)) return;
                prefetched.add(href);
                const el = document.createElement("link");
                el.rel = "prefetch";
                el.href = href;
                document.head.appendChild(el);
            };
            link.addEventListener("mouseenter", prefetch, { passive: true, once: true });
            link.addEventListener("touchstart", prefetch, { passive: true, once: true });
        });
    }

    document.addEventListener("DOMContentLoaded", () => {
        injectStyles();
        wireButtons();
        applyLang(currentLang());
        wireNavPrefetch();
    });
})();
