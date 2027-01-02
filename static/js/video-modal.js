/**
 * Shared KrishiSense Video Modal Player
 * - Prevents duplicate modals and simultaneous playback.
 * - Stops and unloads <video> immediately on close.
 * - Shows localized fallback message + written guide link when a video is unavailable.
 */
(function () {
    "use strict";

    function T(key, fb) {
        return typeof window.ksT === "function" ? window.ksT(key, fb) : fb;
    }

    function ensureModal() {
        let modal = document.getElementById("ksVideoModal");
        if (modal) return modal;

        modal = document.createElement("div");
        modal.id = "ksVideoModal";
        modal.setAttribute("role", "dialog");
        modal.setAttribute("aria-modal", "true");
        modal.style.cssText = "display:none;position:fixed;inset:0;background:rgba(15,23,42,0.72);z-index:2000;align-items:center;justify-content:center;padding:16px;";
        modal.innerHTML = `
            <div style="background:#0f172a;color:#f8fafc;border-radius:16px;max-width:780px;width:100%;overflow:hidden;box-shadow:0 24px 60px rgba(0,0,0,0.45);">
                <div style="display:flex;align-items:center;justify-content:space-between;padding:12px 16px;border-bottom:1px solid rgba(255,255,255,0.12);">
                    <div>
                        <strong id="ksVideoTitle" style="font-size:1rem;display:block;"></strong>
                        <small id="ksVideoDesc" style="color:#94a3b8;font-size:0.8rem;"></small>
                    </div>
                    <button type="button" id="ksVideoCloseBtn" style="border:none;background:rgba(255,255,255,0.12);color:#fff;border-radius:8px;padding:6px 12px;font-weight:700;cursor:pointer;"></button>
                </div>
                <div style="position:relative;background:#000;">
                    <video id="ksVideoEl" controls playsinline preload="metadata" style="width:100%;max-height:70vh;display:block;background:#000;"></video>
                    <div id="ksVideoFallback" style="display:none;padding:28px 20px;text-align:center;background:#1e293b;color:#e2e8f0;">
                        <p id="ksVideoFallbackText" style="margin:0 0 12px;font-size:0.92rem;"></p>
                        <a id="ksVideoGuideBtn" href="#helpSection" style="display:inline-block;padding:8px 14px;border-radius:8px;background:#15803d;color:#fff;text-decoration:none;font-weight:700;font-size:0.84rem;">Open Written Guide</a>
                    </div>
                </div>
            </div>
        `;
        document.body.appendChild(modal);

        document.getElementById("ksVideoCloseBtn").addEventListener("click", closeVideoModal);
        modal.addEventListener("click", (e) => {
            if (e.target === modal) closeVideoModal();
        });
        document.addEventListener("keydown", (e) => {
            if (e.key === "Escape" && modal.style.display === "flex") closeVideoModal();
        });

        const video = document.getElementById("ksVideoEl");
        video.addEventListener("error", () => {
            showFallback(modal.dataset.guideTarget || "#helpSection");
        });

        return modal;
    }

    function showFallback(guideTarget) {
        const video = document.getElementById("ksVideoEl");
        const fb = document.getElementById("ksVideoFallback");
        const fbTxt = document.getElementById("ksVideoFallbackText");
        const guideBtn = document.getElementById("ksVideoGuideBtn");
        if (video) {
            video.pause();
            video.style.display = "none";
        }
        if (fbTxt) fbTxt.textContent = T("video.unavailable", "Video is currently unavailable. Please use the written training guide below.");
        if (guideBtn) {
            guideBtn.setAttribute("href", guideTarget || "#helpSection");
            guideBtn.onclick = () => closeVideoModal();
        }
        if (fb) fb.style.display = "block";
    }

    function openVideoModal({ src, title, desc, guideTarget }) {
        const modal = ensureModal();
        const video = document.getElementById("ksVideoEl");
        const fb = document.getElementById("ksVideoFallback");
        modal.dataset.guideTarget = guideTarget || "#helpSection";

        document.getElementById("ksVideoTitle").textContent = title || T("video.overviewTitle", "KrishiSense Walkthrough");
        document.getElementById("ksVideoDesc").textContent = desc || "";
        document.getElementById("ksVideoCloseBtn").textContent = T("common.close", "Close");

        modal.style.display = "flex";
        if (!src) {
            showFallback(guideTarget);
            return;
        }
        if (fb) fb.style.display = "none";
        video.style.display = "block";
        video.pause();
        video.src = src;
        video.load();
        const p = video.play();
        if (p && typeof p.catch === "function") {
            p.catch(() => {});
        }
    }

    function closeVideoModal() {
        const modal = document.getElementById("ksVideoModal");
        if (!modal) return;
        const video = document.getElementById("ksVideoEl");
        if (video) {
            video.pause();
            video.removeAttribute("src");
            video.load();
        }
        modal.style.display = "none";
    }

    window.KsVideoModal = { open: openVideoModal, close: closeVideoModal };

    document.addEventListener("click", (e) => {
        const btn = e.target.closest(".ks-video-trigger");
        if (!btn) return;
        e.preventDefault();
        const titleKey = btn.getAttribute("data-title-i18n");
        const descKey = btn.getAttribute("data-desc-i18n");
        openVideoModal({
            src: btn.getAttribute("data-video-src") || "",
            title: titleKey ? T(titleKey, btn.getAttribute("data-video-title")) : btn.getAttribute("data-video-title"),
            desc: descKey ? T(descKey, btn.getAttribute("data-video-desc")) : btn.getAttribute("data-video-desc"),
            guideTarget: btn.getAttribute("data-guide-target") || "#helpSection",
        });
    });
})();
