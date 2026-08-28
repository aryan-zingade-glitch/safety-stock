"""
Inventory Planning for Fast Movers — 748 A-class parts.
Streamlit replica of the internship dashboard (EMA on customer orders, live safety stock).

Run:  streamlit run streamlit_app.py

Model form is reverse-engineered from the original screenshots:
  - Forecast   = recursive EMA of customer orders, alpha = 2/(N+1), N = 12  -> 15.38%
  - Weights    = alpha*(1-alpha)^k for month k steps back (newest = most weight)
  - Sigma      = std dev of the ordered series ("how much the forecast typically misses")
  - Variance%  = sigma / forecast
  - Safety     = Z * sigma * sqrt(lead time)
  - Reorder    = forecast * lead time + safety
All tunable knobs live in CONFIG below so iterations are one-line edits.
"""

import math
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st
import plotly.graph_objects as go

# --------------------------------------------------------------------------- #
#  CONFIG — iteration knobs
# --------------------------------------------------------------------------- #
# Synthetic demonstration data — see make_synthetic_data.py. Carries no real
# company data; swap in a real workbook with the same 39-column schema to run
# this against live numbers.
# resolved against this file, not the CWD, so it works under any launcher
DATA_FILE = str(Path(__file__).parent / "Synthetic_Build_Ready_748.xlsx")
COMPANY = "MERIDIAN FLEET PARTS"
MONTHS = ["Jul-25", "Aug-25", "Sep-25", "Oct-25", "Nov-25", "Dec-25",
          "Jan-26", "Feb-26", "Mar-26", "Apr-26", "May-26", "Jun-26"]
NEXT_MONTH = "Jul-26"
SEED_MONTHS = 6          # warm-up seed F0 = mean of the first N months
DEFAULT_N = 12           # EMA smoothing length -> alpha = 2/(N+1)
DEFAULT_Z = 1.645        # ~95% service level

# Palette — mono-chroma structural base + claymorphism pastel pops.
INK      = "#0A0A0A"           # near-black base (dark mode canvas)
INK_LIFT = "#141414"           # lifted dark surface (cards / sidebar / hero)
INK_LINE = "#242424"           # 1px hairlines on dark
CHALK    = "#F5F1EC"           # near-white (light mode canvas / mono-chroma inner)
GOLD     = "#7BE5C6"           # mint — accent 1 (kickers, active tab, forecast)
POP      = "#FFB86B"           # peach — accent 2 (pills, CTAs, projection)
DEMAND   = "#EDEDED"           # bars (ordered) — near-white on dark
SUPPLY   = "#7BE5C6"           # line (delivered) — mint
FCAST    = "#FFB86B"           # EMA forecast — peach
BAND     = "rgba(255,184,107,0.14)"

# Claymorphism KPI-card palette (soft pastels behind dark ink)
CLAY_MINT     = "#C9EFDF"
CLAY_LAVENDER = "#EDE7FA"
CLAY_PEACH    = "#FFE1C4"
CLAY_SKY      = "#D4E9FB"

st.set_page_config(page_title="Inventory Planning — A-class parts",
                   layout="wide", initial_sidebar_state="expanded")

