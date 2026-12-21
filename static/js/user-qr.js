/**
 * KrishiSense - User Dashboard QR Code Controller
 * Loads the logged-in user's individual QR code and handles
 * download, regeneration, revocation, and verification checks.
 */
(function () {
  function setQrMessage(msg, isError) {
    const el = document.getElementById("userQrMsg");
    if (!el) return;
    if (!msg) {
      el.style.display = "none";
      return;
    }
    el.textContent = msg;
    el.style.display = "block";
    el.style.background = isError ? "#fee2e2" : "#dcfce7";
    el.style.color = isError ? "#991b1b" : "#166534";
    el.style.border = isError ? "1px solid #fecaca" : "1px solid #bbf7d0";
  }

  function renderQrData(qr) {
    if (!qr) return;
    const img = document.getElementById("userQrImg");
    const uidEl = document.getElementById("userQrId");
    const statusEl = document.getElementById("userQrStatus");
    const dateEl = document.getElementById("userQrDate");
    const urlEl = document.getElementById("userQrVerifyLink");
    const revokeBtn = document.getElementById("btnQrRevoke");

    if (img && qr.qr_image_url) {
      img.src = qr.qr_image_url + "?t=" + Date.now();
    }
    if (uidEl) uidEl.textContent = "#" + (qr.user_id || "--");
    if (dateEl) dateEl.textContent = qr.created_at || "--";
    if (urlEl && qr.verification_url) {
      urlEl.href = qr.verification_url;
    }
    if (statusEl) {
      const isActive = (qr.qr_status || "").toLowerCase() === "active";
      statusEl.textContent = isActive ? "ACTIVE" : "REVOKED";
      statusEl.style.background = isActive ? "#dcfce7" : "#fee2e2";
      statusEl.style.color = isActive ? "#166534" : "#991b1b";
      if (revokeBtn) revokeBtn.disabled = !isActive;
    }
  }

  async function loadMyQr() {
    const loader = document.getElementById("userQrLoading");
    if (loader) loader.style.display = "inline-flex";
    try {
      const res = await fetch("/api/qr/my-code");
      const data = await res.json();
      if (data.success && data.qr) {
        renderQrData(data.qr);
      } else {
        setQrMessage(data.error || "Could not load QR code.", true);
      }
    } catch (err) {
      setQrMessage("Network error while loading QR code.", true);
    } finally {
      if (loader) loader.style.display = "none";
    }
  }

  async function postQrAction(endpoint, successMsg) {
    setQrMessage("", false);
    const loader = document.getElementById("userQrLoading");
    if (loader) loader.style.display = "inline-flex";
    try {
      const res = await fetch(endpoint, { method: "POST" });
      const data = await res.json();
      if (data.success && data.qr) {
        renderQrData(data.qr);
        setQrMessage(successMsg, false);
      } else {
        setQrMessage(data.error || "Action failed.", true);
      }
    } catch (err) {
      setQrMessage("Request failed. Please try again.", true);
    } finally {
      if (loader) loader.style.display = "none";
    }
  }

  async function verifyEnteredQr() {
    const inp = document.getElementById("userQrVerifyInput");
    const out = document.getElementById("userQrVerifyResult");
    if (!inp || !out) return;
    const val = inp.value.trim();
    if (!val) {
      out.textContent = "Please paste a QR verification URL or token.";
      out.style.color = "#b45309";
      return;
    }
    out.textContent = "Verifying...";
    out.style.color = "#475569";
    try {
      const res = await fetch("/api/qr/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: val })
      });
      const data = await res.json();
      if (data.valid && data.user) {
        out.textContent = `Valid: ${data.user.username} (ID #${data.user.user_id})`;
        out.style.color = "#15803d";
      } else {
        out.textContent = data.message || "Invalid or revoked QR code.";
        out.style.color = "#dc2626";
      }
    } catch (err) {
      out.textContent = "Verification request failed.";
      out.style.color = "#dc2626";
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    if (!document.getElementById("userQrSection")) return;
    loadMyQr();

    const btnRegen = document.getElementById("btnQrRegenerate");
    const btnRevoke = document.getElementById("btnQrRevoke");
    const btnVerify = document.getElementById("btnQrVerifyCheck");

    if (btnRegen) {
      btnRegen.addEventListener("click", () => {
        postQrAction("/api/qr/regenerate", "New QR code generated. Previous QR token is now revoked.");
      });
    }
    if (btnRevoke) {
      btnRevoke.addEventListener("click", () => {
        postQrAction("/api/qr/revoke", "QR code revoked. It can no longer be used for verification.");
      });
    }
    if (btnVerify) {
      btnVerify.addEventListener("click", verifyEnteredQr);
    }
  });
})();
