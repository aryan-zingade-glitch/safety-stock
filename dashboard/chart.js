/* Tiny dependency-free SVG chart engine for the safety-stock dashboard.
 * Renders a combo chart: grouped bars (series) + overlay lines (e.g. EMA),
 * plus optional horizontal reference bands (safety stock / reorder level).
 * Usage: SSChart.combo(containerEl, { labels, bars:[{name,color,data}],
 *   lines:[{name,color,data,dashed}], hlines:[{name,color,value}] })
 */
(function () {
  const NS = "http://www.w3.org/2000/svg";
  const el = (tag, attrs) => {
    const n = document.createElementNS(NS, tag);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    return n;
  };
  const fmt = (v) => {
    if (v == null || isNaN(v)) return "0";
    const n = Math.round(v);
    return n.toLocaleString("en-IN");
  };

  function combo(container, cfg) {
    container.innerHTML = "";
    const W = container.clientWidth || 720;
    const H = cfg.height || 260;
    const m = { top: 16, right: 14, bottom: 30, left: 46 };
    const iw = W - m.left - m.right;
    const ih = H - m.top - m.bottom;
    const labels = cfg.labels;
    const n = labels.length;

    // max across bars + lines + hlines
    let max = 0;
    (cfg.bars || []).forEach((s) => s.data.forEach((v) => (max = Math.max(max, v))));
    (cfg.lines || []).forEach((s) => s.data.forEach((v) => (max = Math.max(max, v))));
    (cfg.hlines || []).forEach((h) => (max = Math.max(max, h.value)));
    max = max <= 0 ? 1 : max * 1.12;

    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "ssc", width: "100%", height: H });
    const y = (v) => m.top + ih - (v / max) * ih;
    const bandW = iw / n;

    // gridlines + y ticks
    const ticks = 4;
    for (let t = 0; t <= ticks; t++) {
      const val = (max / ticks) * t;
      const yy = y(val);
      svg.appendChild(el("line", { x1: m.left, y1: yy, x2: m.left + iw, y2: yy, class: "ssc-grid" }));
      const tx = el("text", { x: m.left - 8, y: yy + 4, class: "ssc-ytick", "text-anchor": "end" });
      tx.textContent = fmt(val);
      svg.appendChild(tx);
    }

    // x labels
    labels.forEach((lab, i) => {
      const cx = m.left + bandW * i + bandW / 2;
      const tx = el("text", { x: cx, y: H - 10, class: "ssc-xtick", "text-anchor": "middle" });
      tx.textContent = lab;
      svg.appendChild(tx);
    });

    // grouped bars
    const bars = cfg.bars || [];
    if (bars.length) {
      const groupPad = bandW * 0.18;
      const inner = bandW - groupPad * 2;
      const bw = inner / bars.length;
      bars.forEach((s, si) => {
        s.data.forEach((v, i) => {
          const x = m.left + bandW * i + groupPad + bw * si;
          const yy = y(v);
          const h = m.top + ih - yy;
          const rect = el("rect", {
            x: x + 0.5, y: yy, width: Math.max(bw - 1, 1), height: Math.max(h, 0),
            rx: 1.5, fill: s.color, class: "ssc-bar",
          });
          rect.appendChild(mkTitle(`${labels[i]} · ${s.name}: ${fmt(v)}`));
          svg.appendChild(rect);
        });
      });
    }

    // horizontal reference lines
    (cfg.hlines || []).forEach((h) => {
      const yy = y(h.value);
      svg.appendChild(el("line", {
        x1: m.left, y1: yy, x2: m.left + iw, y2: yy,
        stroke: h.color, "stroke-width": 1.5, "stroke-dasharray": "5 4", class: "ssc-hline",
      }));
    });

    // overlay lines
    (cfg.lines || []).forEach((s) => {
      const pts = s.data.map((v, i) => [m.left + bandW * i + bandW / 2, y(v)]);
      const d = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");
      svg.appendChild(el("path", {
        d, fill: "none", stroke: s.color, "stroke-width": 2.5,
        "stroke-dasharray": s.dashed ? "6 4" : "", "stroke-linejoin": "round", "stroke-linecap": "round",
      }));
      pts.forEach((p, i) => {
        const c = el("circle", { cx: p[0], cy: p[1], r: 3, fill: s.color, class: "ssc-dot" });
        c.appendChild(mkTitle(`${labels[i]} · ${s.name}: ${fmt(s.data[i])}`));
        svg.appendChild(c);
      });
    });

    container.appendChild(svg);
  }

  function mkTitle(text) {
    const t = document.createElementNS(NS, "title");
    t.textContent = text;
    return t;
  }

  window.SSChart = { combo };
})();
