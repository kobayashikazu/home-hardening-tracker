(function () {
  const DATA = window.__APP_DATA__ || { states: [] };
  const stateByCode = Object.fromEntries(DATA.states.map(s => [s.code, s]));
  const featuredStates = DATA.states.filter(s => s.featured);

  let activeLayer = 'lawStatus';
  let selectedCode = window.__DEFAULT_STATE__ || 'LA';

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
    ]
  };

  const fmtUSD = n => {
    const sign = n < 0 ? '-' : '';
    return sign + '$' + Math.abs(Math.round(n)).toLocaleString('en-US');
  };

  const fmtPct = n => (n * 100).toFixed(1) + '%';

  /* ---------- 1. INTERACTIVE 50-STATE TILE MAP ---------- */
  function renderMap() {
    const mapEl = document.getElementById('us-tile-map');
    if (!mapEl) return;
    mapEl.innerHTML = '';

    DATA.states.forEach(s => {
      const btn = document.createElement('button');
      btn.type = 'button';
      const val = s[activeLayer] || 'none';
      btn.className = `state-tile c-${val} ${s.code === selectedCode ? 'selected' : ''}`;
      btn.style.gridRow = s.row;
      btn.style.gridColumn = s.col;
      btn.title = `${s.name} (${s.code})`;
      btn.innerHTML = `${s.code}${s.featured ? '<span class="dot" title="Top-15 Detailed Guide"></span>' : ''}`;
      btn.addEventListener('click', () => {
        selectedCode = s.code;
        renderMap();
        renderDetail(s);
        if (s.featured) applyStateToSimulator(s.code);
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

    if (s.featured) {
      panel.innerHTML = `
        <h3 style="margin-bottom:8px;">${s.name} (${s.code})</h3>
        <div style="margin-bottom:10px;">
          <span class="tag ${lawBadge[0]}">${lawBadge[1]}</span>
          <span class="tag ${grantBadge[0]}">${grantBadge[1]}</span>
        </div>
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
        <p style="font-size:0.88rem;color:#334155;">
          ${s.name} currently falls outside the top 15 high-activity hardening states, though individual insurers may still file voluntary discounts for Class 4 impact-resistant roofs, FORTIFIED retrofits, or Firewise USA participation.
        </p>
        <p style="font-size:0.85rem;color:#475569;">Use the ROI Simulator below with your carrier's quoted discount percentage to test payback.</p>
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

  // Bisection solver for Internal Rate of Return (guaranteed convergence)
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

    // Step 1: Net out-of-pocket capital
    const grantActual = computeGrantAmount(grossCost, grantType, grantCap, isLowIncome);
    const netCost = Math.max(0, grossCost - grantActual - taxCredit) + evalFee;

    // Step 2: Year 1 savings (Peril-portion adjusted)
    const perilPremium0 = premium0 * hazardShare;
    const s1 = perilPremium0 * discountRate;

    // Step 3: Annual schedule (t = 1..horizon)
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

    // Render KPIs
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

    // Render Live Math Breakdown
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

    // Render Schedule Table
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
    // Layer buttons
    document.querySelectorAll('.layer-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        document.querySelectorAll('.layer-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        activeLayer = btn.dataset.layer;
        renderMap();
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
      });
    }

    // Bind simulator inputs
    document.querySelectorAll('.sim-input').forEach(el => {
      el.addEventListener('input', runSimulation);
      el.addEventListener('change', runSimulation);
    });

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

    renderMap();
    renderDetail(stateByCode[selectedCode]);
    applyStateToSimulator(selectedCode);
    initContactPage();
  });
})();
