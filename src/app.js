(function () {
  const DATA = window.__APP_DATA__ || { states: [] };
  const FIRMS = DATA.firms || { status: 'awaiting_key', states: {}, totalDetections: 0 };
  const stateByCode = Object.fromEntries(DATA.states.map(s => [s.code, s]));
  const featuredStates = DATA.states.filter(s => s.featured);

  let activeLayer = 'lawStatus';
  let selectedCode = window.__DEFAULT_STATE__ || 'LA';

  // Live NWS state alert map: { [stateCode]: { level: 'fire'|'storm'|'advisory'|'clear', alerts: [...] } }
  const nwsAlertsByState = {};
  let nwsAlertsLoaded = false;
  let nwsAlertsError = null;

  const LEGENDS = {
    lawStatus: [
      ['c-mandatory', 'Mandatory Discount Law'],
      ['c-disclosure', 'Risk Model / Disclosure Law'],
      ['c-permissive', 'Permissive / Carrier-Filed'],
      ['c-none', 'No Statewide Mandate']
    ],
    grantStatus: [
      ['c-open', 'Active Grant Program'],
      ['c-lottery', 'Lottery / Periodic Windows'],
      ['c-pending', 'Enacted / In Development'],
      ['c-paused', 'Paused / Funding Gap'],
      ['c-none', 'No Statewide Grant']
    ],
    hazard: [
      ['c-wind', 'Hurricane / High Wind'],
      ['c-wildfire', 'Wildfire'],
      ['c-hail', 'Severe Hail / Convective Storm']
    ],
    liveAlert: [
      ['c-fire', 'Red Flag / Fire Weather Alert'],
      ['c-storm', 'Hurricane / High Wind / Severe Storm'],
      ['c-advisory', 'Wind Advisory / Other Weather Alert'],
      ['c-clear', 'No Active Fire/Wind/Storm Alert']
    ],
    firmsSat: [
      ['c-sat-high', 'High Activity (≥40 or FRP ≥50 MW / ≥5 High-Conf)'],
      ['c-sat-elevated', 'Elevated (10–39 or FRP ≥20 MW / High-Conf)'],
      ['c-sat-low', 'Low Activity (1–9 Nominal Detections)'],
      ['c-sat-none', '0 Detections (24h VIIRS 375m)']
    ]
  };

  // Anderson (1982) / Albini (1976) Standard Fire Behavior Fuel Models
  // Loads in tons/acre; SAV in 1/ft; depth in ft; mx as decimal fraction
  const TPA_TO_LBFT2 = 2000 / 43560;
  const FUEL_MODELS = {
    FM1: { name: 'FM1 — Short Grass (1 ft, dry pasture/WUI lawn)', w1: 0.74, w10: 0, w100: 0, wlive: 0, sav1: 3500, depth: 1.0, mx: 0.12, waf: 0.40 },
    FM2: { name: 'FM2 — Timber Grass & Open Understory', w1: 2.00, w10: 1.00, w100: 0.50, wlive: 0.50, sav1: 3000, depth: 1.0, mx: 0.15, waf: 0.30 },
    FM4: { name: 'FM4 — Chaparral / Dense Brush (6 ft)', w1: 5.01, w10: 4.01, w100: 2.00, wlive: 5.01, sav1: 2000, depth: 6.0, mx: 0.20, waf: 0.40 },
    FM5: { name: 'FM5 — Light Brush / Shrubs (2 ft)', w1: 1.00, w10: 0.50, w100: 0, wlive: 2.00, sav1: 2000, depth: 2.0, mx: 0.20, waf: 0.40 },
    FM8: { name: 'FM8 — Closed Timber Litter (Compact)', w1: 1.50, w10: 1.00, w100: 2.50, wlive: 0, sav1: 2000, depth: 0.2, mx: 0.30, waf: 0.20 },
    FM9: { name: 'FM9 — Long-Needle Pine / Hardwood Litter', w1: 2.92, w10: 0.41, w100: 0.15, wlive: 0, sav1: 2500, depth: 0.2, mx: 0.25, waf: 0.25 }
  };

  const fmtUSD = n => {
    const sign = n < 0 ? '-' : '';
    return sign + '$' + Math.abs(Math.round(n)).toLocaleString('en-US');
  };

  const fmtPct = n => (n * 100).toFixed(1) + '%';

  function escHtml(str) {
    return String(str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  /* ---------- 0. BROWSER-SIDE NOAA / NWS PUBLIC API (CORS-SAFE, ZERO BACKEND) ---------- */
  // Note: Do NOT set a custom User-Agent header in browser fetch(); api.weather.gov
  // CORS preflight rejects custom User-Agent headers, while Accept: application/geo+json is CORS-safelisted.
  const NWS_CACHE_TTL_MS = 10 * 60 * 1000; // 10 minutes

  function cacheGet(key) {
    try {
      const raw = sessionStorage.getItem(key);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (Date.now() - parsed.ts > NWS_CACHE_TTL_MS) return null;
      return parsed.val;
    } catch (_) {
      return null;
    }
  }

  function cacheSet(key, val) {
    try {
      sessionStorage.setItem(key, JSON.stringify({ ts: Date.now(), val }));
    } catch (_) { /* ignore quota */ }
  }

  async function fetchNwsJson(url) {
    const cached = cacheGet('nws:' + url);
    if (cached) return cached;
    const res = await fetch(url, { headers: { Accept: 'application/geo+json' } });
    if (!res.ok) throw new Error(`NWS HTTP ${res.status}`);
    const json = await res.json();
    cacheSet('nws:' + url, json);
    return json;
  }

  function classifyNwsEvent(eventName) {
    const e = (eventName || '').toLowerCase();
    if (e.includes('red flag') || e.includes('fire weather') || e.includes('fire warning') || e.includes('extreme fire')) {
      return 'fire';
    }
    if (
      e.includes('hurricane') ||
      e.includes('tropical storm') ||
      e.includes('tornado') ||
      e.includes('extreme wind') ||
      e.includes('high wind warning') ||
      e.includes('severe thunderstorm warning')
    ) {
      return 'storm';
    }
    if (
      e.includes('wind') ||
      e.includes('severe thunderstorm watch') ||
      e.includes('tornado watch') ||
      e.includes('hurricane watch') ||
      e.includes('gale') ||
      e.includes('hail')
    ) {
      return 'advisory';
    }
    return null;
  }

  const LEVEL_RANK = { clear: 0, advisory: 1, storm: 2, fire: 3 };

  async function loadNationalNwsAlerts() {
    if (nwsAlertsLoaded) return;
    const statusEl = document.getElementById('nws-map-status');
    if (statusEl) {
      statusEl.innerHTML = '<span class="live-dot loading"></span>Fetching live NOAA/NWS active alerts...';
    }
    try {
      // Filtered to active real alerts; browser caches in sessionStorage for 10 min
      const url = 'https://api.weather.gov/alerts/active?status=actual&message_type=alert';
      const data = await fetchNwsJson(url);
      const features = Array.isArray(data.features) ? data.features : [];

      // Initialize all 50 states
      DATA.states.forEach(s => {
        nwsAlertsByState[s.code] = { level: 'clear', alerts: [] };
      });

      features.forEach(f => {
        const props = f.properties || {};
        const level = classifyNwsEvent(props.event);
        if (!level) return;

        const ugcs = (props.geocode && Array.isArray(props.geocode.UGC)) ? props.geocode.UGC : [];
        const codes = new Set();
        ugcs.forEach(u => {
          const st = String(u).slice(0, 2).toUpperCase();
          if (stateByCode[st]) codes.add(st);
        });

        codes.forEach(st => {
          const bucket = nwsAlertsByState[st];
          if (LEVEL_RANK[level] > LEVEL_RANK[bucket.level]) {
            bucket.level = level;
          }
          if (bucket.alerts.length < 5) {
            const exists = bucket.alerts.some(a => a.event === props.event && a.headline === props.headline);
            if (!exists) {
              bucket.alerts.push({
                event: props.event || 'Weather Alert',
                severity: props.severity || '',
                headline: props.headline || props.event || '',
                level
              });
            }
          }
        });
      });

      nwsAlertsLoaded = true;
      nwsAlertsError = null;

      let fireCount = 0;
      let stormCount = 0;
      Object.values(nwsAlertsByState).forEach(b => {
        if (b.level === 'fire') fireCount++;
        else if (b.level === 'storm') stormCount++;
      });

      if (statusEl) {
        statusEl.innerHTML = `<span class="live-dot ${fireCount > 0 ? 'warn' : ''}"></span>Live NOAA/NWS: <strong>${fireCount}</strong> state(s) with Fire Weather alerts · <strong>${stormCount}</strong> state(s) with Severe Wind/Storm warnings`;
      }
      renderMap();
      renderDetail(stateByCode[selectedCode]);
    } catch (err) {
      nwsAlertsError = err.message || 'Unavailable';
      if (statusEl) {
        statusEl.innerHTML = `<span class="live-dot loading"></span>Live NOAA/NWS feed temporarily unavailable (${escHtml(nwsAlertsError)}). Map &amp; calculators remain fully functional offline.`;
      }
    }
  }

  async function loadSingleStateNwsBanner(stateCode) {
    const banner = document.getElementById('state-nws-banner');
    if (!banner || !stateCode) return;
    banner.innerHTML = `<span class="live-dot loading"></span>Checking live NOAA/NWS fire, wind &amp; storm alerts for <strong>${escHtml(stateCode)}</strong>...`;
    try {
      const url = `https://api.weather.gov/alerts/active?area=${encodeURIComponent(stateCode)}`;
      const data = await fetchNwsJson(url);
      const features = Array.isArray(data.features) ? data.features : [];
      const matched = [];
      let topLevel = 'clear';

      features.forEach(f => {
        const p = f.properties || {};
        const lvl = classifyNwsEvent(p.event);
        if (!lvl) return;
        if (LEVEL_RANK[lvl] > LEVEL_RANK[topLevel]) topLevel = lvl;
        if (matched.length < 4) {
          matched.push({
            event: p.event || 'Alert',
            area: p.areaDesc || '',
            headline: p.headline || p.event || ''
          });
        }
      });

      banner.className = `nws-banner alert-${topLevel === 'advisory' ? 'storm' : topLevel}`;
      if (matched.length === 0) {
        banner.innerHTML = `<span class="live-dot"></span><strong>Live NOAA/NWS Status (${escHtml(stateCode)}):</strong> No active Red Flag, High Wind, Hurricane, or Severe Storm alerts at this moment. <span style="color:var(--muted);">(Direct browser check via api.weather.gov)</span>`;
      } else {
        const items = matched
          .map(a => `<li><strong>${escHtml(a.event)}</strong>: ${escHtml(a.headline)}</li>`)
          .join('');
        banner.innerHTML = `
          <span class="live-dot warn"></span><strong>Live NOAA/NWS Active Alerts in ${escHtml(stateCode)} (${matched.length}${features.length > matched.length ? '+' : ''}):</strong>
          <ul class="alert-list">${items}</ul>
        `;
      }
    } catch (err) {
      banner.className = 'nws-banner';
      banner.innerHTML = `<span class="live-dot loading"></span><strong>NOAA/NWS Live Feed:</strong> Unable to reach <code>api.weather.gov</code> right now. You can still run all financial and wildfire physics calculations manually below.`;
    }
  }

  function parseNwsWindMph(windStr) {
    if (!windStr) return 10;
    const nums = String(windStr).match(/\d+(\.\d+)?/g);
    if (!nums || !nums.length) return 10;
    const vals = nums.map(Number);
    // Use upper-mid average if range like "10 to 20 mph"
    return vals.length >= 2 ? (vals[0] + vals[1]) / 2 : vals[0];
  }

  async function syncNwsPointWeather(lat, lon, fallbackLabel) {
    const statusEl = document.getElementById('phys-nws-status');
    if (statusEl) {
      statusEl.innerHTML = '<span class="live-dot loading"></span>Querying NOAA/NWS hourly forecast...';
    }
    try {
      const latR = Number(lat).toFixed(4);
      const lonR = Number(lon).toFixed(4);
      const pt = await fetchNwsJson(`https://api.weather.gov/points/${latR},${lonR}`);
      const props = pt.properties || {};
      const hourlyUrl = props.forecastHourly;
      if (!hourlyUrl) throw new Error('Point outside NWS U.S. coverage');

      const rel = (props.relativeLocation && props.relativeLocation.properties) || {};
      const locName = rel.city && rel.state ? `${rel.city}, ${rel.state}` : (fallbackLabel || `${latR}, ${lonR}`);

      const hourly = await fetchNwsJson(hourlyUrl);
      const periods = (hourly.properties && hourly.properties.periods) || [];
      if (!periods.length) throw new Error('No hourly forecast periods returned');

      const now = periods[0];
      const tempF = typeof now.temperature === 'number'
        ? (now.temperatureUnit === 'C' ? (now.temperature * 9) / 5 + 32 : now.temperature)
        : 75;
      const rhVal = (now.relativeHumidity && typeof now.relativeHumidity.value === 'number')
        ? now.relativeHumidity.value
        : 35;
      const wind20 = parseNwsWindMph(now.windSpeed);

      const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = v; };
      setVal('phys-temp', Math.round(tempF));
      setVal('phys-rh', Math.round(rhVal));
      setVal('phys-wind20', Math.round(wind20));
      const autoEmc = document.getElementById('phys-auto-emc');
      if (autoEmc) autoEmc.checked = true;

      runWildfirePhysics();

      if (statusEl) {
        statusEl.innerHTML = `<span class="live-dot"></span>Synced <strong>${escHtml(locName)}</strong>: ${Math.round(tempF)}°F · ${Math.round(rhVal)}% RH · ${escHtml(now.windSpeed || wind20 + ' mph')} (${escHtml(now.shortForecast || 'NWS Live')})`;
      }
    } catch (err) {
      if (statusEl) {
        statusEl.innerHTML = `<span class="live-dot loading"></span>NWS sync error (${escHtml(err.message)}). Adjust sliders manually.`;
      }
    }
  }

  /* ---------- 1. INTERACTIVE 50-STATE TILE MAP ---------- */
  function renderMap() {
    const mapEl = document.getElementById('us-tile-map');
    if (!mapEl) return;
    mapEl.innerHTML = '';

    DATA.states.forEach(s => {
      const btn = document.createElement('button');
      btn.type = 'button';
      let val = 'none';
      if (activeLayer === 'liveAlert') {
        val = (nwsAlertsByState[s.code] && nwsAlertsByState[s.code].level) || 'clear';
      } else if (activeLayer === 'firmsSat') {
        const satSt = (FIRMS.states && FIRMS.states[s.code]) || null;
        val = 'sat-' + ((satSt && satSt.level) || 'none');
      } else {
        val = s[activeLayer] || 'none';
      }
      btn.className = `state-tile c-${val} ${s.code === selectedCode ? 'selected' : ''}`;
      btn.style.gridRow = s.row;
      btn.style.gridColumn = s.col;
      btn.title = `${s.name} (${s.code})`;
      btn.innerHTML = `${s.code}${s.featured ? '<span class="dot" title="Top-15 Detailed Guide"></span>' : ''}`;
      btn.addEventListener('click', () => {
        selectedCode = s.code;
        renderMap();
        renderDetail(s);
        if (s.featured) {
          applyStateToSimulator(s.code);
          applyStateToPhysics(s.code);
        }
      });
      mapEl.appendChild(btn);
    });

    const legendEl = document.getElementById('map-legend');
    if (legendEl) {
      legendEl.innerHTML = LEGENDS[activeLayer]
        .map(([cls, label]) => `<span class="legend-item"><span class="swatch ${cls}"></span>${label}</span>`)
        .join('') + `<span class="legend-item"><strong>• Dot</strong> = Top-15 Full State Guide</span>`;
    }
  }

  function renderDetail(s) {
    const panel = document.getElementById('state-detail');
    if (!panel || !s) return;

    const lawBadge = {
      mandatory: ['tag-green', 'Mandatory Discount'],
      disclosure: ['tag-blue', 'Disclosure / Model Law'],
      permissive: ['tag-amber', 'Permissive / Optional'],
      none: ['tag-gray', 'No State Mandate']
    }[s.lawStatus] || ['tag-gray', s.lawStatus];

    const grantBadge = {
      open: ['tag-green', 'Grant Open'],
      lottery: ['tag-blue', 'Lottery / Periodic'],
      pending: ['tag-amber', 'In Development'],
      paused: ['tag-red', 'Paused'],
      none: ['tag-gray', 'No State Grant']
    }[s.grantStatus] || ['tag-gray', s.grantStatus];

    // Live NWS alert snippet inside detail panel if loaded
    let nwsHtml = '';
    const stAlert = nwsAlertsByState[s.code];
    if (nwsAlertsLoaded && stAlert) {
      if (stAlert.alerts.length > 0) {
        const list = stAlert.alerts
          .slice(0, 2)
          .map(a => `<li><strong>${escHtml(a.event)}</strong>: ${escHtml(a.headline)}</li>`)
          .join('');
        nwsHtml = `
          <div class="nws-banner alert-${stAlert.level === 'fire' ? 'fire' : 'storm'}" style="margin:10px 0;padding:10px 12px;">
            <strong>Live NOAA/NWS Alerts (${s.code}):</strong>
            <ul class="alert-list">${list}</ul>
          </div>`;
      } else {
        nwsHtml = `<p style="font-size:0.8rem;color:#059669;margin:6px 0;"><span class="live-dot"></span>No active NWS fire/wind/storm alerts in ${s.code}</p>`;
      }
    }

    let firmsHtml = '';
    if (FIRMS.status === 'live' || FIRMS.status === 'sample') {
      const stSat = (FIRMS.states && FIRMS.states[s.code]) || null;
      const sampleTag = FIRMS.status === 'sample' ? ' [Preview]' : '';
      if (stSat && stSat.count > 0) {
        firmsHtml = `<p style="font-size:0.8rem;color:#c2410c;margin:4px 0 8px;"><strong>NASA VIIRS 375m (24h)${sampleTag}:</strong> ${stSat.count} thermal anomaly detection(s) · ${stSat.highConf} high-conf · Max FRP ${stSat.maxFrp} MW</p>`;
      } else {
        firmsHtml = `<p style="font-size:0.8rem;color:#475569;margin:4px 0 8px;"><strong>NASA VIIRS 375m (24h)${sampleTag}:</strong> 0 nominal/high-confidence thermal anomalies</p>`;
      }
    }

    if (s.featured) {
      panel.innerHTML = `
        <h3 style="margin-bottom:8px;">${s.name} (${s.code})</h3>
        <div style="margin-bottom:10px;">
          <span class="tag ${lawBadge[0]}">${lawBadge[1]}</span>
          <span class="tag ${grantBadge[0]}">${grantBadge[1]}</span>
        </div>
        ${nwsHtml}${firmsHtml}
        <p style="font-size:0.88rem;margin:8px 0;"><strong>Statute / Rule:</strong> ${s.lawTitle}</p>
        <p style="font-size:0.88rem;margin:8px 0;"><strong>Grant Program:</strong> ${s.grantName}</p>
        <p style="font-size:0.88rem;color:#334155;">${s.summary}</p>
        <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:14px;">
          <a class="btn" href="states/${s.slug}.html">Open ${s.name} Guide →</a>
          <a class="btn btn-outline" href="#simulator">Run ROI Math</a>
        </div>
      `;
    } else {
      panel.innerHTML = `
        <h3 style="margin-bottom:8px;">${s.name} (${s.code})</h3>
        <div style="margin-bottom:10px;">
          <span class="tag ${lawBadge[0]}">${lawBadge[1]}</span>
          <span class="tag ${grantBadge[0]}">${grantBadge[1]}</span>
        </div>
        ${nwsHtml}${firmsHtml}
        <p style="font-size:0.88rem;color:#334155;">
          ${s.name} currently falls outside the top 15 high-activity hardening states, though individual insurers may still file voluntary discounts for Class 4 impact-resistant roofs, FORTIFIED retrofits, or Firewise USA participation.
        </p>
        <p style="font-size:0.85rem;color:#475569;">Use the ROI Simulator or Fire Weather Physics calculator below to test your local numbers.</p>
      `;
    }
  }

  /* ---------- 2. FINANCIAL MATH PAYBACK & NPV ENGINE ---------- */
  function computeGrantAmount(grossCost, grantType, grantCap, isLowIncome) {
    if (grantType === 'direct_cap') {
      return Math.min(grossCost, grantCap);
    }
    if (grantType === 'match_2to1') {
      if (isLowIncome) return Math.min(grossCost, grantCap);
      return Math.min(grossCost * (2 / 3), grantCap);
    }
    return 0;
  }

  function solveIRR(netCost, cashFlows) {
    if (netCost <= 0) return Infinity;
    const totalCF = cashFlows.reduce((a, b) => a + b, 0);
    if (totalCF <= 0) return null;

    const npvAt = rate => {
      let sum = -netCost;
      for (let t = 0; t < cashFlows.length; t++) {
        sum += cashFlows[t] / Math.pow(1 + rate, t + 1);
      }
      return sum;
    };

    let low = -0.5;
    let high = 5.0;
    if (npvAt(low) < 0) return null;
    if (npvAt(high) > 0) return high;

    for (let i = 0; i < 64; i++) {
      const mid = (low + high) / 2;
      if (npvAt(mid) > 0) low = mid;
      else high = mid;
    }
    return (low + high) / 2;
  }

  function applyStateToSimulator(code) {
    const s = stateByCode[code];
    if (!s || !s.featured) return;
    const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = v; };
    setVal('sim-state', s.code);
    setVal('sim-cost', s.defaultCost);
    setVal('sim-grant-cap', s.grantCap);
    setVal('sim-grant-type', s.grantType);
    setVal('sim-tax-credit', s.taxCredit);
    setVal('sim-eval-fee', s.evalFee);
    setVal('sim-premium', s.defaultPremium);
    setVal('sim-hazard-share', s.hazardShare);
    setVal('sim-discount', s.discountPct);
    setVal('sim-recert', s.recertCost);
    runSimulation();
    updateEmailTemplate(s);
  }

  function runSimulation() {
    if (!document.getElementById('sim-cost')) return;
    const num = id => parseFloat(document.getElementById(id).value) || 0;

    const grossCost = Math.max(0, num('sim-cost'));
    const grantType = document.getElementById('sim-grant-type').value;
    const grantCap = Math.max(0, num('sim-grant-cap'));
    const isLowIncome = document.getElementById('sim-low-income').checked;
    const taxCredit = Math.max(0, num('sim-tax-credit'));
    const evalFee = Math.max(0, num('sim-eval-fee'));
    const premium0 = Math.max(0, num('sim-premium'));
    const hazardShare = Math.min(100, Math.max(0, num('sim-hazard-share'))) / 100;
    const discountRate = Math.min(100, Math.max(0, num('sim-discount'))) / 100;
    const g = Math.min(30, Math.max(-5, num('sim-inflation'))) / 100;
    const r = Math.min(20, Math.max(0, num('sim-discount-rate'))) / 100;
    const recertCost = Math.max(0, num('sim-recert'));
    const taxBracket = Math.min(50, Math.max(0, num('sim-tax-bracket'))) / 100;
    const horizon = Math.min(30, Math.max(5, parseInt(document.getElementById('sim-horizon').value, 10) || 15));

    const grantActual = computeGrantAmount(grossCost, grantType, grantCap, isLowIncome);
    const netCost = Math.max(0, grossCost - grantActual - taxCredit) + evalFee;

    const perilPremium0 = premium0 * hazardShare;
    const s1 = perilPremium0 * discountRate;

    const rows = [];
    const cashFlows = [];
    let cumNominal = 0;
    let cumPV = 0;
    let nomPayback = netCost === 0 ? 0 : null;
    let discPayback = netCost === 0 ? 0 : null;

    for (let t = 1; t <= horizon; t++) {
      const premT = premium0 * Math.pow(1 + g, t - 1);
      const grossSav = s1 * Math.pow(1 + g, t - 1);
      const maint = (recertCost > 0 && t % 5 === 0) ? recertCost : 0;
      const cf = grossSav - maint;
      const pv = cf / Math.pow(1 + r, t);

      const prevNom = cumNominal;
      const prevPV = cumPV;
      cumNominal += cf;
      cumPV += pv;

      if (nomPayback === null && cumNominal >= netCost && cf > 0) {
        nomPayback = (t - 1) + (netCost - prevNom) / cf;
      }
      if (discPayback === null && cumPV >= netCost && pv > 0) {
        discPayback = (t - 1) + (netCost - prevPV) / pv;
      }

      cashFlows.push(cf);
      rows.push({
        t, premT, grossSav, maint, cf, pv,
        netNomPos: cumNominal - netCost,
        netPVPos: cumPV - netCost
      });
    }

    const simplePayback = s1 > 0 ? netCost / s1 : Infinity;
    const npv = cumPV - netCost;
    const pi = netCost > 0 ? cumPV / netCost : Infinity;
    const irr = solveIRR(netCost, cashFlows);
    const tfeYield = (irr !== null && isFinite(irr)) ? irr / (1 - taxBracket) : null;

    const setText = (id, txt) => { const el = document.getElementById(id); if (el) el.textContent = txt; };
    setText('kpi-net-cost', fmtUSD(netCost));
    setText('kpi-grant-used', `Grant: -${fmtUSD(grantActual)} | Eval: +${fmtUSD(evalFee)}`);

    setText('kpi-yr1-sav', `${fmtUSD(s1)}/yr`);
    setText('kpi-peril-note', `On ${fmtUSD(perilPremium0)} peril portion (${Math.round(hazardShare * 100)}%)`);

    setText('kpi-simple-pb', isFinite(simplePayback) ? `${simplePayback.toFixed(1)} yrs` : 'N/A');
    setText('kpi-nom-pb', nomPayback !== null ? `Inflation-adj: ${nomPayback.toFixed(1)} yrs` : `Inflation-adj: > ${horizon} yrs`);

    setText('kpi-disc-pb', discPayback !== null ? `${discPayback.toFixed(1)} yrs` : `> ${horizon} yrs`);
    setText('kpi-disc-note', `At ${(r * 100).toFixed(1)}% opportunity cost`);

    const npvCard = document.getElementById('kpi-npv-card');
    if (npvCard) {
      npvCard.classList.remove('positive', 'negative');
      npvCard.classList.add(npv >= 0 ? 'positive' : 'negative');
    }
    setText('kpi-npv', fmtUSD(npv));
    setText('kpi-pi', `Profitability Index: ${isFinite(pi) ? pi.toFixed(2) + 'x' : '∞'} (${horizon} yr)`);

    setText('kpi-irr', irr === Infinity ? 'Immediate' : (irr !== null ? fmtPct(irr) : 'Negative'));
    setText('kpi-tfe', tfeYield !== null ? `Tax-Free Equiv: ${fmtPct(tfeYield)} @ ${Math.round(taxBracket * 100)}%` : 'Below break-even');

    const mathEl = document.getElementById('live-math-breakdown');
    if (mathEl) {
      mathEl.innerHTML = `
        <div class="formula">1. Net Out-of-Pocket: C_net = max(0, ${fmtUSD(grossCost)} - ${fmtUSD(grantActual)} - ${fmtUSD(taxCredit)}) + ${fmtUSD(evalFee)} = <strong>${fmtUSD(netCost)}</strong></div>
        <div class="formula">2. Year 1 Peril-Adjusted Savings: S_1 = ${fmtUSD(premium0)} × ${hazardShare.toFixed(2)} × ${discountRate.toFixed(3)} = <strong>${fmtUSD(s1)}/yr</strong></div>
        <div class="formula">3. Simple Payback (g=0, r=0): T_simple = ${fmtUSD(netCost)} / ${fmtUSD(s1)} = <strong>${isFinite(simplePayback) ? simplePayback.toFixed(2) : 'N/A'} years</strong></div>
        <div class="formula">4. Discounted Cash Flow (Year t): PV_t = [ ${fmtUSD(s1)} × (1 + ${g.toFixed(3)})^(t-1) - M_t ] / (1 + ${r.toFixed(3)})^t</div>
        <div class="formula">5. ${horizon}-Year NPV: Σ PV_t (${fmtUSD(cumPV)}) - C_net (${fmtUSD(netCost)}) = <strong>${fmtUSD(npv)}</strong></div>
      `;
    }

    const tbody = document.getElementById('schedule-body');
    if (tbody) {
      tbody.innerHTML = rows.map(row => `
        <tr>
          <td>Year ${row.t}</td>
          <td>${fmtUSD(row.premT)}</td>
          <td>${fmtUSD(row.grossSav)}</td>
          <td>${row.maint > 0 ? '-' + fmtUSD(row.maint) : '$0'}</td>
          <td>${fmtUSD(row.pv)}</td>
          <td style="font-weight:700;color:${row.netNomPos >= 0 ? '#059669' : '#475569'}">${fmtUSD(row.netNomPos)}</td>
          <td style="font-weight:700;color:${row.netPVPos >= 0 ? '#059669' : '#dc2626'}">${fmtUSD(row.netPVPos)}</td>
        </tr>
      `).join('');
    }

    renderSVGChart(netCost, rows, horizon);
  }

  /* ---------- 2b. ROTHERMEL (1972) + ALBINI (1976) + BYRAM (1959) FIRE PHYSICS ---------- */
  function simardEMC(tempF, rhPct) {
    const rh = Math.max(1, Math.min(100, rhPct));
    let emc;
    if (rh < 10) {
      emc = 0.03229 + 0.281073 * rh - 0.000578 * rh * tempF;
    } else if (rh < 50) {
      emc = 2.22749 + 0.160107 * rh - 0.01478 * tempF;
    } else {
      emc = 21.0606 + 0.005565 * rh * rh - 0.00035 * rh * tempF - 0.483199 * rh;
    }
    return Math.max(1.5, Math.min(35.0, emc));
  }

  function calcVPD(tempF, rhPct) {
    const tc = ((tempF - 32) * 5) / 9;
    const es = 0.61078 * Math.exp((17.27 * tc) / (tc + 237.3));
    return es * (1 - Math.max(0, Math.min(100, rhPct)) / 100);
  }

  function sizeClassBucket(sav) {
    if (sav >= 1200) return 0;
    if (sav >= 192) return 1;
    if (sav >= 96) return 2;
    if (sav >= 48) return 3;
    if (sav >= 16) return 4;
    return 5;
  }

  function rothermelSurface(fm, m1, m10, m100, mlive, midflameMph, slopePct) {
    const rhoP = 32.0;
    const h = 8000.0;
    const st = 0.0555;
    const se = 0.010;

    const dead = [
      { w: fm.w1 * TPA_TO_LBFT2, sav: fm.sav1, m: m1 },
      { w: fm.w10 * TPA_TO_LBFT2, sav: 109.0, m: m10 },
      { w: fm.w100 * TPA_TO_LBFT2, sav: 30.0, m: m100 }
    ].filter(c => c.w > 0);

    const live = fm.wlive > 0
      ? [{ w: fm.wlive * TPA_TO_LBFT2, sav: 1500.0, m: mlive }]
      : [];

    [...dead, ...live].forEach(c => {
      c.A = (c.sav / rhoP) * c.w;
    });

    const ADead = dead.reduce((s, c) => s + c.A, 0);
    const ALive = live.reduce((s, c) => s + c.A, 0);
    const ATot = ADead + ALive;

    const fDead = ADead / ATot;
    const fLive = ALive / ATot;

    dead.forEach(c => { c.f = c.A / ADead; });
    live.forEach(c => { c.f = ALive > 0 ? c.A / ALive : 0; });

    function netLoadCat(classes) {
      if (!classes.length) return 0;
      const catA = classes.reduce((s, c) => s + c.A, 0);
      const bucketA = {};
      classes.forEach(c => {
        const b = sizeClassBucket(c.sav);
        bucketA[b] = (bucketA[b] || 0) + c.A;
      });
      return classes.reduce((s, c) => {
        const gij = bucketA[sizeClassBucket(c.sav)] / catA;
        return s + gij * c.w * (1 - st);
      }, 0);
    }

    const wnDead = netLoadCat(dead);
    const wnLive = netLoadCat(live);

    const savDead = dead.reduce((s, c) => s + c.f * c.sav, 0);
    const savLive = live.length ? live.reduce((s, c) => s + c.f * c.sav, 0) : 0;
    const savBar = fDead * savDead + fLive * savLive;

    const wTot = [...dead, ...live].reduce((s, c) => s + c.w, 0);
    const rhoB = wTot / fm.depth;
    const beta = rhoB / rhoP;
    const betaOp = 3.348 * Math.pow(savBar, -0.8189);
    const ratio = beta / betaOp;

    const gammaMax = Math.pow(savBar, 1.5) / (495.0 + 0.0594 * Math.pow(savBar, 1.5));
    const AExp = 133.0 * Math.pow(savBar, -0.7913);
    const gamma = gammaMax * Math.pow(ratio, AExp) * Math.exp(AExp * (1 - ratio));

    const mfDead = dead.reduce((s, c) => s + c.f * c.m, 0);
    const rmDead = Math.min(1, mfDead / fm.mx);
    const etaMDead = Math.max(0, 1 - 2.59 * rmDead + 5.11 * rmDead * rmDead - 3.52 * rmDead * rmDead * rmDead);

    let etaMLive = 0;
    if (live.length) {
      const wDeadEff = dead.reduce((s, c) => s + c.w * Math.exp(-138.0 / c.sav), 0);
      const wLiveEff = live.reduce((s, c) => s + c.w * Math.exp(-500.0 / c.sav), 0);
      const wRatio = wLiveEff > 0 ? wDeadEff / wLiveEff : 0;
      const mfDeadEff = dead.reduce((s, c) => s + c.w * Math.exp(-138.0 / c.sav) * c.m, 0) / wDeadEff;
      const mxLive = Math.max(fm.mx, 2.9 * wRatio * (1 - mfDeadEff / fm.mx) - 0.226);
      const mfLive = live.reduce((s, c) => s + c.f * c.m, 0);
      const rmLive = mxLive > 0 ? Math.min(1, mfLive / mxLive) : 1;
      etaMLive = Math.max(0, 1 - 2.59 * rmLive + 5.11 * rmLive * rmLive - 3.52 * rmLive * rmLive * rmLive);
    }

    const etaS = Math.min(1, 0.174 * Math.pow(se, -0.19));
    const ir = gamma * (wnDead * h * etaMDead * etaS + wnLive * h * etaMLive * etaS);

    const xi = Math.exp((0.792 + 0.681 * Math.sqrt(savBar)) * (beta + 0.1)) / (192.0 + 0.2595 * savBar);

    const uFpm = Math.max(0, midflameMph) * 88.0;
    const C = 7.47 * Math.exp(-0.133 * Math.pow(savBar, 0.55));
    const B = 0.02526 * Math.pow(savBar, 0.54);
    const E = 0.715 * Math.exp(-3.59e-4 * savBar);
    const phiW = uFpm > 0 ? C * Math.pow(uFpm, B) * Math.pow(ratio, -E) : 0;

    const tanPhi = Math.max(0, slopePct) / 100.0;
    const phiS = 5.275 * Math.pow(beta, -0.3) * tanPhi * tanPhi;

    const hsDead = dead.reduce((s, c) => s + c.f * Math.exp(-138.0 / c.sav) * (250 + 1116 * c.m), 0);
    const hsLive = live.length ? live.reduce((s, c) => s + c.f * Math.exp(-138.0 / c.sav) * (250 + 1116 * c.m), 0) : 0;
    const heatSink = rhoB * (fDead * hsDead + fLive * hsLive);

    const rosFpm = heatSink > 0 ? (ir * xi * (1 + phiW + phiS)) / heatSink : 0;
    const tr = 384.0 / savBar;
    const ha = ir * tr;
    const ib = (ha * rosFpm) / 60.0;
    const flFt = ib > 0 ? 0.45 * Math.pow(ib, 0.46) : 0;

    return {
      rosFpm,
      rosChHr: rosFpm / 1.1,
      rosMph: rosFpm / 88.0,
      ir,
      ib,
      flFt,
      phiW,
      phiS,
      savBar,
      beta,
      betaOp,
      etaMDead
    };
  }

  function applyStateToPhysics(code) {
    const s = stateByCode[code];
    if (!s || !s.weatherPoint || !document.getElementById('phys-lat')) return;
    document.getElementById('phys-lat').value = s.weatherPoint.lat;
    document.getElementById('phys-lon').value = s.weatherPoint.lon;
    const fuelSel = document.getElementById('phys-fuel');
    if (fuelSel && s.defaultFuel && FUEL_MODELS[s.defaultFuel]) {
      fuelSel.value = s.defaultFuel;
      const wafSel = document.getElementById('phys-waf');
      if (wafSel) wafSel.value = String(FUEL_MODELS[s.defaultFuel].waf);
    }
    const locLbl = document.getElementById('phys-ref-label');
    if (locLbl) locLbl.textContent = s.weatherPoint.label;
    runWildfirePhysics();
  }

  function renderFlameSvg(flFt, wind20) {
    const svg = document.getElementById('flame-svg');
    if (!svg) return;
    const W = 640, H = 190;
    const groundY = 160;
    const maxScaleFt = Math.max(16, Math.ceil(flFt / 4) * 4 + 2);
    const yOf = ft => groundY - (ft / maxScaleFt) * 130;

    const flClamped = Math.min(flFt, maxScaleFt);
    const flameTopY = yOf(flClamped);
    const flameColor = flFt >= 11 ? '#dc2626' : (flFt >= 8 ? '#ea580c' : (flFt >= 4 ? '#f59e0b' : '#10b981'));

    const marks = [4, 8, 11].filter(m => m <= maxScaleFt);
    const markLines = marks.map(m => {
      const y = yOf(m);
      const lbl = m === 4 ? '4 ft (Handline Limit)' : (m === 8 ? '8 ft (Direct Attack Limit)' : '11 ft (Extreme / Crowning)');
      return `
        <line x1="48" y1="${y}" x2="620" y2="${y}" stroke="#cbd5e1" stroke-dasharray="4,4" stroke-width="1"/>
        <text x="616" y="${y - 4}" text-anchor="end" font-size="10.5" fill="#475569">${lbl}</text>
      `;
    }).join('');

    // 1-story house eave reference at ~10 ft
    const eaveY = yOf(Math.min(10, maxScaleFt));
    const ridgeY = yOf(Math.min(14, maxScaleFt));

    svg.innerHTML = `
      <rect x="0" y="0" width="${W}" height="${H}" fill="#ffffff"/>
      ${markLines}
      <line x1="48" y1="${groundY}" x2="620" y2="${groundY}" stroke="#334155" stroke-width="2"/>
      <!-- Reference 1-story Home Silhouette (10 ft eave) -->
      <rect x="70" y="${eaveY}" width="92" height="${groundY - eaveY}" fill="#e2e8f0" stroke="#64748b" stroke-width="1.5"/>
      <polygon points="62,${eaveY} 116,${ridgeY} 170,${eaveY}" fill="#94a3b8" stroke="#475569" stroke-width="1.5"/>
      <text x="116" y="${groundY + 16}" text-anchor="middle" font-size="11" fill="#334155">1-Story Home (10 ft eave)</text>

      <!-- Zone 0 clearance marker -->
      <line x1="170" y1="${groundY + 6}" x2="225" y2="${groundY + 6}" stroke="#0f4c81" stroke-width="2"/>
      <text x="198" y="${groundY + 20}" text-anchor="middle" font-size="10" font-weight="700" fill="#0f4c81">Zone 0 (5 ft)</text>

      <!-- Modeled Surface Flame Front -->
      <path d="M 245,${groundY} Q 272,${flameTopY} 298,${flameTopY} Q 315,${(flameTopY + groundY) / 2} 335,${groundY} Z" fill="${flameColor}" opacity="0.88"/>
      <line x1="298" y1="${flameTopY}" x2="368" y2="${flameTopY}" stroke="${flameColor}" stroke-width="1.5"/>
      <text x="374" y="${flameTopY + 4}" font-size="12" font-weight="800" fill="${flameColor}">Modeled Flame: ${flFt.toFixed(1)} ft</text>

      <!-- Wind Ember Vector -->
      <text x="290" y="${groundY + 16}" text-anchor="middle" font-size="11" fill="#334155">Surface Fire Front (20-ft Wind: ${Math.round(wind20)} mph)</text>
    `;
  }

  function runWildfirePhysics() {
    const fuelEl = document.getElementById('phys-fuel');
    if (!fuelEl) return;

    const fm = FUEL_MODELS[fuelEl.value] || FUEL_MODELS.FM2;
    const tempF = parseFloat(document.getElementById('phys-temp').value) || 80;
    const rh = Math.min(100, Math.max(1, parseFloat(document.getElementById('phys-rh').value) || 20));
    const autoEmc = document.getElementById('phys-auto-emc').checked;
    const emcPct = simardEMC(tempF, rh);

    const fmInput = document.getElementById('phys-m1');
    if (autoEmc && fmInput) {
      fmInput.value = emcPct.toFixed(1);
    }
    const m1Pct = Math.max(1.5, Math.min(40, parseFloat(fmInput ? fmInput.value : emcPct) || emcPct));
    const m1 = m1Pct / 100;
    const m10 = Math.min(0.40, m1 + 0.01);
    const m100 = Math.min(0.40, m1 + 0.02);
    const mlive = Math.max(0.60, Math.min(1.50, 0.70 + (rh / 100) * 0.60));

    const wind20 = Math.max(0, parseFloat(document.getElementById('phys-wind20').value) || 0);
    const waf = Math.max(0.1, Math.min(0.8, parseFloat(document.getElementById('phys-waf').value) || 0.4));
    const midflameMph = wind20 * waf;
    const slopePct = Math.max(0, Math.min(100, parseFloat(document.getElementById('phys-slope').value) || 0));

    const vpd = calcVPD(tempF, rh);
    const res = rothermelSurface(fm, m1, m10, m100, mlive, midflameMph, slopePct);

    const setText = (id, txt) => { const el = document.getElementById(id); if (el) el.textContent = txt; };

    const vpdLevel = vpd >= 3.5 ? 'Extreme Drying' : (vpd >= 2.0 ? 'High Drying' : (vpd >= 1.0 ? 'Moderate' : 'Low Drying'));
    setText('phys-kpi-vpd', `${vpd.toFixed(2)} kPa`);
    setText('phys-kpi-vpd-sub', `${vpdLevel} · EMC ${emcPct.toFixed(1)}%`);

    setText('phys-kpi-ros', `${res.rosChHr.toFixed(1)} ch/hr`);
    setText('phys-kpi-ros-sub', `${res.rosFpm.toFixed(1)} ft/min (${res.rosMph.toFixed(2)} mph)`);

    setText('phys-kpi-ib', `${Math.round(res.ib).toLocaleString('en-US')} Btu/ft·s`);
    setText('phys-kpi-ib-sub', `Midflame wind: ${midflameMph.toFixed(1)} mph`);

    const flCard = document.getElementById('phys-fl-card');
    if (flCard) {
      flCard.classList.remove('positive', 'negative');
      if (res.flFt >= 8) flCard.classList.add('negative');
      else if (res.flFt < 4) flCard.classList.add('positive');
    }
    setText('phys-kpi-fl', `${res.flFt.toFixed(1)} ft`);
    const haulLabel = res.flFt >= 11
      ? 'Extreme (Crowning / Long-Range Spotting)'
      : (res.flFt >= 8 ? 'High (Torching & Ember Risk)' : (res.flFt >= 4 ? 'Moderate (Equipment Needed)' : 'Low (Direct Handline)'));
    setText('phys-kpi-fl-sub', haulLabel);

    // Dynamic Mitigation Guidance linked to physical flame length & wind
    const mitBox = document.getElementById('phys-mitigation');
    if (mitBox) {
      let cls = 'mitigation-box level-low';
      let title = 'Low Surface Intensity — Baseline Maintenance Window';
      let bullets = [
        'Maintain 0–5 ft Zone 0 clearance (remove dry leaves, pine needles, and bark mulch touching siding).',
        'Clean roof valleys and gutters before hot/dry wind events arrive.'
      ];
      if (res.flFt >= 8 || wind20 >= 20 || vpd >= 3.0) {
        cls = 'mitigation-box level-ext';
        title = 'High/Extreme Radiant & Wind-Driven Ember Exposure';
        bullets = [
          '<strong>Priority 1 — Ember-Resistant Vents (1/8-inch metal mesh):</strong> Under high wind &amp; low humidity, wind-borne embers travel 0.5–1+ mile ahead of the flame front and ignite attic vents.',
          '<strong>Priority 2 — Class A Roof &amp; Metal Gutter Guards:</strong> Required baseline for CA Safer from Wildfires (up to 16.4% FAIR Plan credit) and WUI underwriting.',
          '<strong>Priority 3 — Noncombustible Zone 0 (0–5 ft) &amp; Enclosed Eaves:</strong> Flames ≥ 8 ft generate severe radiant heat capable of igniting wood fences, decks, and open soffits.'
        ];
      } else if (res.flFt >= 4 || vpd >= 2.0) {
        cls = 'mitigation-box level-mod';
        title = 'Elevated Surface Spread Risk — Pre-Season Hardening Recommended';
        bullets = [
          'Upgrade gable/soffit vents to 1/8-inch corrosion-resistant metal mesh (typically $150–$500 DIY).',
          'Trim ladder fuels &amp; brush within 30 ft (Zone 1) and clear combustible materials from the first 5 ft around walls.',
          'Check your state discount mandate and run the ROI simulator above before your next policy renewal.'
        ];
      }
      mitBox.className = cls;
      mitBox.innerHTML = `<strong>${title}</strong><ul>${bullets.map(b => `<li>${b}</li>`).join('')}</ul>`;
    }

    const breakdown = document.getElementById('phys-math-breakdown');
    if (breakdown) {
      breakdown.innerHTML = `
        <div class="formula">1. Simard (1968) Equilibrium Moisture &amp; Tetens VPD: T=${tempF}°F, RH=${rh}% → EMC=${emcPct.toFixed(1)}%, VPD=${vpd.toFixed(2)} kPa</div>
        <div class="formula">2. Fuel Bed (${escHtml(fm.name)}): σ̄=${Math.round(res.savBar)} ft⁻¹, β/β_op=${(res.beta / res.betaOp).toFixed(2)}, η_M(dead)=${res.etaMDead.toFixed(3)}</div>
        <div class="formula">3. Rothermel (1972) Factors: I_R=${Math.round(res.ir)} Btu/(ft²·min), Wind φ_w=${res.phiW.toFixed(2)} (U=${midflameMph.toFixed(1)} mph), Slope φ_s=${res.phiS.toFixed(2)} (${slopePct}%)</div>
        <div class="formula">4. Surface Rate of Spread: R = ${res.rosFpm.toFixed(2)} ft/min = <strong>${res.rosChHr.toFixed(1)} chains/hr</strong> (${res.rosMph.toFixed(2)} mph)</div>
        <div class="formula">5. Byram (1959) Fireline Intensity &amp; Flame Length: I_B = ${Math.round(res.ib)} Btu/(ft·s) → F_L = 0.45 × I_B^0.46 = <strong>${res.flFt.toFixed(1)} ft</strong></div>
      `;
    }

    renderFlameSvg(res.flFt, wind20);
  }

  /* ---------- 3. ZERO-DEPENDENCY SVG PAYBACK CHART ---------- */
  function renderSVGChart(netCost, rows, horizon) {
    const svg = document.getElementById('payback-chart');
    if (!svg) return;

    const W = 640, H = 250;
    const pad = { top: 20, right: 20, bottom: 32, left: 66 };
    const cw = W - pad.left - pad.right;
    const ch = H - pad.top - pad.bottom;

    const nomPts = [{ t: 0, y: -netCost }, ...rows.map(r => ({ t: r.t, y: r.netNomPos }))];
    const pvPts = [{ t: 0, y: -netCost }, ...rows.map(r => ({ t: r.t, y: r.netPVPos }))];

    const allY = [...nomPts.map(p => p.y), ...pvPts.map(p => p.y), 0];
    const minY = Math.min(...allY) * 1.1;
    const maxY = Math.max(...allY, 1000) * 1.1;
    const rangeY = (maxY - minY) || 1;

    const xOf = t => pad.left + (t / horizon) * cw;
    const yOf = y => pad.top + ((maxY - y) / rangeY) * ch;
    const pathOf = pts => pts.map((p, i) => `${i === 0 ? 'M' : 'L'}${xOf(p.t).toFixed(1)},${yOf(p.y).toFixed(1)}`).join(' ');

    const zeroY = yOf(0);
    const yTicks = 4;
    let gridHtml = '';
    for (let i = 0; i <= yTicks; i++) {
      const val = minY + (rangeY * i) / yTicks;
      const y = yOf(val);
      gridHtml += `<line x1="${pad.left}" y1="${y}" x2="${W - pad.right}" y2="${y}" stroke="#e2e8f0" stroke-width="1"/>`;
      gridHtml += `<text x="${pad.left - 8}" y="${y + 4}" text-anchor="end" font-size="11" fill="#64748b">${fmtUSD(val)}</text>`;
    }

    const xStep = horizon <= 10 ? 1 : 5;
    for (let t = 0; t <= horizon; t += xStep) {
      const x = xOf(t);
      gridHtml += `<text x="${x}" y="${H - 10}" text-anchor="middle" font-size="11" fill="#64748b">Yr ${t}</text>`;
    }

    svg.innerHTML = `
      ${gridHtml}
      <line x1="${pad.left}" y1="${zeroY}" x2="${W - pad.right}" y2="${zeroY}" stroke="#0f172a" stroke-dasharray="5,4" stroke-width="1.5"/>
      <text x="${W - pad.right - 4}" y="${zeroY - 6}" text-anchor="end" font-size="11" font-weight="700" fill="#0f172a">Break-Even ($0)</text>
      <path d="${pathOf(nomPts)}" fill="none" stroke="#10b981" stroke-width="2.6"/>
      <path d="${pathOf(pvPts)}" fill="none" stroke="#0f4c81" stroke-width="2.6"/>
      <g transform="translate(${pad.left + 10}, 14)">
        <rect x="0" y="-8" width="12" height="3" fill="#10b981"/>
        <text x="16" y="-3" font-size="11" fill="#334155">Nominal Cumulative Cash Flow</text>
        <rect x="195" y="-8" width="12" height="3" fill="#0f4c81"/>
        <text x="211" y="-3" font-size="11" fill="#334155">Discounted Cumulative PV (NPV Curve)</text>
      </g>
    `;
  }

  /* ---------- 4. INSURER NEGOTIATION LETTER GENERATOR ---------- */
  function updateEmailTemplate(s) {
    const out = document.getElementById('email-output');
    if (!out || !s) return;
    out.value = `Subject: Request for Written Confirmation of Mitigation Discount (${s.name} Policy #[YOUR_POLICY_NUMBER])

Dear [Agent / Underwriter Name],

I am planning to complete a home hardening / disaster mitigation upgrade on my primary residence at [YOUR_ADDRESS] and would like written confirmation of the premium credit available under my policy pursuant to ${s.lawTitle}.

Before signing a contractor agreement, could you please confirm in writing:
1. What percentage of my current annual premium is allocated to the ${s.hazard.toUpperCase()} peril portion?
2. What exact filed discount percentage applies once I submit certification (e.g., IBHS FORTIFIED certificate / Form OIR-B1-1802 / Class A roof & ember-resistant vent documentation)?
3. Are there specific documentation, before/after photo, or third-party evaluator requirements I must follow so the credit is applied at my next renewal?

Thank you for your assistance.

Sincerely,
[YOUR_NAME]
[PHONE_NUMBER]`;
  }

  /* ---------- 4b. CONTACT PAGE REPORT / UGC EMAIL BUILDER ---------- */
  function initContactPage() {
    const copyDirectBtn = document.getElementById('copy-direct-email');
    if (copyDirectBtn) {
      copyDirectBtn.addEventListener('click', () => {
        const email = copyDirectBtn.dataset.email || '';
        navigator.clipboard.writeText(email).then(() => {
          copyDirectBtn.textContent = 'Email Copied!';
          setTimeout(() => (copyDirectBtn.textContent = 'Copy Email Address'), 1800);
        });
      });
    }

    const form = document.getElementById('contact-report-form');
    if (!form) return;

    const stateSel = document.getElementById('rep-state');
    if (stateSel && DATA.states.length) {
      const sorted = [...DATA.states].sort((a, b) => a.name.localeCompare(b.name));
      stateSel.innerHTML =
        '<option value="General / Multi-State">General / Multi-State</option>' +
        sorted.map(s => `<option value="${s.name} (${s.code})">${s.name} (${s.code})</option>`).join('');
    }

    const preview = document.getElementById('rep-preview');
    const mailtoLink = document.getElementById('rep-mailto-btn');
    const copyBodyBtn = document.getElementById('rep-copy-btn');
    const opEmail = (DATA.operator && DATA.operator.email) || 'webmaster.kazu@gmail.com';

    function refreshReport() {
      const topic = document.getElementById('rep-topic').value;
      const st = document.getElementById('rep-state').value;
      const sourceUrl = (document.getElementById('rep-source').value || '').trim();
      const details = (document.getElementById('rep-details').value || '').trim();
      const allowUgc = document.getElementById('rep-ugc-consent').checked;

      const subject = `[HomeHardeningMap] ${topic} — ${st}`;
      const body = [
        `Topic: ${topic}`,
        `State: ${st}`,
        `Primary Source / Official URL: ${sourceUrl || '(none provided)'}`,
        `Allow anonymized inclusion in community benchmarks: ${allowUgc ? 'Yes' : 'No'}`,
        '',
        'Details / Observed Numbers:',
        details || '(Describe the statute update, grant status change, or carrier peril-portion discount here.)'
      ].join('\n');

      if (preview) preview.value = `To: ${opEmail}\nSubject: ${subject}\n\n${body}`;
      if (mailtoLink) {
        mailtoLink.href = `mailto:${encodeURIComponent(opEmail)}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
      }
    }

    form.querySelectorAll('input, select, textarea').forEach(el => {
      el.addEventListener('input', refreshReport);
      el.addEventListener('change', refreshReport);
    });

    if (copyBodyBtn && preview) {
      copyBodyBtn.addEventListener('click', () => {
        navigator.clipboard.writeText(preview.value).then(() => {
          copyBodyBtn.textContent = 'Copied!';
          setTimeout(() => (copyBodyBtn.textContent = 'Copy Message'), 1800);
        });
      });
    }

    refreshReport();
  }

  /* ---------- 5. INIT ---------- */
  document.addEventListener('DOMContentLoaded', () => {
    // Map layer buttons
    document.querySelectorAll('.layer-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        document.querySelectorAll('.layer-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        activeLayer = btn.dataset.layer;
        renderMap();
        if (activeLayer === 'liveAlert' && !nwsAlertsLoaded) {
          loadNationalNwsAlerts();
        }
      });
    });

    // Populate state dropdown
    const sel = document.getElementById('sim-state');
    if (sel) {
      sel.innerHTML = featuredStates
        .map(s => `<option value="${s.code}">${s.name} (${s.code}) — ${s.hazard.toUpperCase()}</option>`)
        .join('');
      sel.value = selectedCode;
      sel.addEventListener('change', e => {
        selectedCode = e.target.value;
        renderMap();
        renderDetail(stateByCode[selectedCode]);
        applyStateToSimulator(selectedCode);
        applyStateToPhysics(selectedCode);
      });
    }

    // Bind financial simulator inputs
    document.querySelectorAll('.sim-input').forEach(el => {
      el.addEventListener('input', runSimulation);
      el.addEventListener('change', runSimulation);
    });

    // Bind Rothermel physics inputs
    document.querySelectorAll('.phys-input').forEach(el => {
      el.addEventListener('input', runWildfirePhysics);
      el.addEventListener('change', runWildfirePhysics);
    });

    const fuelSel = document.getElementById('phys-fuel');
    if (fuelSel) {
      fuelSel.addEventListener('change', () => {
        const fm = FUEL_MODELS[fuelSel.value];
        const wafSel = document.getElementById('phys-waf');
        if (fm && wafSel) wafSel.value = String(fm.waf);
        runWildfirePhysics();
      });
    }

    const m1Input = document.getElementById('phys-m1');
    if (m1Input) {
      m1Input.addEventListener('input', () => {
        const auto = document.getElementById('phys-auto-emc');
        if (auto) auto.checked = false;
        runWildfirePhysics();
      });
    }

    const syncBtn = document.getElementById('phys-sync-nws');
    if (syncBtn) {
      syncBtn.addEventListener('click', () => {
        const lat = parseFloat(document.getElementById('phys-lat').value);
        const lon = parseFloat(document.getElementById('phys-lon').value);
        const lbl = (document.getElementById('phys-ref-label') || {}).textContent || '';
        if (isFinite(lat) && isFinite(lon)) {
          syncNwsPointWeather(lat, lon, lbl);
        }
      });
    }

    const gpsBtn = document.getElementById('phys-use-gps');
    if (gpsBtn) {
      gpsBtn.addEventListener('click', () => {
        const statusEl = document.getElementById('phys-nws-status');
        if (!navigator.geolocation) {
          if (statusEl) statusEl.textContent = 'Geolocation is not supported by your browser.';
          return;
        }
        if (statusEl) statusEl.innerHTML = '<span class="live-dot loading"></span>Locating via browser GPS (stays on-device)...';
        navigator.geolocation.getCurrentPosition(
          pos => {
            const lat = pos.coords.latitude.toFixed(4);
            const lon = pos.coords.longitude.toFixed(4);
            document.getElementById('phys-lat').value = lat;
            document.getElementById('phys-lon').value = lon;
            const lbl = document.getElementById('phys-ref-label');
            if (lbl) lbl.textContent = `My Location (${lat}, ${lon})`;
            syncNwsPointWeather(lat, lon, 'My Location');
          },
          err => {
            if (statusEl) statusEl.textContent = `GPS declined/unavailable (${err.message}). Enter U.S. Lat/Lon or use state preset.`;
          },
          { timeout: 8000 }
        );
      });
    }

    // Copy email button
    const copyBtn = document.getElementById('copy-email-btn');
    if (copyBtn) {
      copyBtn.addEventListener('click', () => {
        const out = document.getElementById('email-output');
        navigator.clipboard.writeText(out.value).then(() => {
          copyBtn.textContent = 'Copied!';
          setTimeout(() => (copyBtn.textContent = 'Copy Email Template'), 1800);
        });
      });
    }

    // Bind 1-click NASA FIRMS hotspot -> Rothermel physics + live NWS weather sync
    document.querySelectorAll('.load-hotspot-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        const lat = parseFloat(btn.dataset.lat);
        const lon = parseFloat(btn.dataset.lon);
        const label = btn.dataset.label || `NASA FIRMS Hotspot (${lat}, ${lon})`;
        const latEl = document.getElementById('phys-lat');
        const lonEl = document.getElementById('phys-lon');
        const lblEl = document.getElementById('phys-ref-label');
        if (latEl && lonEl && isFinite(lat) && isFinite(lon)) {
          latEl.value = lat.toFixed(4);
          lonEl.value = lon.toFixed(4);
          if (lblEl) lblEl.textContent = label;
          const physSec = document.getElementById('wildfire-physics');
          if (physSec) physSec.scrollIntoView({ behavior: 'smooth' });
          syncNwsPointWeather(lat, lon, label);
        }
      });
    });

    renderMap();
    renderDetail(stateByCode[selectedCode]);
    applyStateToSimulator(selectedCode);
    applyStateToPhysics(selectedCode);
    initContactPage();

    // Auto-check lightweight single-state NWS banner on state pages
    if (document.getElementById('state-nws-banner') && window.__STATE_PAGE_CODE__) {
      loadSingleStateNwsBanner(window.__STATE_PAGE_CODE__);
    }
    // Pre-fetch national alert counts gently on homepage so Live Alert status bar is live immediately
    if (document.getElementById('us-tile-map')) {
      loadNationalNwsAlerts();
    }
  });
})();