# --------------------------------------------------------------------------- #
#  DATA
# --------------------------------------------------------------------------- #
@st.cache_data(show_spinner=False)
def load_rows(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb["Build Ready"]
    note = ws.cell(1, 1).value
    out = []
    for r in range(3, ws.max_row + 1):
        code = ws.cell(r, 1).value
        if code is None:
            continue
        num = lambda c: float(ws.cell(r, c).value or 0)
        out.append({
            "code": str(code),
            "desc": ws.cell(r, 2).value or "",
            "itemGroup": ws.cell(r, 3).value or "",
            "brand": ws.cell(r, 4).value or "",
            "productGroup": ws.cell(r, 5).value or "",
            "avgDemand": num(8),           # AOP / 12
            "leadTime": num(9),
            "moq": num(10),
            "unitPrice": num(11),
            "onHand": num(12),
            "onOrder": num(13),
            "pso": num(14),
            "position": num(15),
            "delivered": [num(16 + i) for i in range(12)],
            "booked": [num(28 + i) for i in range(12)],
        })
    return out, note


def ema_path(series, alpha, seed):
    """Return (running_forecast_per_month, projection_next)."""
    f = seed
    pre = []          # one-step-ahead forecast BEFORE seeing each month
    post = []         # EMA level AFTER absorbing each month
    for o in series:
        pre.append(f)
        f = alpha * o + (1 - alpha) * f
        post.append(f)
    return pre, post, f   # f == projection for next month


@st.cache_data(show_spinner=False)
def build(path, N, Z):
    rows, note = load_rows(path)
    alpha = 2.0 / (N + 1)
    recs = []
    for r in rows:
        b = r["booked"]
        seed = float(np.mean(b[:SEED_MONTHS])) if b else 0.0
        pre, post, proj = ema_path(b, alpha, seed)
        sigma = float(np.std(b, ddof=1)) if len(b) > 1 else 0.0
        forecast = proj
        lead = r["leadTime"]
        safety = Z * sigma * math.sqrt(max(lead, 0))
        reorder = forecast * lead + safety
        variance = sigma / forecast if forecast else 0.0
        # planning position vs reorder -> suggested purchase (rounded to MOQ)
        gap = reorder - r["position"]
        moq = r["moq"] or 1
        purchase_units = math.ceil(gap / moq) * moq if gap > 0 else 0
        purchase_value = purchase_units * r["unitPrice"]
        coverage = r["position"] / forecast if forecast else float("inf")
        booked_sum = sum(b) or 1
        deliv_sum = sum(r["delivered"])
        delivered_vs_ordered = deliv_sum / booked_sum - 1        # negative = short
        customer_fill = max(0.0, min(1.0, r["onHand"] / r["pso"])) if r["pso"] else 1.0
        vs_aop = forecast / r["avgDemand"] - 1 if r["avgDemand"] else 0.0
        status = "belowss" if r["position"] < safety else ("below" if r["position"] < reorder else "ok")
        recs.append({**r,
                     "forecast": forecast, "sigma": sigma, "variance": variance,
                     "safety": safety, "reorder": reorder, "seed": seed,
                     "emaPre": pre, "emaPost": post, "proj": proj,
                     "purchaseUnits": purchase_units, "purchaseValue": purchase_value,
                     "coverage": coverage, "deliveredVsOrdered": delivered_vs_ordered,
                     "customerFill": customer_fill, "vsAop": vs_aop, "status": status})
    return recs, note, alpha


# --------------------------------------------------------------------------- #
#  FORMAT HELPERS
# --------------------------------------------------------------------------- #
def inr(n):
    """Indian digit grouping: 2811128 -> 28,11,128."""
    n = int(round(n))
    sign = "-" if n < 0 else ""
    s = str(abs(n))
    if len(s) <= 3:
        return sign + s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:]); head = head[:-2]
    parts.insert(0, head)
    return sign + ",".join(parts) + "," + tail


def q(n):
    return f"{int(round(n)):,}"


def pct(x, d=0):
    return f"{x*100:.{d}f}%"


