/**
 * KrishiSense - Interactive 3D Karnataka District Map
 * Renders all 31 districts of Karnataka with 3D depth, hover tooltips,
 * pulsing user-location marker, and district agricultural profile details.
 */
(function () {
  const STORAGE_KEY = "krishisense_user_district";

  const DISTRICTS = [
    { id: "bidar", name: "Bidar", cx: 238, cy: 36, path: "M212,18 L244,12 L262,28 L254,54 L224,52 L210,36 Z", division: "Kalyana Karnataka", crops: "Tur Dal, Sugarcane, Jowar", soil: "Lateritic & Black", mandi: "Bidar APMC" },
    { id: "kalaburagi", name: "Kalaburagi", cx: 212, cy: 82, path: "M176,58 L210,36 L224,52 L254,54 L248,96 L216,112 L182,102 L170,80 Z", division: "Kalyana Karnataka", crops: "Red Gram (Tur), Bengal Gram, Cotton", soil: "Deep Black Cotton", mandi: "Kalaburagi APMC" },
    { id: "yadgir", name: "Yadgir", cx: 212, cy: 122, path: "M182,102 L216,112 L248,96 L246,130 L212,140 L186,130 Z", division: "Kalyana Karnataka", crops: "Paddy, Groundnut, Cotton", soil: "Black & Red Loam", mandi: "Yadgir APMC" },
    { id: "vijayapura", name: "Vijayapura", cx: 146, cy: 96, path: "M112,68 L152,60 L176,58 L170,80 L182,102 L152,126 L116,118 L108,92 Z", division: "Kittur Karnataka", crops: "Grapes, Pomegranate, Maize, Jowar", soil: "Medium-Deep Black", mandi: "Vijayapura APMC" },
    { id: "belagavi", name: "Belagavi", cx: 80, cy: 122, path: "M46,96 L84,78 L112,68 L108,92 L116,118 L102,150 L62,156 L42,130 Z", division: "Kittur Karnataka", crops: "Sugarcane, Maize, Tobacco, Soyabean", soil: "Red Loam & Black", mandi: "Belagavi APMC" },
    { id: "bagalkote", name: "Bagalkote", cx: 132, cy: 138, path: "M108,118 L116,118 L152,126 L160,152 L126,162 L102,150 Z", division: "Kittur Karnataka", crops: "Sugarcane, Maize, Onion, Sunflower", soil: "Black Clay Loam", mandi: "Bagalkote APMC" },
    { id: "raichur", name: "Raichur", cx: 198, cy: 158, path: "M160,152 L186,130 L212,140 L246,130 L238,168 L194,180 L166,172 Z", division: "Kalyana Karnataka", crops: "Paddy, Cotton, Chilli, Groundnut", soil: "Deep Black & Alluvial", mandi: "Raichur APMC" },
    { id: "koppal", name: "Koppal", cx: 156, cy: 182, path: "M126,162 L160,152 L166,172 L186,184 L164,206 L136,194 Z", division: "Kalyana Karnataka", crops: "Paddy, Bajra, Maize, Pomegranate", soil: "Red Sandy & Black", mandi: "Koppal APMC" },
    { id: "gadag", name: "Gadag", cx: 118, cy: 182, path: "M102,150 L126,162 L136,194 L112,208 L96,186 Z", division: "Kittur Karnataka", crops: "Groundnut, Chilli, Cotton, Onion", soil: "Medium Black", mandi: "Gadag APMC" },
    { id: "dharwad", name: "Dharwad", cx: 86, cy: 174, path: "M62,156 L102,150 L96,186 L72,194 L60,174 Z", division: "Kittur Karnataka", crops: "Cotton, Chilli, Mango, Soyabean", soil: "Red & Black Transition", mandi: "Hubballi APMC" },
    { id: "uttara_kannada", name: "Uttara Kannada", cx: 52, cy: 204, path: "M34,156 L62,156 L60,174 L72,194 L72,236 L44,244 L28,204 Z", division: "Coastal / Malnad", crops: "Arecanut, Coconut, Cashew, Spice", soil: "Coastal Laterite", mandi: "Sirsi APMC" },
    { id: "haveri", name: "Haveri", cx: 96, cy: 214, path: "M72,194 L96,186 L112,208 L112,236 L82,240 L72,220 Z", division: "Kittur Karnataka", crops: "Byadgi Chilli, Maize, Cotton", soil: "Red & Medium Black", mandi: "Byadgi / Haveri" },
    { id: "vijayanagara", name: "Vijayanagara", cx: 152, cy: 222, path: "M136,194 L164,206 L176,228 L148,246 L124,234 L128,208 Z", division: "Kalyana Karnataka", crops: "Paddy, Sugarcane, Maize, Banana", soil: "Red Loam & Black", mandi: "Hosapete APMC" },
    { id: "ballari", name: "Ballari", cx: 194, cy: 204, path: "M166,172 L194,180 L226,186 L220,222 L176,228 L164,206 Z", division: "Kalyana Karnataka", crops: "Cotton, Chilli, Paddy, Jowar", soil: "Black & Red Sandy", mandi: "Ballari APMC" },
    { id: "shivamogga", name: "Shivamogga", cx: 78, cy: 262, path: "M44,244 L72,236 L82,240 L104,254 L96,288 L56,286 L42,266 Z", division: "Malnad", crops: "Arecanut, Paddy, Ginger, Pepper", soil: "Red Laterite Loam", mandi: "Shivamogga APMC" },
    { id: "davanagere", name: "Davanagere", cx: 120, cy: 254, path: "M104,254 L112,236 L124,234 L148,246 L142,276 L110,276 Z", division: "Central Karnataka", crops: "Maize, Paddy, Arecanut, Cotton", soil: "Red & Black Loam", mandi: "Davanagere APMC" },
    { id: "chitradurga", name: "Chitradurga", cx: 162, cy: 268, path: "M148,246 L176,228 L194,254 L182,294 L148,292 L142,276 Z", division: "Central Karnataka", crops: "Groundnut, Maize, Onion, Ragi", soil: "Red Sandy & Black", mandi: "Chitradurga APMC" },
    { id: "udupi", name: "Udupi", cx: 46, cy: 304, path: "M34,274 L56,286 L62,318 L42,328 L30,302 Z", division: "Coastal Karnataka", crops: "Coconut, Arecanut, Paddy, Cashew", soil: "Coastal Sandy & Laterite", mandi: "Kundapura / Udupi" },
    { id: "chikkamagaluru", name: "Chikkamagaluru", cx: 88, cy: 304, path: "M56,286 L96,288 L112,296 L108,328 L72,328 L62,318 Z", division: "Malnad", crops: "Coffee, Arecanut, Black Pepper, Cardamom", soil: "Forest & Laterite Loam", mandi: "Chikkamagaluru" },
    { id: "tumakuru", name: "Tumakuru", cx: 158, cy: 318, path: "M138,292 L182,294 L196,324 L172,350 L138,342 L134,312 Z", division: "South Karnataka", crops: "Coconut, Ragi, Groundnut, Arecanut", soil: "Red Loamy & Sandy", mandi: "Tiptur / Tumakuru" },
    { id: "chikkaballapura", name: "Chikkaballapura", cx: 204, cy: 316, path: "M182,294 L218,298 L224,328 L196,334 L186,314 Z", division: "Bengaluru Division", crops: "Grapes, Silk, Potato, Ragi", soil: "Red Sandy Loam", mandi: "Chikkaballapura" },
    { id: "kolar", name: "Kolar", cx: 236, cy: 342, path: "M218,328 L254,328 L260,356 L232,366 L216,350 Z", division: "Bengaluru Division", crops: "Tomato, Mango, Ragi, Vegetables", soil: "Red Loamy", mandi: "Kolar APMC" },
    { id: "bengaluru_rural", name: "Bengaluru Rural", cx: 204, cy: 346, path: "M196,334 L224,328 L216,350 L198,362 L186,348 Z", division: "Bengaluru Division", crops: "Ragi, Grapes, Floriculture, Mango", soil: "Red Clay Loam", mandi: "Doddaballapura" },
    { id: "bengaluru_urban", name: "Bengaluru Urban", cx: 208, cy: 364, path: "M198,354 L218,354 L218,374 L198,374 Z", division: "Bengaluru Division", crops: "Horticulture, Vegetables, Ragi", soil: "Red Loamy", mandi: "Yeshwanthpur APMC" },
    { id: "dakshina_kannada", name: "Dakshina Kannada", cx: 60, cy: 346, path: "M42,328 L62,318 L76,332 L78,366 L50,368 L38,348 Z", division: "Coastal Karnataka", crops: "Arecanut, Coconut, Cashew, Black Pepper, Banana", soil: "Coastal Laterite", mandi: "Mangalore / Puttur / Bantwal" },
    { id: "hassan", name: "Hassan", cx: 108, cy: 344, path: "M76,328 L108,328 L134,328 L130,362 L92,364 L78,348 Z", division: "Old Mysuru", crops: "Coffee, Potato, Maize, Coconut, Pepper", soil: "Red Sandy Loam", mandi: "Hassan / Arsikere" },
    { id: "kodagu", name: "Kodagu", cx: 80, cy: 382, path: "M64,366 L94,364 L100,394 L72,404 L58,384 Z", division: "Malnad", crops: "Coffee, Black Pepper, Cardamom, Coorg Mandarin", soil: "Deep Forest Loam", mandi: "Madikeri / Gonikoppal" },
    { id: "mandya", name: "Mandya", cx: 146, cy: 368, path: "M130,348 L162,350 L166,382 L134,384 L126,366 Z", division: "Old Mysuru", crops: "Sugarcane, Paddy, Ragi, Coconut", soil: "Red & Alluvial", mandi: "Mandya APMC" },
    { id: "ramanagara", name: "Ramanagara", cx: 184, cy: 372, path: "M166,350 L198,354 L198,384 L170,388 L164,368 Z", division: "Bengaluru Division", crops: "Silk Cocoons, Mango, Coconut, Ragi", soil: "Red Sandy Loam", mandi: "Ramanagara / Channapatna" },
    { id: "mysuru", name: "Mysuru", cx: 122, cy: 394, path: "M94,364 L134,384 L144,408 L104,414 L96,394 Z", division: "Old Mysuru", crops: "Paddy, Ragi, Tobacco, Banana, Cotton", soil: "Red Loamy & Black", mandi: "Mysuru APMC" },
    { id: "chamarajanagara", name: "Chamarajanagara", cx: 158, cy: 410, path: "M134,384 L170,388 L184,414 L152,430 L132,414 Z", division: "Old Mysuru", crops: "Turmeric, Banana, Sugarcane, Maize", soil: "Red & Black Loam", mandi: "Chamarajanagara" }
  ];

  function normalizeName(name) {
    return String(name || "").trim().toLowerCase().replace(/\s+/g, " ");
  }

  function findDistrict(name) {
    const target = normalizeName(name);
    if (!target) return null;
    return DISTRICTS.find(d => normalizeName(d.name) === target) ||
           DISTRICTS.find(d => normalizeName(d.name).includes(target) || target.includes(normalizeName(d.name))) ||
           null;
  }

  window.initKarnatakaDistrictMap = function (initialDistrict) {
    const container = document.getElementById("karnatakaMapWidget");
    if (!container) return;

    const saved = localStorage.getItem(STORAGE_KEY);
    const defaultObj = findDistrict(saved) || findDistrict(initialDistrict) || findDistrict("Dakshina Kannada");
    let activeDistrict = defaultObj ? defaultObj.name : "Dakshina Kannada";
    let is3DTilt = true;

    const selectEl = document.getElementById("kaDistrictSelect");
    if (selectEl) {
      selectEl.innerHTML = DISTRICTS
        .slice()
        .sort((a, b) => a.name.localeCompare(b.name))
        .map(d => `<option value="${d.name}">${d.name}</option>`)
        .join("");
      selectEl.value = activeDistrict;
      selectEl.addEventListener("change", () => selectDistrict(selectEl.value, true));
    }

    const tiltBtn = document.getElementById("kaToggle3DBtn");
    const stageEl = document.getElementById("kaMapStage");
    if (tiltBtn && stageEl) {
      tiltBtn.addEventListener("click", () => {
        is3DTilt = !is3DTilt;
        stageEl.classList.toggle("flat-mode", !is3DTilt);
        tiltBtn.innerHTML = is3DTilt
          ? `<i class="fa-solid fa-cube"></i> 3D`
          : `<i class="fa-regular fa-square"></i> 2D`;
      });
    }

    const svg = document.getElementById("kaDistrictSvg");
    const extrudeLayer = document.getElementById("kaExtrudeLayer");
    const surfaceLayer = document.getElementById("kaSurfaceLayer");
    const pinGroup = document.getElementById("kaPinGroup");
    const tooltip = document.getElementById("kaMapTooltip");

    if (!svg || !extrudeLayer || !surfaceLayer) return;

    // Build extruded 3D base + interactive district polygons
    extrudeLayer.innerHTML = DISTRICTS.map(d =>
      `<path d="${d.path}" class="ka-extrude-poly" data-district="${d.name}"></path>`
    ).join("");

    surfaceLayer.innerHTML = DISTRICTS.map(d =>
      `<path d="${d.path}" class="ka-district-poly" data-district="${d.name}" tabindex="0" role="button" aria-label="${d.name} District"></path>`
    ).join("");

    function updateDetails(dObj) {
      const nameEl = document.getElementById("kaSelectedName");
      const divEl = document.getElementById("kaSelectedDivision");
      const cropsEl = document.getElementById("kaSelectedCrops");
      const mandiEl = document.getElementById("kaSelectedMandi");
      const badgeEl = document.getElementById("kaHeroDistrictLabel");

      if (nameEl) nameEl.textContent = dObj.name;
      if (divEl) divEl.textContent = `${dObj.division} · ${dObj.soil}`;
      if (cropsEl) cropsEl.textContent = dObj.crops;
      if (mandiEl) mandiEl.textContent = dObj.mandi;
      if (badgeEl) badgeEl.textContent = dObj.name;
      if (selectEl) selectEl.value = dObj.name;
    }

    function selectDistrict(name, persist) {
      const dObj = findDistrict(name) || DISTRICTS[0];
      activeDistrict = dObj.name;
      if (persist) {
        localStorage.setItem(STORAGE_KEY, activeDistrict);
      }

      surfaceLayer.querySelectorAll(".ka-district-poly").forEach(el => {
        el.classList.toggle("active", el.getAttribute("data-district") === activeDistrict);
      });
      extrudeLayer.querySelectorAll(".ka-extrude-poly").forEach(el => {
        el.classList.toggle("active", el.getAttribute("data-district") === activeDistrict);
      });

      if (pinGroup) {
        const labelX = Math.min(Math.max(dObj.cx, 58), 295);
        const labelY = Math.max(dObj.cy - 22, 20);
        pinGroup.innerHTML = `
          <circle cx="${dObj.cx}" cy="${dObj.cy}" r="11" class="ka-pin-pulse"></circle>
          <circle cx="${dObj.cx}" cy="${dObj.cy}" r="4.5" class="ka-pin-dot"></circle>
          <rect x="${labelX - 48}" y="${labelY - 12}" width="96" height="18" rx="9" class="ka-pin-pill"></rect>
          <text x="${labelX}" y="${labelY}" text-anchor="middle" class="ka-pin-text">${dObj.name}</text>
        `;
      }

      updateDetails(dObj);
    }

    surfaceLayer.querySelectorAll(".ka-district-poly").forEach(poly => {
      const dName = poly.getAttribute("data-district");
      const dObj = findDistrict(dName);

      poly.addEventListener("mouseenter", (e) => {
        if (!tooltip || !dObj) return;
        tooltip.innerHTML = `<strong>${dObj.name}</strong> · ${dObj.division}<br><span style="color:#cbd5e1;font-size:0.68rem;">${dObj.crops}</span>`;
        tooltip.style.display = "block";
      });

      poly.addEventListener("mousemove", (e) => {
        if (!tooltip || !stageEl) return;
        const rect = stageEl.getBoundingClientRect();
        const x = Math.min(e.clientX - rect.left + 12, rect.width - 155);
        const y = Math.max(e.clientY - rect.top - 36, 6);
        tooltip.style.left = `${x}px`;
        tooltip.style.top = `${y}px`;
      });

      poly.addEventListener("mouseleave", () => {
        if (tooltip) tooltip.style.display = "none";
      });

      poly.addEventListener("click", () => selectDistrict(dName, true));
      poly.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          selectDistrict(dName, true);
        }
      });
    });

    selectDistrict(activeDistrict, false);
  };
})();
