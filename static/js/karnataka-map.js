/**
 * KrishiSense - Karnataka Shaded-Relief Location Map
 * Supports Live GPS geolocation and user-entered location detection
 * with a calibrated dot marker on Karnataka's topographical map.
 */
(function () {
  const STORAGE_KEY = "krishisense_user_location_v2";

  // Exact pixel-calibrated Karnataka geographic bounding box for static/img/karnataka-relief-map.jpg (588x864)
  const BOUNDS = {
    latMax: 18.46,
    latMin: 11.88,
    lonMin: 74.05,
    lonMax: 78.66,
    padLeft: 4.08,
    padRight: 96.43,
    padTop: 2.78,
    padBottom: 99.88
  };

  const LOCATIONS = [
    { name: "Dakshina Kannada", aliases: ["mangalore", "mangaluru", "puttur", "bantwal", "belthangady", "moodbidri", "sullia", "uppinangady"], lat: 12.87, lon: 75.05, division: "Coastal Karnataka", crops: "Arecanut, Coconut, Cashew, Black Pepper, Banana", mandi: "Mangalore / Puttur / Bantwal" },
    { name: "Puttur", aliases: ["puttur"], lat: 12.76, lon: 75.20, division: "Dakshina Kannada", crops: "Arecanut, Coconut, Black Pepper, Cocoa", mandi: "Puttur APMC" },
    { name: "Mangalore", aliases: ["mangalore", "mangaluru"], lat: 12.91, lon: 74.86, division: "Dakshina Kannada", crops: "Arecanut, Coconut, Cashew, Paddy", mandi: "Mangalore APMC" },
    { name: "Udupi", aliases: ["kundapura", "karkala", "manipal"], lat: 13.34, lon: 74.75, division: "Coastal Karnataka", crops: "Coconut, Arecanut, Paddy, Cashew", mandi: "Kundapura / Udupi" },
    { name: "Uttara Kannada", aliases: ["karwar", "sirsi", "kumta", "bhatkal"], lat: 14.62, lon: 74.65, division: "Coastal / Malnad", crops: "Arecanut, Coconut, Cashew, Spice", mandi: "Sirsi APMC" },
    { name: "Bengaluru Urban", aliases: ["bengaluru", "bangalore", "yeshwanthpur"], lat: 12.97, lon: 77.59, division: "Bengaluru Division", crops: "Horticulture, Vegetables, Ragi", mandi: "Yeshwanthpur APMC" },
    { name: "Bengaluru Rural", aliases: ["doddaballapura", "devanahalli", "nelamangala"], lat: 13.28, lon: 77.55, division: "Bengaluru Division", crops: "Ragi, Grapes, Floriculture, Mango", mandi: "Doddaballapura" },
    { name: "Mysuru", aliases: ["mysore", "nanjangud", "hunsur"], lat: 12.30, lon: 76.64, division: "Old Mysuru", crops: "Paddy, Ragi, Tobacco, Banana, Cotton", mandi: "Mysuru APMC" },
    { name: "Mandya", aliases: ["maddur", "pandavapura", "srirangapatna"], lat: 12.52, lon: 76.90, division: "Old Mysuru", crops: "Sugarcane, Paddy, Ragi, Coconut", mandi: "Mandya APMC" },
    { name: "Hassan", aliases: ["arsikere", "channarayapatna", "sakleshpur"], lat: 13.00, lon: 76.10, division: "Old Mysuru", crops: "Coffee, Potato, Maize, Coconut, Pepper", mandi: "Hassan / Arsikere" },
    { name: "Kodagu", aliases: ["madikeri", "coorg", "virajpet", "gonikoppal"], lat: 12.42, lon: 75.74, division: "Malnad", crops: "Coffee, Black Pepper, Cardamom, Mandarin", mandi: "Madikeri / Gonikoppal" },
    { name: "Chikkamagaluru", aliases: ["chikmagalur", "kadur", "tarikere"], lat: 13.32, lon: 75.77, division: "Malnad", crops: "Coffee, Arecanut, Black Pepper, Cardamom", mandi: "Chikkamagaluru APMC" },
    { name: "Shivamogga", aliases: ["shimoga", "bhadravati", "sagara", "thirthahalli"], lat: 13.93, lon: 75.57, division: "Malnad", crops: "Arecanut, Paddy, Ginger, Pepper", mandi: "Shivamogga APMC" },
    { name: "Tumakuru", aliases: ["tumkur", "tiptur", "sira", "gubbi"], lat: 13.34, lon: 77.10, division: "South Karnataka", crops: "Coconut, Ragi, Groundnut, Arecanut", mandi: "Tiptur / Tumakuru" },
    { name: "Chitradurga", aliases: ["challakere", "hiriyur", "hosadurga"], lat: 14.23, lon: 76.40, division: "Central Karnataka", crops: "Groundnut, Maize, Onion, Ragi", mandi: "Chitradurga APMC" },
    { name: "Davanagere", aliases: ["harihar", "channagiri", "jagalur"], lat: 14.46, lon: 75.92, division: "Central Karnataka", crops: "Maize, Paddy, Arecanut, Cotton", mandi: "Davanagere APMC" },
    { name: "Haveri", aliases: ["byadgi", "ranebennur", "shiggaon"], lat: 14.79, lon: 75.40, division: "Kittur Karnataka", crops: "Byadgi Chilli, Maize, Cotton", mandi: "Byadgi / Haveri" },
    { name: "Dharwad", aliases: ["hubballi", "hubli", "kalghatgi"], lat: 15.46, lon: 75.01, division: "Kittur Karnataka", crops: "Cotton, Chilli, Mango, Soyabean", mandi: "Hubballi APMC" },
    { name: "Gadag", aliases: ["mundargi", "ron", "shirhatti"], lat: 15.43, lon: 75.63, division: "Kittur Karnataka", crops: "Groundnut, Chilli, Cotton, Onion", mandi: "Gadag APMC" },
    { name: "Belagavi", aliases: ["belgaum", "gokak", "athani", "chikkodi"], lat: 15.85, lon: 74.50, division: "Kittur Karnataka", crops: "Sugarcane, Maize, Tobacco, Soyabean", mandi: "Belagavi APMC" },
    { name: "Bagalkote", aliases: ["bagalkot", "jamkhandi", "mudhol"], lat: 16.18, lon: 75.70, division: "Kittur Karnataka", crops: "Sugarcane, Maize, Onion, Sunflower", mandi: "Bagalkote APMC" },
    { name: "Vijayapura", aliases: ["bijapur", "indi", "sindagi"], lat: 16.83, lon: 75.71, division: "Kittur Karnataka", crops: "Grapes, Pomegranate, Maize, Jowar", mandi: "Vijayapura APMC" },
    { name: "Kalaburagi", aliases: ["gulbarga", "aland", "sedam"], lat: 17.33, lon: 76.83, division: "Kalyana Karnataka", crops: "Red Gram (Tur), Bengal Gram, Cotton", mandi: "Kalaburagi APMC" },
    { name: "Bidar", aliases: ["basavakalyan", "bhalki", "humnabad"], lat: 17.91, lon: 77.52, division: "Kalyana Karnataka", crops: "Tur Dal, Sugarcane, Jowar", mandi: "Bidar APMC" },
    { name: "Yadgir", aliases: ["shahapur", "shorapur"], lat: 16.77, lon: 77.14, division: "Kalyana Karnataka", crops: "Paddy, Groundnut, Cotton", mandi: "Yadgir APMC" },
    { name: "Raichur", aliases: ["sindhanur", "manvi", "lingasugur"], lat: 16.21, lon: 77.36, division: "Kalyana Karnataka", crops: "Paddy, Cotton, Chilli, Groundnut", mandi: "Raichur APMC" },
    { name: "Koppal", aliases: ["gangavathi", "kushtagi", "yelburga"], lat: 15.35, lon: 76.15, division: "Kalyana Karnataka", crops: "Paddy, Bajra, Maize, Pomegranate", mandi: "Koppal APMC" },
    { name: "Ballari", aliases: ["bellary", "siruguppa", "sandur"], lat: 15.14, lon: 76.92, division: "Kalyana Karnataka", crops: "Cotton, Chilli, Paddy, Jowar", mandi: "Ballari APMC" },
    { name: "Vijayanagara", aliases: ["hosapete", "hospet", "kudligi"], lat: 15.27, lon: 76.39, division: "Kalyana Karnataka", crops: "Paddy, Sugarcane, Maize, Banana", mandi: "Hosapete APMC" },
    { name: "Chikkaballapura", aliases: ["chikballapur", "gauribidanur", "chintamani"], lat: 13.43, lon: 77.73, division: "Bengaluru Division", crops: "Grapes, Silk, Potato, Ragi", mandi: "Chikkaballapura" },
    { name: "Kolar", aliases: ["malur", "mulbagal", "bangarpet", "kgf"], lat: 13.14, lon: 78.13, division: "Bengaluru Division", crops: "Tomato, Mango, Ragi, Vegetables", mandi: "Kolar APMC" },
    { name: "Ramanagara", aliases: ["channapatna", "kanakapura", "magadi"], lat: 12.72, lon: 77.28, division: "Bengaluru Division", crops: "Silk Cocoons, Mango, Coconut, Ragi", mandi: "Ramanagara APMC" },
    { name: "Chamarajanagara", aliases: ["kollegal", "gundlupet", "yelandur"], lat: 11.92, lon: 76.94, division: "Old Mysuru", crops: "Turmeric, Banana, Sugarcane, Maize", mandi: "Chamarajanagara" }
  ];

  function norm(s) {
    return String(s || "").trim().toLowerCase().replace(/\s+/g, " ");
  }

  function findLocationByName(query) {
    const q = norm(query);
    if (!q) return null;
    return (
      LOCATIONS.find(l => norm(l.name) === q) ||
      LOCATIONS.find(l => (l.aliases || []).some(a => a === q)) ||
      LOCATIONS.find(l => norm(l.name).includes(q) || (l.aliases || []).some(a => a.includes(q))) ||
      null
    );
  }

  function findNearestLocation(lat, lon) {
    let best = LOCATIONS[0];
    let bestDist = Infinity;
    LOCATIONS.forEach(loc => {
      const d = Math.hypot(loc.lat - lat, loc.lon - lon);
      if (d < bestDist) {
        bestDist = d;
        best = loc;
      }
    });
    return best;
  }

  function latLonToPct(lat, lon) {
    const clampedLat = Math.min(Math.max(lat, BOUNDS.latMin), BOUNDS.latMax);
    const clampedLon = Math.min(Math.max(lon, BOUNDS.lonMin), BOUNDS.lonMax);
    const xRatio = (clampedLon - BOUNDS.lonMin) / (BOUNDS.lonMax - BOUNDS.lonMin);
    const yRatio = (BOUNDS.latMax - clampedLat) / (BOUNDS.latMax - BOUNDS.latMin);
    return {
      left: BOUNDS.padLeft + xRatio * (BOUNDS.padRight - BOUNDS.padLeft),
      top: BOUNDS.padTop + yRatio * (BOUNDS.padBottom - BOUNDS.padTop)
    };
  }

  function pctToLatLon(leftPct, topPct) {
    const xRatio = Math.min(Math.max((leftPct - BOUNDS.padLeft) / (BOUNDS.padRight - BOUNDS.padLeft), 0), 1);
    const yRatio = Math.min(Math.max((topPct - BOUNDS.padTop) / (BOUNDS.padBottom - BOUNDS.padTop), 0), 1);
    return {
      lat: BOUNDS.latMax - yRatio * (BOUNDS.latMax - BOUNDS.latMin),
      lon: BOUNDS.lonMin + xRatio * (BOUNDS.lonMax - BOUNDS.lonMin)
    };
  }

  window.initKarnatakaDistrictMap = function (initialDistrict) {
    const widget = document.getElementById("karnatakaMapWidget");
    if (!widget) return;

    const dotEl = document.getElementById("kaLocationDot");
    const dotLabelEl = document.getElementById("kaDotLabel");
    const inputEl = document.getElementById("kaLocationInput");
    const listEl = document.getElementById("kaLocationList");
    const searchBtn = document.getElementById("kaSearchBtn");
    const gpsBtn = document.getElementById("kaLiveGpsBtn");
    const statusEl = document.getElementById("kaMapStatus");
    const mapFrame = document.getElementById("kaReliefFrame");

    if (listEl) {
      const options = [];
      LOCATIONS.forEach(l => {
        options.push(`<option value="${l.name}">`);
        (l.aliases || []).forEach(a => {
          const cap = a.charAt(0).toUpperCase() + a.slice(1);
          options.push(`<option value="${cap}">`);
        });
      });
      listEl.innerHTML = Array.from(new Set(options)).join("");
    }

    function setStatus(msg, isErr) {
      if (!statusEl) return;
      statusEl.textContent = msg;
      statusEl.style.color = isErr ? "#fca5a5" : "#a7f3d0";
    }

    function plotPin(label, lat, lon, metaLoc, sourceTag, persist) {
      const pos = latLonToPct(lat, lon);
      if (dotEl) {
        dotEl.style.left = pos.left.toFixed(2) + "%";
        dotEl.style.top = pos.top.toFixed(2) + "%";
        dotEl.style.display = "block";
      }
      if (dotLabelEl) {
        dotLabelEl.textContent = label;
      }

      const nearest = metaLoc || findNearestLocation(lat, lon);
      const nameEl = document.getElementById("kaSelectedName");
      const divEl = document.getElementById("kaSelectedDivision");
      const cropsEl = document.getElementById("kaSelectedCrops");
      const mandiEl = document.getElementById("kaSelectedMandi");
      const coordsEl = document.getElementById("kaSelectedCoords");
      const badgeEl = document.getElementById("kaHeroDistrictLabel");

      if (nameEl) nameEl.textContent = label;
      if (divEl) divEl.textContent = nearest.division;
      if (cropsEl) cropsEl.textContent = nearest.crops;
      if (mandiEl) mandiEl.textContent = nearest.mandi;
      if (coordsEl) coordsEl.textContent = `${lat.toFixed(2)}°N, ${lon.toFixed(2)}°E (${sourceTag})`;
      if (badgeEl) badgeEl.textContent = label;
      if (inputEl && sourceTag !== "Typing") inputEl.value = label;

      if (persist) {
        localStorage.setItem(STORAGE_KEY, JSON.stringify({ label, lat, lon, sourceTag }));
      }
    }

    function handleSearch() {
      const raw = (inputEl ? inputEl.value : "").trim();
      if (!raw) return;
      const match = findLocationByName(raw);
      if (match) {
        plotPin(match.name, match.lat, match.lon, match, "Entered", true);
        setStatus(`Pinned ${match.name}`, false);
        return;
      }

      // Fallback: geocode custom Karnataka town/village via Nominatim
      setStatus(`Searching "${raw}" in Karnataka...`, false);
      fetch(`https://nominatim.openstreetmap.org/search?format=json&limit=1&q=${encodeURIComponent(raw + ", Karnataka, India")}`)
        .then(r => r.json())
        .then(results => {
          if (results && results.length > 0) {
            const lat = parseFloat(results[0].lat);
            const lon = parseFloat(results[0].lon);
            if (lat >= BOUNDS.latMin - 0.5 && lat <= BOUNDS.latMax + 0.5 && lon >= BOUNDS.lonMin - 0.5 && lon <= BOUNDS.lonMax + 0.5) {
              const nearest = findNearestLocation(lat, lon);
              plotPin(raw, lat, lon, nearest, "Entered", true);
              setStatus(`Pinned ${raw} (near ${nearest.name})`, false);
              return;
            }
          }
          setStatus(`"${raw}" not found in Karnataka. Try a district or town.`, true);
        })
        .catch(() => {
          setStatus(`Could not look up "${raw}". Try a Karnataka district name.`, true);
        });
    }

    function applyDetectedCoords(lat, lon, sourceLabel, customCity) {
      const inKa = lat >= BOUNDS.latMin - 0.5 && lat <= BOUNDS.latMax + 0.5 && lon >= BOUNDS.lonMin - 0.5 && lon <= BOUNDS.lonMax + 0.5;
      const nearest = findNearestLocation(lat, lon);
      if (inKa) {
        const display = customCity ? `${customCity} (${nearest.name})` : nearest.name;
        plotPin(display, lat, lon, nearest, sourceLabel, true);
        setStatus(`${sourceLabel}: ${display}`, false);
      } else {
        plotPin(nearest.name, nearest.lat, nearest.lon, nearest, "Nearest KA", false);
        setStatus(`Detected ${customCity || (lat.toFixed(2) + "," + lon.toFixed(2))} (outside KA); nearest: ${nearest.name}`, false);
      }
    }

    function fallbackIpLocation() {
      setStatus("Browser GPS unavailable — detecting via network...", false);
      fetch("https://ipwho.is/")
        .then(r => r.json())
        .then(d => {
          if (gpsBtn) gpsBtn.disabled = false;
          if (d && d.success && typeof d.latitude === "number" && typeof d.longitude === "number") {
            applyDetectedCoords(d.latitude, d.longitude, "Network Location", d.city || "");
          } else {
            setStatus("Could not auto-detect location. Please enter your city/district above.", true);
          }
        })
        .catch(() => {
          if (gpsBtn) gpsBtn.disabled = false;
          setStatus("Location detection blocked. Please type your Karnataka city/district above.", true);
        });
    }

    function handleLiveGPS() {
      if (gpsBtn) gpsBtn.disabled = true;
      if (!navigator.geolocation) {
        fallbackIpLocation();
        return;
      }
      setStatus("Detecting live location...", false);
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          if (gpsBtn) gpsBtn.disabled = false;
          applyDetectedCoords(pos.coords.latitude, pos.coords.longitude, "Live GPS", "");
        },
        () => {
          fallbackIpLocation();
        },
        { enableHighAccuracy: true, timeout: 5000, maximumAge: 60000 }
      );
    }

    if (searchBtn) searchBtn.addEventListener("click", handleSearch);
    if (inputEl) {
      inputEl.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          handleSearch();
        }
      });
      inputEl.addEventListener("change", () => {
        const match = findLocationByName(inputEl.value);
        if (match) handleSearch();
      });
    }
    if (gpsBtn) gpsBtn.addEventListener("click", handleLiveGPS);

    if (mapFrame) {
      mapFrame.addEventListener("click", (e) => {
        const rect = mapFrame.getBoundingClientRect();
        const leftPct = ((e.clientX - rect.left) / rect.width) * 100;
        const topPct = ((e.clientY - rect.top) / rect.height) * 100;
        const coords = pctToLatLon(leftPct, topPct);
        const nearest = findNearestLocation(coords.lat, coords.lon);
        plotPin(nearest.name, coords.lat, coords.lon, nearest, "Map Pin", true);
        setStatus(`Selected ${nearest.name}`, false);
      });
    }

    // Initial load: saved location -> profile/activity district -> auto-try silent GPS if allowed
    try {
      const savedRaw = localStorage.getItem(STORAGE_KEY);
      if (savedRaw) {
        const s = JSON.parse(savedRaw);
        if (s && s.lat && s.lon && s.label) {
          plotPin(s.label, s.lat, s.lon, findLocationByName(s.label), s.sourceTag || "Saved", false);
          return;
        }
      }
    } catch (e) {}

    const initLoc = findLocationByName(initialDistrict) || LOCATIONS[0];
    plotPin(initLoc.name, initLoc.lat, initLoc.lon, initLoc, "Profile", false);
  };
})();