# --------------------------------------------------------------------------- #
#  STYLES
# --------------------------------------------------------------------------- #
def inject_css(dark):
    # dark = flagship mono-chroma. light = inverted mono-chroma.
    bg    = INK          if dark else CHALK
    card  = INK_LIFT     if dark else "#FFFFFF"
    ink   = "#FFFFFF"    if dark else "#0A0A0A"
    muted = "#7A7A7A"    if dark else "#6B6459"
    line  = INK_LINE     if dark else "#E7E0D3"
    clay_ink = "#0A0A0A"   # claymorphism cards always carry dark ink
    st.markdown(f"""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter+Tight:wght@600;700;800&family=Inter:wght@400;500;600;700&display=swap');
    :root {{ --gold:{GOLD}; --pop:{POP}; --ink:{ink}; --muted:{muted}; --card:{card};
             --line:{line}; --bg:{bg}; --clay-ink:{clay_ink}; }}
    .stApp, .stApp > [data-testid="stAppViewContainer"] {{ background:{bg} !important; }}
    html, body, [class*="css"] {{ font-family:'Inter',-apple-system,sans-serif;
                                    color:{ink} !important; background:{bg}; }}
    footer {{ visibility:hidden; }}
    /* leave Streamlit's top header alone (it carries the sidebar-open arrow)
       — just make its background blend and hide Deploy + the kebab menu.
       The header is z-index:999999 and spans the full top strip, so it would
       otherwise swallow clicks aimed at our fixed top-right toggle. Make the
       header bar itself click-through, but keep its own controls clickable. */
    header {{ background: transparent !important; pointer-events: none !important; }}
    header button, header a, header [role="button"],
    header [data-testid="stSidebarCollapsedControl"],
    header [data-testid="stExpandSidebarButton"] {{ pointer-events: auto !important; }}
    header [data-testid="stAppDeployButton"],
    header [data-testid="stMainMenu"],
    header .stAppDeployButton,
    header .stMainMenu,
    header [class*="AppDeploy"],
    header [class*="ToolbarActions"],
    header [class*="stAppToolbar"],
    header button[aria-label*="Deploy" i],
    header button[aria-label*="menu" i],
    header button[title*="Deploy" i],
    header button[kind="headerNoPadding"] {{
      display: none !important;
    }}

    /* pin our top-right theme toggle to the corner. Streamlit's element-container
       testid changed from "element-container" (hyphen) to "stElementContainer"
       (camelCase) around v1.35 — cover both. */
    [data-testid="element-container"]:has(.dark-toggle-anchor),
    [data-testid="stElementContainer"]:has(.dark-toggle-anchor) {{
      display: none !important;
    }}
    [data-testid="element-container"]:has(.dark-toggle-anchor) + [data-testid="element-container"],
    [data-testid="stElementContainer"]:has(.dark-toggle-anchor) + [data-testid="stElementContainer"] {{
      position: fixed !important;
      top: 0.55rem !important;
      right: 1rem !important;
      left: auto !important;
      width: auto !important;
      /* must beat Streamlit's header (z-index:999999) or clicks never land */
      z-index: 1000001 !important;
      pointer-events: auto !important;
      background: transparent !important;
      padding: 0 !important;
      margin: 0 !important;
    }}
    [data-testid="element-container"]:has(.dark-toggle-anchor) + [data-testid="element-container"] label,
    [data-testid="stElementContainer"]:has(.dark-toggle-anchor) + [data-testid="stElementContainer"] label {{
      color: var(--muted) !important;
      font-size: 12px !important;
    }}
    .block-container {{ padding-top:1.4rem; padding-bottom:3rem; max-width:1400px; }}

    /* --- HERO · mono-chroma treatment (typography-first, thick accent rule) --- */
    .hero {{ background:{card}; border-radius:24px; padding:36px 40px 32px;
             border:1px solid var(--line); box-shadow:0 30px 60px rgba(0,0,0,.35); }}
    .hero .eyebrow {{ font-size:11px; letter-spacing:.28em; color:var(--gold);
                       font-weight:700; text-transform:uppercase; }}
    .hero .eyebrow .sep {{ color:var(--muted); margin:0 .6em; font-weight:400; }}
    .hero h1 {{ font-family:'Inter Tight',Inter,sans-serif; font-weight:800;
                font-size:64px; line-height:.98; letter-spacing:-.03em;
                margin:14px 0 10px; color:var(--ink); }}
    .hero .rule {{ width:88px; height:6px; background:var(--ink); border-radius:2px;
                    margin:16px 0 12px; }}
    .hero .sub {{ font-size:14px; color:var(--muted); font-weight:500;
                   letter-spacing:.02em; }}

    /* --- KPI · claymorphism (puffy pastel, dark ink, drop shadow, pill) ---
       All four cards render identically: same width (flex column), same height
       (fixed min-height + flex to push the pill to the bottom), label on top,
       value centred in its own row, pill anchored at the bottom edge. */
    .kpi {{ border-radius:26px; padding:16px 18px;
            background:{CLAY_MINT};
            box-shadow: 0 18px 34px -12px rgba(0,0,0,.35),
                        inset 0 2px 0 rgba(255,255,255,.55),
                        inset 0 -2px 0 rgba(0,0,0,.04);
            margin-bottom:12px; color:var(--clay-ink); position:relative;
            display:flex; flex-direction:column; justify-content:space-between;
            min-height:160px; box-sizing:border-box; }}
    .kpi.--lav   {{ background:{CLAY_LAVENDER}; }}
    .kpi.--peach {{ background:{CLAY_PEACH}; }}
    .kpi.--sky   {{ background:{CLAY_SKY}; }}
    .kpi .l {{ font-size:10.5px; letter-spacing:.18em; text-transform:uppercase;
                color:rgba(10,10,10,.62); font-weight:700; line-height:1.15;
                min-height:26px; }}
    .kpi .v {{ font-family:'Inter Tight',Inter,sans-serif; font-weight:800;
                font-size:26px; line-height:1;
                color:var(--clay-ink); letter-spacing:-.02em;
                white-space:nowrap; overflow:hidden; text-overflow:ellipsis;
                flex:1; display:flex; align-items:center; }}
    .kpi .s {{ align-self:flex-start; padding:5px 12px;
                border-radius:999px; background:{POP}; color:#141414;
                font-size:10.5px; font-weight:700; letter-spacing:.02em;
                white-space:nowrap;
                box-shadow: 0 6px 12px -4px rgba(0,0,0,.25),
                            inset 0 1px 0 rgba(255,255,255,.6); }}

    .sel-tag {{ font-size:12px; color:var(--muted); margin:10px 0 6px;
                 letter-spacing:.08em; text-transform:uppercase; font-weight:600; }}
    .sel-tag b {{ color:var(--ink); font-family:'Inter Tight',Inter,sans-serif;
                   letter-spacing:-.01em; font-weight:800; }}

    .dh {{ font-family:'Inter Tight',Inter,sans-serif; font-size:40px; font-weight:800;
            letter-spacing:-.03em; line-height:1; margin:6px 0 6px; color:var(--ink); }}
    .dh-sub {{ color:var(--muted); font-size:12.5px; margin-bottom:2px;
                letter-spacing:.02em; }}

    /* --- SIDEBAR --- */
    section[data-testid="stSidebar"] {{ background:{card}; border-right:1px solid var(--line); }}
    section[data-testid="stSidebar"] h2 {{ font-family:'Inter Tight',Inter,sans-serif;
                                             font-size:20px; font-weight:800;
                                             letter-spacing:-.01em; }}

    /* --- TABS · mint underline --- */
    .stTabs [data-baseweb="tab-list"] {{ gap:26px; border-bottom:1px solid var(--line); }}
    .stTabs [data-baseweb="tab"] {{ padding:8px 0; font-size:14px; font-weight:600;
                                      color:var(--muted); }}
    .stTabs [aria-selected="true"] {{ color:var(--ink) !important;
                                        border-bottom:2px solid var(--gold) !important; }}

    /* --- EXPANDERS, DATAFRAME --- */
    div[data-testid="stExpander"] {{ border:1px solid var(--line); border-radius:16px;
                                       background:{card}; }}
    div[data-testid="stExpander"] summary {{ font-weight:600; }}
    .stDataFrame {{ border:1px solid var(--line); border-radius:16px; overflow:hidden; }}

    .pill {{ display:inline-block; padding:3px 10px; border-radius:999px;
              font-size:11px; font-weight:700; letter-spacing:.02em;
              background:{POP}; color:#141414; }}
    .caption {{ color:var(--muted); font-size:12.5px; }}
    </style>
    """, unsafe_allow_html=True)


