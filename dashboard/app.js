/* Safety Stock Dashboard — app logic
 * Excel-style scrollable feed of 748 A-class parts with expandable detail
 * panels (supply vs demand charts, EMA overlay, and the safety-stock math).
 */
(function () {
  "use strict";

  const DATA = window.SS_DATA;
  if (!DATA) {
    document.body.innerHTML = "<p style='padding:2rem;font-family:sans-serif'>data.js failed to load. Run <code>python dashboard/extract.py</code>.</p>";
    return;
  }

  // ---- Tunable model parameters (iteration knobs) ----
  const PARAMS = {
    emaSpan: 3,        // months for EMA smoothing
    serviceZ: 1.65,    // ~95% service level
  };

  const MONTHS = DATA.months;
  const COLORS = {
    demand: "#f0803c",   // booked (customer asked)
    supply: "#3b82f6",   // delivered (went out)
    ema: "#8b5cf6",      // EMA of demand
    safety: "#e11d48",   // safety stock line
    reorder: "#f59e0b",  // reorder point line
  };

  // ---------- math ----------
  const mean = (a) => (a.length ? a.reduce((s, v) => s + v, 0) / a.length : 0);
  const std = (a) => {
    if (a.length < 2) return 0;
    const mu = mean(a);
    return Math.sqrt(a.reduce((s, v) => s + (v - mu) ** 2, 0) / a.length);
  };
  function ema(series, span) {
    const alpha = 2 / (span + 1);
    let prev = series.length ? series[0] : 0;
    const out = [prev];
    for (let i = 1; i < series.length; i++) {
      prev = alpha * series[i] + (1 - alpha) * prev;
      out.push(prev);
    }
    return out;
  }

  // Enrich each row with derived planning numbers.
  const rows = DATA.rows.map((r) => {
    const demand = r.booked;            // "asked for"
    const supply = r.delivered;         // "went out"
    const emaSeries = ema(demand, PARAMS.emaSpan);
    const emaLatest = emaSeries[emaSeries.length - 1];
    const sigma = std(demand);
    const avgD = mean(demand);
    const lead = r.leadTime || 0;
    const safetyStock = PARAMS.serviceZ * sigma * Math.sqrt(Math.max(lead, 0));
    const reorderPoint = emaLatest * lead + safetyStock;
    const position = r.position;        // onHand + onOrder - pso
    const coverage = emaLatest > 0 ? position / emaLatest : Infinity;

    let status = "ok";
    if (position < safetyStock) status = "belowss";
    else if (position < reorderPoint) status = "below";

    let suggestOrder = 0;
    if (position < reorderPoint) {
      const need = reorderPoint - position;
      const moq = r.moq || 1;
      suggestOrder = Math.ceil(need / moq) * moq;
    }

    return Object.assign({}, r, {
      demand, supply, emaSeries, emaLatest, sigma, avgD,
      safetyStock, reorderPoint, coverage, status, suggestOrder,
    });
  });

  // ---------- formatting ----------
  const nf = new Intl.NumberFormat("en-IN");
  const n0 = (v) => (v == null || !isFinite(v) ? "—" : nf.format(Math.round(v)));
  const n1 = (v) => (v == null || !isFinite(v) ? "—" : (Math.round(v * 10) / 10).toLocaleString("en-IN"));
  const money = (v) => "₹" + nf.format(Math.round(v));

  const STATUS_LABEL = { belowss: "Below safety", below: "Below reorder", ok: "Healthy" };

  // ---------- grid columns ----------
  const COLS = [
    { key: "code", label: "Item Code", cls: "c-code" },
    { key: "desc", label: "Description", cls: "c-desc" },
    { key: "brand", label: "Brand", cls: "c-dim" },
    { key: "productGroup", label: "Product Group", cls: "c-dim" },
    { key: "itemGroup", label: "Grp", cls: "c-dim" },
    { key: "leadTime", label: "Lead (mo)", cls: "c-num", fmt: n1 },
    { key: "emaLatest", label: "EMA demand", cls: "c-num", fmt: n0 },
    { key: "onHand", label: "On Hand", cls: "c-num", fmt: n0 },
    { key: "onOrder", label: "On Order", cls: "c-num", fmt: n0 },
    { key: "pso", label: "PSO", cls: "c-num", fmt: n0 },
    { key: "position", label: "Position", cls: "c-num strong", fmt: n0 },
    { key: "safetyStock", label: "Safety Stock", cls: "c-num", fmt: n0 },
    { key: "reorderPoint", label: "Reorder Pt", cls: "c-num", fmt: n0 },
    { key: "status", label: "Status", cls: "c-status" },
  ];

  // ---------- DOM refs ----------
  const $ = (id) => document.getElementById(id);
  const gridHead = $("gridHead");
  const gridBody = $("gridBody");
  const searchEl = $("search");
  const fBrand = $("fBrand");
  const fGroup = $("fGroup");
  const fItemGroup = $("fItemGroup");
  const fStatus = $("fStatus");
  const resultCount = $("resultCount");
  const emptyState = $("emptyState");

  // ---------- filters populate ----------
  function uniqueSorted(key) {
    return [...new Set(rows.map((r) => r[key]).filter(Boolean))].sort();
  }
  function fillSelect(sel, values, allLabel) {
    sel.innerHTML = `<option value="">${allLabel}</option>` +
      values.map((v) => `<option value="${v}">${v}</option>`).join("");
  }
  fillSelect(fBrand, uniqueSorted("brand"), "All brands");
  fillSelect(fGroup, uniqueSorted("productGroup"), "All product groups");
  fillSelect(fItemGroup, uniqueSorted("itemGroup"), "All item groups");

  // ---------- header ----------
  gridHead.innerHTML = "<tr>" + COLS.map((c) =>
    `<th class="${c.cls}" data-key="${c.key}">${c.label}</th>`).join("") + "</tr>";

  // ---------- top stats ----------
  function renderTopStats() {
    const below = rows.filter((r) => r.status === "below").length;
    const belowss = rows.filter((r) => r.status === "belowss").length;
    const exposure = rows.filter((r) => r.status !== "ok")
      .reduce((s, r) => s + r.suggestOrder * r.unitPrice, 0);
    const cards = [
      { label: "Parts", value: n0(rows.length) },
      { label: "Below safety", value: n0(belowss), tone: "bad" },
      { label: "Below reorder", value: n0(below), tone: "warn" },
      { label: "Suggested buy value", value: money(exposure) },
    ];
    $("topStats").innerHTML = cards.map((c) =>
      `<div class="stat ${c.tone || ""}"><span class="stat-v">${c.value}</span><span class="stat-l">${c.label}</span></div>`
    ).join("");
  }
  renderTopStats();

  $("footNote").textContent = DATA.note || "";

  // ---------- filtering / render ----------
  let expanded = new Set();
  let sortKey = null, sortDir = 1;

  function currentFiltered() {
    const q = searchEl.value.trim().toLowerCase();
    const b = fBrand.value, g = fGroup.value, ig = fItemGroup.value, st = fStatus.value;
    let out = rows.filter((r) => {
      if (b && r.brand !== b) return false;
      if (g && r.productGroup !== g) return false;
      if (ig && r.itemGroup !== ig) return false;
      if (st && r.status !== st) return false;
      if (q && !(r.code.toLowerCase().includes(q) || (r.desc || "").toLowerCase().includes(q))) return false;
      return true;
    });
    if (sortKey) {
      out = out.slice().sort((a, b2) => {
        const va = a[sortKey], vb = b2[sortKey];
        if (typeof va === "number" && typeof vb === "number") return (va - vb) * sortDir;
        return String(va).localeCompare(String(vb)) * sortDir;
      });
    }
    return out;
  }

  function cellHTML(r, c) {
    if (c.key === "status") {
      return `<td class="${c.cls}"><span class="pill ${r.status}">${STATUS_LABEL[r.status]}</span></td>`;
    }
    const val = c.fmt ? c.fmt(r[c.key]) : (r[c.key] == null ? "" : r[c.key]);
    return `<td class="${c.cls}">${val}</td>`;
  }

  function render() {
    const list = currentFiltered();
    resultCount.textContent = `${list.length} of ${rows.length}`;
    emptyState.hidden = list.length !== 0;

    const frag = document.createDocumentFragment();
    list.forEach((r) => {
      const tr = document.createElement("tr");
      tr.className = "row" + (r.status !== "ok" ? " flag-" + r.status : "");
      tr.dataset.code = r.code;
      tr.innerHTML = COLS.map((c) => cellHTML(r, c)).join("");
      frag.appendChild(tr);

      if (expanded.has(r.code)) {
        const dtr = document.createElement("tr");
        dtr.className = "detail-row";
        const td = document.createElement("td");
        td.colSpan = COLS.length;
        td.appendChild(buildDetail(r));
        dtr.appendChild(td);
        frag.appendChild(dtr);
      }
    });
    gridBody.innerHTML = "";
    gridBody.appendChild(frag);

    // (re)render charts for any expanded rows now in DOM
    expanded.forEach((code) => {
      const host = gridBody.querySelector(`.detail[data-code="${CSS.escape(code)}"]`);
      if (host) drawCharts(host, rows.find((r) => r.code === code));
    });
  }

  // ---------- detail panel ----------
  function statField(label, value, sub) {
    return `<div class="kf"><div class="kf-l">${label}</div><div class="kf-v">${value}</div>${sub ? `<div class="kf-s">${sub}</div>` : ""}</div>`;
  }

  function buildDetail(r) {
    const wrap = document.createElement("div");
    wrap.className = "detail";
    wrap.dataset.code = r.code;

    const coverTxt = isFinite(r.coverage) ? n1(r.coverage) + " mo" : "∞";
    const header = `
      <div class="detail-head">
        <div class="dh-title">
          <span class="dh-code">${r.code}</span>
          <span class="dh-desc">${r.desc}</span>
          <span class="pill ${r.status}">${STATUS_LABEL[r.status]}</span>
        </div>
        <div class="dh-meta">${r.brand} · ${r.productGroup} · ${r.itemGroup} · unit ${money(r.unitPrice)}</div>
      </div>`;

    const kpis = `
      <div class="kf-row">
        ${statField("Position", n0(r.position), "on hand + on order − PSO")}
        ${statField("Safety stock", n0(r.safetyStock), `Z·σ·√LT`)}
        ${statField("Reorder point", n0(r.reorderPoint), "EMA·LT + safety")}
        ${statField("Coverage", coverTxt, "position ÷ EMA demand")}
        ${statField("Suggest order", r.suggestOrder ? n0(r.suggestOrder) : "—", r.suggestOrder ? "rounded to MOQ " + n0(r.moq) : "at/above reorder")}
      </div>`;

    const charts = `
      <div class="charts">
        <div class="chart-card">
          <div class="chart-title">Demand vs Supply <span class="legend">
            <i class="lg" style="background:${COLORS.demand}"></i>Booked
            <i class="lg" style="background:${COLORS.supply}"></i>Delivered
            <i class="lg line" style="background:${COLORS.ema}"></i>EMA(${PARAMS.emaSpan})
            <i class="lg dash" style="background:${COLORS.reorder}"></i>Reorder
            <i class="lg dash" style="background:${COLORS.safety}"></i>Safety
          </span></div>
          <div class="chart" data-chart="main"></div>
        </div>
      </div>`;

    const mathHTML = buildMath(r);

    wrap.innerHTML = header + kpis + charts + mathHTML;
    return wrap;
  }

  function buildMath(r) {
    const lead = r.leadTime;
    const rows_ = [
      ["Avg monthly demand (booked)", n1(r.avgD), "mean of 12 booked months"],
      ["EMA demand", n1(r.emaLatest), `α = 2/(span+1) = ${(2 / (PARAMS.emaSpan + 1)).toFixed(2)}, span ${PARAMS.emaSpan}`],
      ["Demand σ", n1(r.sigma), "std dev of booked demand"],
      ["Lead time", n1(lead) + " mo", "planning lead"],
      ["Safety stock", n0(r.safetyStock), `${PARAMS.serviceZ} × ${n1(r.sigma)} × √${n1(lead)}`],
      ["Reorder point", n0(r.reorderPoint), `${n1(r.emaLatest)} × ${n1(lead)} + ${n0(r.safetyStock)}`],
      ["Net position", n0(r.position), `${n0(r.onHand)} + ${n0(r.onOrder)} − ${n0(r.pso)}`],
      ["Suggested order", r.suggestOrder ? n0(r.suggestOrder) : "0", r.suggestOrder ? `⌈(${n0(r.reorderPoint)} − ${n0(r.position)})/${n0(r.moq)}⌉ × ${n0(r.moq)}` : "position ≥ reorder point"],
    ];
    return `
      <details class="math" open>
        <summary>The math</summary>
        <table class="math-table">
          <tbody>${rows_.map((x) =>
            `<tr><td class="mt-l">${x[0]}</td><td class="mt-v">${x[1]}</td><td class="mt-f">${x[2]}</td></tr>`).join("")}
          </tbody>
        </table>
      </details>`;
  }

  function drawCharts(host, r) {
    const el = host.querySelector('[data-chart="main"]');
    if (!el) return;
    SSChart.combo(el, {
      height: 280,
      labels: MONTHS,
      bars: [
        { name: "Booked", color: COLORS.demand, data: r.demand },
        { name: "Delivered", color: COLORS.supply, data: r.supply },
      ],
      lines: [
        { name: "EMA demand", color: COLORS.ema, data: r.emaSeries },
      ],
      hlines: [
        { name: "Reorder", color: COLORS.reorder, value: r.reorderPoint },
        { name: "Safety", color: COLORS.safety, value: r.safetyStock },
      ],
    });
  }

  // ---------- interactions ----------
  gridBody.addEventListener("click", (e) => {
    const tr = e.target.closest("tr.row");
    if (!tr) return;
    const code = tr.dataset.code;
    if (expanded.has(code)) expanded.delete(code);
    else expanded.add(code);
    render();
  });

  gridHead.addEventListener("click", (e) => {
    const th = e.target.closest("th");
    if (!th) return;
    const key = th.dataset.key;
    if (sortKey === key) sortDir *= -1;
    else { sortKey = key; sortDir = 1; }
    gridHead.querySelectorAll("th").forEach((h) => h.removeAttribute("data-sort"));
    th.setAttribute("data-sort", sortDir > 0 ? "asc" : "desc");
    render();
  });

  let searchTimer;
  searchEl.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(render, 120);
  });
  [fBrand, fGroup, fItemGroup, fStatus].forEach((s) => s.addEventListener("change", render));
  $("clearFilters").addEventListener("click", () => {
    searchEl.value = ""; fBrand.value = ""; fGroup.value = ""; fItemGroup.value = ""; fStatus.value = "";
    render();
  });

  // redraw charts on resize (SVG is viewBox-scaled but bar math uses width)
  let rzTimer;
  window.addEventListener("resize", () => {
    clearTimeout(rzTimer);
    rzTimer = setTimeout(() => {
      expanded.forEach((code) => {
        const host = gridBody.querySelector(`.detail[data-code="${CSS.escape(code)}"]`);
        if (host) drawCharts(host, rows.find((r) => r.code === code));
      });
    }, 150);
  });

  render();
})();
