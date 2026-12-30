/**
 * KrishiSense - Consolidated Month Date Cards, Daily Sensor Averages & Prediction
 * Powers the Month -> Date Cards -> Day Summary (Averages + Prediction + Activities) flow.
 */
(function () {
  'use strict';

  let dayChartInstance = null;
  const monthDatesCache = new Map();

  const BADGE_STYLES = {
    green:  'background:#dcfce7;color:#166534;border:1px solid #86efac;',
    yellow: 'background:#fef9c3;color:#854d0e;border:1px solid #fde047;',
    orange: 'background:#ffedd5;color:#9a3412;border:1px solid #fdba74;',
    red:    'background:#fee2e2;color:#991b1b;border:1px solid #fca5a5;',
    grey:   'background:#f1f5f9;color:#475569;border:1px solid #cbd5e1;'
  };

  function statusBadge(status, color) {
    const style = BADGE_STYLES[color] || BADGE_STYLES.grey;
    return `<span style="display:inline-flex;align-items:center;gap:4px;padding:3px 9px;border-radius:999px;font-size:0.72rem;font-weight:800;${style}">${escapeHtml(status || 'Insufficient Data')}</span>`;
  }

  function escapeHtml(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function fmtVal(val, unit) {
    if (val === null || val === undefined || isNaN(val)) return '—';
    return `${Number(val).toFixed(1)}${unit ? unit : ''}`;
  }

  function formatNiceDate(dateStr) {
    try {
      const parts = String(dateStr).split('-');
      const d = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
      return d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
    } catch (e) {
      return dateStr;
    }
  }

  async function renderDateCards(monthIdx, monthActivities) {
    const grid = document.getElementById('monthDateCardsGrid');
    if (!grid) return;

    grid.innerHTML = '<div style="grid-column:1/-1;padding:18px;text-align:center;color:#64748b;"><i class="fa-solid fa-spinner fa-spin"></i> Loading dates...</div>';

    const mm = String(monthIdx + 1).padStart(2, '0');
    let sensorDays = {};
    if (monthDatesCache.has(mm)) {
      sensorDays = monthDatesCache.get(mm);
    } else {
      try {
        const res = await fetch(`/api/sensor-reports/month-dates?month=${mm}`);
        if (res.ok) {
          const payload = await res.json();
          sensorDays = payload.days || {};
          monthDatesCache.set(mm, sensorDays);
        }
      } catch (e) {
        sensorDays = {};
      }
    }

    // Group activities by date (1 entry per date)
    const actByDate = {};
    (monthActivities || []).forEach(item => {
      if (!item.date) return;
      if (!actByDate[item.date]) {
        actByDate[item.date] = { total: 0, price: 0, crop: 0, leaf: 0, telemetry: 0 };
      }
      actByDate[item.date].total += 1;
      const cat = (item.category || '').toLowerCase();
      if (actByDate[item.date][cat] !== undefined) {
        actByDate[item.date][cat] += 1;
      }
    });

    // Determine target year from existing records in this month (fallback to current year)
    const allRecordedDates = [...Object.keys(actByDate), ...Object.keys(sensorDays)].sort();
    const targetYear = allRecordedDates.length
      ? Number(allRecordedDates[allRecordedDates.length - 1].slice(0, 4))
      : new Date().getFullYear();

    const daysInMonth = new Date(targetYear, monthIdx + 1, 0).getDate();
    const firstWeekday = new Date(targetYear, monthIdx, 1).getDay(); // 0 = Sunday .. 6 = Saturday
    const monthNamesFull = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
    const weekdays = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

    // Map day-of-month (1..31) -> matching YYYY-MM-DD (preferring targetYear, else latest year with data)
    const dayMap = {};
    for (let d = 1; d <= daysInMonth; d++) {
      const dd = String(d).padStart(2, '0');
      const primaryDate = `${targetYear}-${mm}-${dd}`;
      const matchDate = allRecordedDates.find(dt => dt.endsWith(`-${mm}-${dd}`)) || primaryDate;
      dayMap[d] = matchDate;
    }

    grid.style.display = 'block';
    grid.style.gridTemplateColumns = '';
    grid.style.gap = '';

    const dotColors = { green: '#16a34a', yellow: '#ca8a04', orange: '#ea580c', red: '#dc2626', grey: '#94a3b8' };

    let cellsHtml = '';
    // Leading blank cells for alignment with day of week
    for (let blank = 0; blank < firstWeekday; blank++) {
      cellsHtml += `<div style="min-height:78px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;opacity:0.45;"></div>`;
    }

    for (let d = 1; d <= daysInMonth; d++) {
      const dStr = dayMap[d];
      const act = actByDate[dStr] || { total: 0 };
      const sen = sensorDays[dStr] || null;
      const hasData = act.total > 0 || (sen && sen.total_readings > 0);
      const colIdx = (firstWeekday + d - 1) % 7;
      const isWeekend = (colIdx === 0 || colIdx === 6);
      const numColor = hasData ? '#0a3d24' : (isWeekend ? '#dc2626' : '#0f172a');
      const dotColor = sen ? (dotColors[sen.health_color] || '#94a3b8') : (act.total > 0 ? '#10b981' : 'transparent');

      let badgeTxt = '';
      if (sen && sen.total_readings > 0 && act.total > 0) {
        badgeTxt = `${sen.total_readings} · ${act.total} act`;
      } else if (sen && sen.total_readings > 0) {
        badgeTxt = `${sen.total_readings} sens`;
      } else if (act.total > 0) {
        badgeTxt = `${act.total} act`;
      }

      cellsHtml += `
        <button type="button"
          onclick="selectDateFilter('${escapeHtml(dStr)}')"
          title="View report & activities for ${escapeHtml(dStr)}"
          style="min-height:78px;padding:8px 6px;border-radius:10px;cursor:pointer;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;transition:transform 0.15s, box-shadow 0.15s;border:1px solid ${hasData ? '#86efac' : '#e2e8f0'};background:${hasData ? '#f0fdf4' : '#ffffff'};"
          onmouseover="this.style.boxShadow='0 6px 14px rgba(10,61,36,0.12)';this.style.transform='translateY(-2px)'"
          onmouseout="this.style.boxShadow='none';this.style.transform='none'">
          <div style="display:flex;align-items:center;gap:4px;">
            ${hasData ? `<span style="width:7px;height:7px;border-radius:50%;background:${dotColor};display:inline-block;"></span>` : ''}
            <span style="font-size:1.3rem;font-weight:900;line-height:1;color:${numColor};">${d}</span>
          </div>
          ${badgeTxt ? `<span style="font-size:0.65rem;font-weight:700;color:#15803d;background:#dcfce7;padding:1px 6px;border-radius:999px;white-space:nowrap;">${escapeHtml(badgeTxt)}</span>` : ''}
        </button>`;
    }

    grid.innerHTML = `
      <div style="border:1px solid #e2e8f0;border-radius:16px;overflow:hidden;background:#ffffff;box-shadow:0 8px 24px rgba(15,23,42,0.06);">
        <div style="background:linear-gradient(135deg,#0a3d24,#15803d);color:#ffffff;padding:12px 18px;display:flex;justify-content:space-between;align-items:center;">
          <span style="font-size:1.05rem;font-weight:800;letter-spacing:0.01em;"><i class="fa-regular fa-calendar"></i> ${monthNamesFull[monthIdx]} ${targetYear}</span>
          <span style="font-size:0.75rem;opacity:0.9;">Click any date to view report &amp; activities</span>
        </div>
        <div style="padding:12px;">
          <div style="display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:8px;margin-bottom:8px;text-align:center;">
            ${weekdays.map((w, i) => `<div style="font-size:0.72rem;font-weight:800;text-transform:uppercase;color:${(i === 0 || i === 6) ? '#dc2626' : '#475569'};padding:4px 0;">${w.slice(0, 3)}<span class="cal-day-full"></span></div>`).join('')}
          </div>
          <div style="display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:8px;">
            ${cellsHtml}
          </div>
        </div>
      </div>`;
  }

  async function loadDayPanel(dateStr, dayActivities) {
    const titleEl = document.getElementById('daySummaryTitle');
    const subEl = document.getElementById('daySummarySub');
    const contentEl = document.getElementById('daySummaryContent');
    if (!contentEl) return;

    if (titleEl) titleEl.textContent = `${formatNiceDate(dateStr)} — Day Summary, Sensor Averages & Prediction`;
    if (subEl) subEl.textContent = `${(dayActivities || []).length} recorded farming ${(dayActivities || []).length === 1 ? 'activity' : 'activities'} on ${dateStr}`;

    contentEl.innerHTML = '<div style="padding:16px;text-align:center;color:#64748b;"><i class="fa-solid fa-spinner fa-spin"></i> Calculating daily sensor averages &amp; prediction...</div>';

    try {
      const res = await fetch(`/api/sensor-reports/daily?date=${encodeURIComponent(dateStr)}`);
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Could not load daily sensor summary');
      renderDayPanelContent(data, dayActivities || [], contentEl);
    } catch (err) {
      contentEl.innerHTML = `<div style="padding:14px;color:#b91c1c;font-weight:700;"><i class="fa-solid fa-triangle-exclamation"></i> ${escapeHtml(err.message)}</div>`;
    }
  }

  function renderDayPanelContent(data, dayActivities, container) {
    const pred = data.prediction || {};
    const sensors = data.sensors || {};
    const keys = ['moisture_pct', 'air_temp_c', 'humidity_pct', 'soil_temp_c', 'ph'];
    const recs = data.recommendations || [];

    const sensorCardsHtml = data.total_readings > 0
      ? keys.map(k => {
          const s = sensors[k];
          if (!s) return '';
          return `
            <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;padding:12px;">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:6px;">
                <span style="font-size:0.8rem;font-weight:800;color:#0f172a;">${escapeHtml(s.label)}</span>
                ${statusBadge(s.status, s.color)}
              </div>
              <div style="font-size:1.3rem;font-weight:800;color:#0a3d24;">
                ${fmtVal(s.avg, ' ' + s.unit)}
                <span style="font-size:0.7rem;font-weight:600;color:#64748b;">avg</span>
              </div>
              <div style="font-size:0.73rem;color:#475569;margin-top:4px;">
                Min: <strong>${fmtVal(s.min, s.unit)}</strong> · Max: <strong>${fmtVal(s.max, s.unit)}</strong>
              </div>
            </div>`;
        }).join('')
      : `<div style="grid-column:1/-1;padding:14px;text-align:center;color:#64748b;background:#f8fafc;border-radius:12px;border:1px dashed #cbd5e1;">No IoT sensor readings were recorded on ${escapeHtml(data.summary_date)}.</div>`;

    let uptimeTxt = data.total_readings > 0 ? 'Active' : 'No readings';
    if (data.uptime_minutes !== null && data.uptime_minutes !== undefined) {
      const h = Math.floor(data.uptime_minutes / 60);
      const m = Math.round(data.uptime_minutes % 60);
      uptimeTxt = h > 0 ? `${h}h ${m}m` : `${m}m`;
    }

    container.innerHTML = `
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin-bottom:14px;">
        <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;padding:10px 12px;">
          <div style="font-size:0.68rem;font-weight:800;color:#64748b;text-transform:uppercase;">Plant Health Status</div>
          <div style="margin-top:5px;">${statusBadge(data.overall_status, data.health_color)}</div>
        </div>
        <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;padding:10px 12px;">
          <div style="font-size:0.68rem;font-weight:800;color:#64748b;text-transform:uppercase;">Sensor Readings</div>
          <div style="font-size:1.2rem;font-weight:800;color:#0a3d24;margin-top:3px;">${Number(data.total_readings || 0).toLocaleString()}</div>
        </div>
        <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;padding:10px 12px;">
          <div style="font-size:0.68rem;font-weight:800;color:#64748b;text-transform:uppercase;">Day Activities</div>
          <div style="font-size:1.2rem;font-weight:800;color:#0a3d24;margin-top:3px;">${dayActivities.length}</div>
        </div>
        <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;padding:10px 12px;">
          <div style="font-size:0.68rem;font-weight:800;color:#64748b;text-transform:uppercase;">Monitoring Uptime</div>
          <div style="font-size:0.95rem;font-weight:700;color:#0f172a;margin-top:5px;">${escapeHtml(uptimeTxt)}</div>
        </div>
      </div>

      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin-bottom:14px;">
        <div style="background:#f0fdf4;border:1px solid #bbf7d0;border-radius:12px;padding:12px 14px;">
          <div style="font-size:0.74rem;font-weight:800;color:#166534;text-transform:uppercase;margin-bottom:4px;">
            <i class="fa-solid fa-wand-magic-sparkles"></i> Helpful Prediction &amp; Outlook
          </div>
          <div style="font-size:0.9rem;font-weight:800;color:#0f172a;margin-bottom:4px;">${escapeHtml(pred.headline || 'Field Outlook')}</div>
          <p style="margin:0;font-size:0.82rem;color:#1e293b;">${escapeHtml(pred.guidance || data.summary_text || '')}</p>
        </div>
        <div style="background:#fffbeb;border:1px solid #fde68a;border-radius:12px;padding:12px 14px;">
          <div style="font-size:0.74rem;font-weight:800;color:#92400e;text-transform:uppercase;margin-bottom:4px;">
            <i class="fa-solid fa-lightbulb"></i> Recommended Actions
          </div>
          <ul style="margin:0;padding-left:16px;font-size:0.82rem;color:#1e293b;">
            ${recs.map(r => `<li style="margin-bottom:3px;">${escapeHtml(r)}</li>`).join('')}
          </ul>
        </div>
      </div>

      <div style="font-size:0.76rem;font-weight:800;color:#475569;text-transform:uppercase;margin-bottom:8px;">
        Average Sensor Values for ${escapeHtml(formatNiceDate(data.summary_date))}
      </div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:10px;margin-bottom:14px;">
        ${sensorCardsHtml}
      </div>

      ${(data.series && data.series.length) ? `
        <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;padding:12px;">
          <div style="font-size:0.76rem;font-weight:800;color:#0f172a;margin-bottom:6px;">Daily Sensor Activity Graph</div>
          <div style="height:190px;"><canvas id="dayPanelSensorChart"></canvas></div>
        </div>` : ''}
    `;

    if (data.series && data.series.length) {
      renderDayChart(data.series);
    }
  }

  function renderDayChart(series) {
    const canvas = document.getElementById('dayPanelSensorChart');
    if (!canvas || typeof Chart === 'undefined') return;
    if (dayChartInstance) {
      dayChartInstance.destroy();
      dayChartInstance = null;
    }
    dayChartInstance = new Chart(canvas.getContext('2d'), {
      type: 'line',
      data: {
        labels: series.map(p => p.time),
        datasets: [
          { label: 'Soil Moisture (%)', data: series.map(p => p.moisture_pct), borderColor: '#10b981', tension: 0.3, pointRadius: 1.5 },
          { label: 'Air Temp (°C)', data: series.map(p => p.air_temp_c), borderColor: '#f59e0b', tension: 0.3, pointRadius: 1.5 },
          { label: 'Humidity (%)', data: series.map(p => p.humidity_pct), borderColor: '#0284c7', tension: 0.3, pointRadius: 1.5 }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: { legend: { position: 'bottom', labels: { boxWidth: 10, font: { size: 11 } } } }
      }
    });
  }

  window.KrishiMonthDates = {
    renderDateCards,
    loadDayPanel
  };
})();