# --------------------------------------------------------------------------- #
#  CHARTS
# --------------------------------------------------------------------------- #
def chart_palette():
    """Series colours per theme.

    The dark palette is near-white bars on black; those same bars are invisible
    on the light chalk canvas, so light mode uses deep ink bars and saturated
    (not pastel) accents.
    """
    if st.session_state.get("theme_dark", True):
        return dict(demand="#EDEDED", supply=GOLD, fcast=POP, aop=GOLD,
                    band="rgba(255,184,107,0.14)", total="#8A8378")
    return dict(demand="#2B2B2B", supply="#0F9B7E", fcast="#E07B2C", aop="#0F9B7E",
                band="rgba(224,123,44,0.13)", total="#8A8378")


def base_layout(fig, h=430, ytitle=""):
    dark = st.session_state.get("theme_dark", True)
    axis_col = "#7A7A7A" if dark else "#6B6459"
    grid_col = "rgba(255,255,255,0.06)" if dark else "rgba(0,0,0,0.06)"
    fig.update_layout(
        height=h, margin=dict(l=10, r=10, t=30, b=10),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, sans-serif", size=12, color=axis_col),
        legend=dict(orientation="h", y=1.12, x=0, font=dict(size=11, color=axis_col)),
        yaxis_title=ytitle, hovermode="x unified",
        xaxis=dict(showgrid=False, color=axis_col),
        yaxis=dict(gridcolor=grid_col, zeroline=False, color=axis_col),
    )
    return fig


def chart_ordered_vs_forecast(rec, as_line, show_total, overlay_aop):
    x = MONTHS + [NEXT_MONTH]
    booked = rec["booked"]
    ema = rec["emaPre"] + [rec["proj"]]            # forecast level per month + projection
    band_hi = [e + rec["sigma"] for e in ema]
    band_lo = [max(0, e - rec["sigma"]) for e in ema]
    c = chart_palette()
    fig = go.Figure()
    # sigma band
    fig.add_trace(go.Scatter(x=x, y=band_hi, mode="lines", line=dict(width=0),
                             hoverinfo="skip", showlegend=False))
    fig.add_trace(go.Scatter(x=x, y=band_lo, mode="lines", line=dict(width=0), fill="tonexty",
                             fillcolor=c["band"], name="± σ (standard deviation)"))
    # ordered
    if as_line:
        fig.add_trace(go.Scatter(x=MONTHS, y=booked, mode="lines+markers",
                                 line=dict(color=c["demand"], width=2), name="Ordered (customer orders)"))
    else:
        fig.add_trace(go.Bar(x=MONTHS, y=booked, marker_color=c["demand"], name="Ordered (customer orders)",
                             opacity=.92))
    # delivered
    fig.add_trace(go.Scatter(x=MONTHS, y=rec["delivered"], mode="lines+markers",
                             line=dict(color=c["supply"], width=2, dash="dot"),
                             marker=dict(size=5), name="Customer delivered (Sales Orders)"))
    # ema forecast line
    fig.add_trace(go.Scatter(x=x[:-1], y=ema[:-1], mode="lines",
                             line=dict(color=c["fcast"], width=2.5), name="EMA forecast"))
    # projection
    fig.add_trace(go.Scatter(x=[MONTHS[-1], NEXT_MONTH], y=[ema[-2], ema[-1]], mode="lines+markers",
                             line=dict(color=c["fcast"], width=2.5, dash="dash"),
                             marker=dict(symbol="diamond", size=10, color=c["fcast"]),
                             name=f"Projection · {NEXT_MONTH}"))
    fig.add_annotation(x=NEXT_MONTH, y=ema[-1], text=f"<b>{q(rec['proj'])}/mo</b>",
                       showarrow=False, xshift=34, font=dict(color=c["fcast"], size=12))
    if show_total:
        total = [b + d for b, d in zip(booked, rec["delivered"])]
        fig.add_trace(go.Scatter(x=MONTHS, y=total, mode="lines",
                                 line=dict(color=c["total"], width=1.5, dash="dot"),
                                 name="Total consumption"))
    if overlay_aop:
        fig.add_trace(go.Scatter(x=x, y=[rec["avgDemand"]] * len(x), mode="lines",
                                 line=dict(color=c["aop"], width=1.5), name="AOP / 12"))
    return base_layout(fig, 450, "units / month")


def chart_contribution(rec, alpha):
    """Newest -> oldest: ordered that month (grey) + contribution to forecast (red)."""
    labels = list(reversed(MONTHS))                       # Jun-26 ... Jul-25
    ordered = list(reversed(rec["booked"]))
    weights = [alpha * (1 - alpha) ** k for k in range(12)]
    contrib = [w * o for w, o in zip(weights, ordered)]
    c = chart_palette()
    fig = go.Figure()
    fig.add_trace(go.Bar(x=labels, y=ordered, marker_color=c["demand"], name="Ordered that month", opacity=.85))
    fig.add_trace(go.Bar(x=labels, y=contrib, marker_color=c["fcast"], name="Contribution to forecast"))
    fig.update_layout(barmode="overlay")
    return base_layout(fig, 400, "units"), labels, weights, ordered, contrib


def chart_weights(rec, alpha, as_line):
    labels = list(reversed(MONTHS))
    weights = [alpha * (1 - alpha) ** k for k in range(12)]
    c = chart_palette()
    fig = go.Figure()
    if as_line:
        fig.add_trace(go.Scatter(x=labels, y=weights, mode="lines+markers",
                                 line=dict(color=c["fcast"], width=2.5), marker=dict(size=6)))
    else:
        fig.add_trace(go.Bar(x=labels, y=weights, marker_color=c["fcast"],
                             text=[pct(w, 2) for w in weights], textposition="outside",
                             textfont=dict(size=10, color=c["demand"])))
    fig.update_yaxes(tickformat=".0%")
    return base_layout(fig, 400, "weight")


# --------------------------------------------------------------------------- #
#  APP
# --------------------------------------------------------------------------- #
if "theme_dark" not in st.session_state:
    st.session_state.theme_dark = True  # flagship look = mono-chroma dark
# legacy alias so downstream reads still work
st.session_state.dark = st.session_state.theme_dark

# top-right theme toggle — anchor + the widget right after it (CSS pins it via :has).
# Key-only ownership: Streamlit persists the flip in session_state.theme_dark.
st.markdown('<div class="dark-toggle-anchor"></div>', unsafe_allow_html=True)
st.toggle("Dark", key="theme_dark")
st.session_state.dark = st.session_state.theme_dark
inject_css(st.session_state.theme_dark)

# sidebar parameter inputs (read first so model can use them)
st.sidebar.markdown("## Parameters")
with st.sidebar.expander("Forecast — how we predict next month's orders", expanded=False):
    st.markdown(
        "We forecast next month with an **exponential moving average (EMA)** of customer orders. "
        "The newest month counts most; each older month fades by a fixed ratio.")
    N = st.slider("Smoothing length N  (α = 2/(N+1))", 3, 24, DEFAULT_N)
    st.caption(f"α = 2/({N}+1) = **{2/(N+1)*100:.2f}%** per month")
with st.sidebar.expander("σ (standard deviation) — how much the forecast typically misses", expanded=False):
    st.markdown("σ is the spread of monthly orders around the forecast — our best read on demand volatility. "
                "Bigger σ ⇒ we hold more cushion.")
with st.sidebar.expander("Z (risk factor) — how much cushion we keep", expanded=False):
    Z = st.slider("Service factor Z", 0.0, 3.0, DEFAULT_Z, 0.005)
    sl = 0.5 * (1 + math.erf(Z / math.sqrt(2)))
    st.caption(f"Safety stock = Z · σ · √(lead).  Z = {Z:.3f} ⇒ ~**{sl*100:.1f}%** service level")

recs, note, alpha = build(DATA_FILE, N, Z)
by_code = {r["code"]: r for r in recs}

# hero
st.markdown(f"""
<div class="hero">
  <div class="eyebrow">{COMPANY}<span class="sep">·</span>{len(recs)} A-CLASS PARTS</div>
  <h1>Inventory Planning<br>for Fast Movers.</h1>
  <div class="rule"></div>
  <div class="sub">EMA on customer orders · live safety stock</div>
</div>
""", unsafe_allow_html=True)
st.write("")

with st.expander("The formulas, explained", expanded=False):
    st.markdown(f"""
- **Forecast (next month)** = EMA of the last 12 months of customer orders, α = 2/(N+1) = **{alpha*100:.2f}%**.
- **σ** = standard deviation of monthly orders — how much the forecast typically misses.
- **Variance %** = σ ÷ forecast.
- **Safety stock** = Z · σ · √(lead time), with Z = {Z:.3f}.
- **Reorder point** = forecast · lead time + safety stock.
- **Position** = on hand + on order − PSO.
""")

ALL_COLUMNS = [
    "Item code", "Description", "Group",
    "Forecast (qty)", "Std dev (qty)", "Variance (%)",
    "Lead time (mo)", "Safety stock (qty)", "Reorder (qty)", "Position",
]
DEFAULT_COLUMNS = list(ALL_COLUMNS)

# filters
with st.expander("Filters & columns", expanded=False):
    st.markdown("**Filters**")
    fc1, fc2, fc3, fc4 = st.columns(4)
    brands = ["All"] + sorted({r["brand"] for r in recs})
    groups = ["All"] + sorted({r["productGroup"] for r in recs})
    igs    = ["All"] + sorted({r["itemGroup"] for r in recs})
    fb = fc1.selectbox("Brand",         brands, key="f_brand")
    fg = fc2.selectbox("Product group", groups, key="f_pg")
    fi = fc3.selectbox("Item group",    igs,    key="f_ig")
    fs = fc4.selectbox("Status",
                       ["All", "Below safety", "Below reorder", "Healthy"],
                       key="f_status")
    search = st.text_input("Search item code or description", "", key="f_search")

    st.markdown("---")
    st.markdown("**Columns**")
    cols_shown = st.multiselect(
        "Columns to show",
        options=ALL_COLUMNS,
        default=DEFAULT_COLUMNS,
        label_visibility="collapsed",
        key="f_cols",
    )
    reset = st.button("Reset filters and columns", key="f_reset")
    if reset:
        for k in ("f_brand", "f_pg", "f_ig", "f_status", "f_search", "f_cols"):
            st.session_state.pop(k, None)
        st.rerun()

STATUS_MAP = {"Below safety": "belowss", "Below reorder": "below", "Healthy": "ok"}
flt = []
for r in recs:
    if fb != "All" and r["brand"] != fb: continue
    if fg != "All" and r["productGroup"] != fg: continue
    if fi != "All" and r["itemGroup"] != fi: continue
    if fs != "All" and r["status"] != STATUS_MAP[fs]: continue
    if search:
        s = search.lower()
        if s not in r["code"].lower() and s not in r["desc"].lower(): continue
    flt.append(r)

st.markdown(f"<span class='caption'>{len(flt)} of {len(recs)} parts shown · "
            f"click a row for its calculation trace</span>", unsafe_allow_html=True)

# table
tbl = pd.DataFrame([{
    "Item code": r["code"], "Description": r["desc"], "Group": r["itemGroup"],
    "Forecast (qty)": round(r["forecast"]), "Std dev (qty)": round(r["sigma"]),
    "Variance (%)": round(r["variance"] * 100), "Lead time (mo)": r["leadTime"],
    "Safety stock (qty)": round(r["safety"]), "Reorder (qty)": round(r["reorder"]),
    "Position": round(r["position"]),
} for r in flt])

# honour the "Columns" multiselect from the Filters & columns expander
_visible = [c for c in (cols_shown or DEFAULT_COLUMNS) if c in tbl.columns]
if not _visible:
    _visible = list(tbl.columns)
tbl = tbl[_visible]

event = st.dataframe(
    tbl, width="stretch", hide_index=True, height=360,
    on_select="rerun", selection_mode="single-row",
    column_config={
        "Variance (%)": st.column_config.NumberColumn(format="%d%%", help="σ ÷ forecast"),
        "Forecast (qty)": st.column_config.NumberColumn(format="%d"),
        "Std dev (qty)": st.column_config.NumberColumn(format="%d"),
        "Safety stock (qty)": st.column_config.NumberColumn(format="%d"),
        "Reorder (qty)": st.column_config.NumberColumn(format="%d"),
        "Position": st.column_config.NumberColumn(format="%d"),
    },
)

sel_rows = event.selection.rows if event and event.selection else []
sel = flt[sel_rows[0]] if sel_rows else None

# sidebar KPI cards for the selected part
if sel:
    st.sidebar.markdown(f"<div class='sel-tag'>Selected · <b>{sel['code']}</b></div>", unsafe_allow_html=True)
    k1, k2 = st.sidebar.columns(2)
    dvo = sel["deliveredVsOrdered"]
    dvo_txt = f"{abs(dvo)*100:.1f}% {'short' if dvo < 0 else 'over'}"
    cards = [
        (k1, "Purchase value", "₹ " + inr(sel["purchaseValue"]), "to reach reorder", ""),
        (k2, "vs AOP/12", f"{abs(sel['vsAop'])*100:.1f}% {'more' if sel['vsAop']>=0 else 'less'}", "forecast vs plan", "--lav"),
        (k1, "Delivered vs ordered", dvo_txt, "12-mo fulfillment", "--peach"),
        (k2, "Customer fill", pct(sel["customerFill"], 1), "on-hand ÷ PSO", "--sky"),
    ]
    for col, l, v, s, mod in cards:
        col.markdown(f"<div class='kpi {mod}'><div class='l'>{l}</div>"
                     f"<div class='v'>{v}</div>"
                     f"<div class='s'>{s}</div></div>", unsafe_allow_html=True)

# detail
if sel:
    st.write("")
    st.markdown(f"<div class='dh'>{sel['code']} — {sel['desc']}</div>", unsafe_allow_html=True)
    st.markdown(f"<div class='dh-sub'>{sel['brand']} · {sel['productGroup']} · Group {sel['itemGroup']} "
                f"· Unit price ₹ {sel['unitPrice']:.2f}</div>", unsafe_allow_html=True)

    t1, t2, t3 = st.tabs(["Ordered vs forecast", "The arithmetic", "The EMA, month by month"])

    with t1:
        c1, c2, c3 = st.columns([1.4, 1.4, 1.4])
        mode = c1.radio("View", ["Bars", "Line"], horizontal=True, label_visibility="collapsed")
        show_total = c2.toggle("Show total consumption", help="ordered + delivered")
        overlay_aop = c3.toggle("Overlay AOP/12")
        st.plotly_chart(chart_ordered_vs_forecast(sel, mode == "Line", show_total, overlay_aop),
                        width="stretch")

    with t2:
        st.markdown("**What each month actually adds, in units**")
        fig, labels, weights, ordered, contrib = chart_contribution(sel, alpha)
        st.plotly_chart(fig, width="stretch")
        st.markdown(
            f"<span class='caption'>Dark = what customers ordered. Red = that month × its weight, i.e. how much "
            f"of the <b>{q(sel['forecast'])}/mo</b> forecast this month is responsible for. A big spike far back "
            f"barely moves the forecast; a moderate month at the front moves it a lot.</span>",
            unsafe_allow_html=True)
        arr = pd.DataFrame({
            "Month": labels, "Steps back": list(range(12)),
            "Weight": [pct(w, 2) for w in weights],
            "Ordered": [q(o) for o in ordered],
            "Contributes": [f"{c:.1f}" for c in contrib],
        })
        st.dataframe(arr, hide_index=True, width="stretch", height=300)

    with t3:
        keep = (1 - alpha) ** 12
        st.markdown(
            f"**F(next) = α · O(latest) + (1 − α) · F(previous)**, with α = 2/(N+1) = **{alpha*100:.2f}%**. "
            f"Applying that rule every month is the same as taking a weighted average of all 12 months, where each "
            f"step further back is worth × **{1-alpha:.4f}** of the one after it.")
        st.markdown("**Weight each month carries in the forecast (newest → oldest)**")
        wmode = st.radio("wview", ["Bars", "Line"], horizontal=True, label_visibility="collapsed")
        st.plotly_chart(chart_weights(sel, alpha, wmode == "Line"), width="stretch")
        st.markdown(
            f"<span class='caption'>The newest month carries {pct(alpha,2)}, the one before it "
            f"{pct(alpha*(1-alpha),2)}, then {pct(alpha*(1-alpha)**2,2)} — the same ladder for every part. "
            f"The {pct(keep,1)} not shown sits in the warm-up seed F₀ (mean of the first {SEED_MONTHS} months, "
            f"= {q(sel['seed'])}), which is what the recursion starts from.</span>",
            unsafe_allow_html=True)

