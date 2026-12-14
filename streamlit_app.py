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

UI: card-grid admin layout (sidebar nav, top bar, KPI row, overview charts, parts
table, selected-part detail) themed on a five-step red ramp.
"""

import html as html_lib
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

# Palette — the brand's five-step red ramp, lightest -> darkest.
RED_1 = "#F7979A"        # light pink
RED_2 = "#F76A6A"        # salmon
RED_3 = "#F83434"        # bright red (accent on dark)
RED_4 = "#F70000"        # pure red
RED_5 = "#C00000"        # dark red (accent on light)
HERO_RED = "#A00000"     # RED_5 one step deeper — filled hero tile + logo, dimmed so it doesn't glare

# Surface + text tokens. Neutrals carry a faint red tint so greys sit in the
# same family as the ramp.
THEMES = {
    # pure white canvas; cards separate from it by a hairline edge + soft shadow
    "light": dict(bg="#FFFFFF", card="#FFFFFF", soft="#FBF6F6", ink="#1F1416",
                  muted="#7A6A6C", line="#EFE4E4", edge="#EFE4E4", accent=RED_5, track="#DCCFD0",
                  tint="rgba(247,151,154,0.20)",
                  shadow="0 1px 2px rgba(120,20,24,.05), 0 14px 32px -16px rgba(120,20,24,.18)",
                  tip_bg="#1F1416", tip_ink="#FFFFFF"),
    "dark":  dict(bg="#140E0F", card="#1E1617", soft="#271D1E", ink="#F7EDED",
                  muted="#A8999A", line="#2E2324", edge="#2E2324", accent=RED_3, track="#4A3B3D",
                  tint="rgba(248,52,52,0.16)",
                  shadow="0 1px 2px rgba(0,0,0,.35), 0 18px 36px -18px rgba(0,0,0,.6)",
                  tip_bg="#F7EDED", tip_ink="#1F1416"),
}

# Chart series. Separation checked with the dataviz palette validator (CVD and
# normal-vision pass in both modes); the two neutrals (delivered, total) are
# deliberately grey and always differ by mark type / dash as well.
SERIES = {
    "light": dict(ordered="#F28A8D", delivered="#2A1E20", fcast=RED_5, total="#9C8E90",
                  aop=RED_3, band="rgba(247,106,106,0.13)"),
    "dark":  dict(ordered="#9C4B4F", delivered="#F3E9E9", fcast=RED_3, total="#8C7C7E",
                  aop=RED_1, band="rgba(248,52,52,0.16)"),
}

# Status is reserved colour: never reused for a series, always shown with a label.
STATUS = {
    "light": {"belowss": RED_5, "below": RED_2, "ok": "#BFB2B3"},
    "dark":  {"belowss": RED_3, "below": RED_1, "ok": "#7D6E70"},
}
STATUS_LABEL = {"belowss": "Below safety", "below": "Below reorder", "ok": "Healthy"}
STATUS_MAP = {v: k for k, v in STATUS_LABEL.items()}

PLOT_CFG = {"displayModeBar": False, "responsive": True}

# Streamlit's own theme for dark mode. Widgets, dropdowns and the parts grid are
# drawn by Streamlit from its theme, not from page CSS, so dark mode has to reach
# them through the theme itself. Light comes from .streamlit/config.toml.
# background = card colour so the grid's cells sit flush in their card.
ST_DARK_THEME = dict(primary_color=RED_3, background_color="#1E1617",
                     secondary_background_color="#271D1E", text_color="#F7EDED",
                     border_color="#2E2324", dataframe_border_color="#2E2324",
                     dataframe_header_background_color="#271D1E")


@st.cache_resource
def _theme_channel():
    """Process-wide store shared by script runs and the patched session message."""
    return {"wanted": {}, "sent": {}, "dark": {}}


def sync_streamlit_theme(mode):
    """Make Streamlit's own theme follow the Dark switch — for this session only.

    Streamlit sends its theme at the start of every run (the new_session message)
    and the browser re-applies it whenever it changes. The message builder is
    wrapped once per process: a session that asked for dark gets ST_DARK_THEME,
    every other session keeps the config.toml theme (no global config flip, so
    other viewers are unaffected). This leans on a private hook; on a Streamlit
    version without it, it's a no-op and only the grid and widgets stay light.

    Returns False when this run's theme message went out before the switch
    flipped — the caller then reruns once, at the end of the script.
    """
    ch = _theme_channel()
    ch["dark"] = ST_DARK_THEME            # refreshed each run so edits apply without a restart
    try:
        from streamlit.runtime import app_session as _as
        from streamlit.runtime.scriptrunner import get_script_run_ctx
    except ImportError:
        return True
    cls = _as.AppSession
    if not hasattr(cls, "_create_new_session_message"):
        return True
    if not getattr(cls, "_ss_theme_patched", False):
        original = cls._create_new_session_message

        def _with_session_theme(self, *args, **kwargs):
            msg = original(self, *args, **kwargs)
            want = ch["wanted"].get(self.id, "light")
            try:
                if want == "dark":
                    ct = msg.new_session.custom_theme
                    ct.base = ct.BaseTheme.DARK
                    for field, val in ch["dark"].items():
                        setattr(ct, field, val)
            finally:
                ch["sent"][self.id] = want     # recorded even on failure, so the retry below can't loop
            return msg

        cls._create_new_session_message = _with_session_theme
        cls._ss_theme_patched = True

    ctx = get_script_run_ctx()
    if ctx is None:
        return True
    ch["wanted"][ctx.session_id] = mode
    return ch["sent"].get(ctx.session_id, "light") == mode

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


def inr_short(n):
    """Crore / lakh shorthand for tile-sized values: 28111280 -> 2.81 Cr."""
    if abs(n) >= 1e7:
        return f"{n / 1e7:.2f} Cr"
    if abs(n) >= 1e5:
        return f"{n / 1e5:.2f} L"
    return inr(n)


def q(n):
    return f"{int(round(n)):,}"


def pct(x, d=0):
    return f"{x*100:.{d}f}%"


def esc(s):
    return html_lib.escape(str(s))


def rgba(hexc, a):
    h = hexc.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{a})"


def theme():
    return "dark" if st.session_state.get("theme_dark", False) else "light"


def T():
    return THEMES[theme()]


# 24px stroke icons, drawn in currentColor so they take the surrounding ink.
ICONS = {
    "grid":   "<rect x='3' y='3' width='7' height='7' rx='2'/><rect x='14' y='3' width='7' height='7' rx='2'/>"
              "<rect x='3' y='14' width='7' height='7' rx='2'/><rect x='14' y='14' width='7' height='7' rx='2'/>",
    "list":   "<path d='M8 6h13M8 12h13M8 18h13'/><path d='M3.5 6h.01M3.5 12h.01M3.5 18h.01'/>",
    "target": "<circle cx='12' cy='12' r='9'/><circle cx='12' cy='12' r='4'/><path d='M12 12h.01'/>",
    "alert":  "<path d='M10.3 3.9 2.4 17.5A2 2 0 0 0 4.1 20.5h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z'/>"
              "<path d='M12 9v4'/><path d='M12 17h.01'/>",
    "down":   "<path d='M3 7l6 6 4-4 8 8'/><path d='M21 12v5h-5'/>",
    "truck":  "<path d='M2 6h12v10H2z'/><path d='M14 10h4l4 4v2h-8'/>"
              "<circle cx='6' cy='18' r='2'/><circle cx='18' cy='18' r='2'/>",
    "rupee":  "<path d='M6 4h12M6 9h12'/><path d='M6 4h3a5 5 0 0 1 0 10H6l8 7'/>",
    "scale":  "<path d='M12 3v18M7 21h10M5 7h14'/><path d='M5 7l-3 7a3.5 3.5 0 0 0 6 0L5 7z'/>"
              "<path d='M19 7l-3 7a3.5 3.5 0 0 0 6 0l-3-7z'/>",
    "percent": "<path d='M19 5 5 19'/><circle cx='6.5' cy='6.5' r='2.5'/><circle cx='17.5' cy='17.5' r='2.5'/>",
    "cursor": "<path d='M5 3l14 7-6 2-2 6L5 3z'/>",
    "filter": "<path d='M3 5h18l-7 8v6l-4 2v-8L3 5z'/>",
}


def icon(name, size=18):
    return (f"<svg width='{size}' height='{size}' viewBox='0 0 24 24' fill='none' stroke='currentColor' "
            f"stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
            f"{ICONS[name]}</svg>")


# --------------------------------------------------------------------------- #
#  STYLES
# --------------------------------------------------------------------------- #
def inject_css():
    t = T()
    st.markdown(f"""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600;700;800&display=swap');
    :root {{ --bg:{t['bg']}; --card:{t['card']}; --soft:{t['soft']}; --ink:{t['ink']};
             --muted:{t['muted']}; --line:{t['line']}; --edge:{t['edge']}; --accent:{t['accent']};
             --tint:{t['tint']}; --shadow:{t['shadow']}; --track:{t['track']}; --hero:{HERO_RED}; }}
    html, body, .stApp, .stApp button, .stApp input, .stApp textarea {{
      font-family:'Geist', ui-sans-serif, system-ui, -apple-system, 'Segoe UI', sans-serif; }}
    .stApp, .stApp > [data-testid="stAppViewContainer"] {{ background:var(--bg) !important; }}
    [data-testid="stMarkdownContainer"], [data-testid="stMarkdownContainer"] p,
    [data-testid="stMarkdownContainer"] li, [data-testid="stMarkdownContainer"] strong {{ color:var(--ink); }}
    [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {{ color:var(--muted); }}
    [data-testid="stMain"] {{ scroll-behavior:smooth; }}
    *:focus-visible {{ outline-color:var(--accent) !important; }}
    footer {{ visibility:hidden; }}
    /* leave Streamlit's top header alone (it carries the sidebar-open arrow)
       — just make its background blend and hide Deploy + the kebab menu.
       The header is z-index:999999 and spans the full top strip, so it would
       otherwise swallow clicks aimed at the top bar. Make the header bar itself
       click-through, but keep its own controls clickable. */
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
    /* fill the screen: a data dashboard wants the width. Side gutter scales with the
       viewport (16px on phones, ~44px on wide monitors); the 2400px cap only stops
       tiles and charts stretching absurdly on ultra-wide displays. */
    .block-container, [data-testid="stMainBlockContainer"] {{
      padding-top:2.2rem; padding-bottom:4rem; max-width:2400px;
      padding-left:clamp(1rem, 2.2vw, 2.75rem) !important;
      padding-right:clamp(1rem, 2.2vw, 2.75rem) !important; }}
    .anchor {{ scroll-margin-top:1.2rem; height:0; }}

    /* theme switch pinned to the window's top-right corner. It must beat Streamlit's
       header (z-index:999990) or clicks never land. */
    .st-key-theme_switch {{ position:fixed !important; top:.7rem; right:1.25rem; left:auto;
                            width:auto !important; z-index:1000001; pointer-events:auto;
                            background:var(--card); border:1px solid var(--line); border-radius:999px;
                            padding:5px 14px 5px 10px; box-shadow:var(--shadow); }}

    /* --- SIDEBAR · brand tile + section nav --- */
    section[data-testid="stSidebar"] {{ background:var(--card); border-right:1px solid var(--line); }}
    .brand {{ display:flex; align-items:center; gap:12px; margin:0 0 22px; }}
    .brand .logo {{ width:44px; height:44px; border-radius:14px; background:var(--hero); color:#fff;
                    display:grid; place-items:center; font-weight:800; font-size:20px; flex:none;
                    box-shadow:0 10px 20px -12px rgba(160,0,0,.45); }}
    .brand .name {{ font-weight:700; font-size:15px; line-height:1.2; color:var(--ink); }}
    .brand .name span {{ display:block; font-weight:500; font-size:12.5px; color:var(--muted); }}
    .side-h {{ font-size:12px; font-weight:600; color:var(--muted); margin:20px 0 8px 2px; }}
    .nav {{ display:flex; flex-direction:column; gap:2px; }}
    .nav a {{ display:flex; align-items:center; gap:12px; padding:10px 12px; border-radius:12px;
              color:var(--muted) !important; text-decoration:none !important; font-weight:500;
              font-size:14px; transition:background .2s ease, color .2s ease; }}
    .nav a:hover {{ background:var(--tint); color:var(--ink) !important; }}
    .nav a svg {{ flex:none; }}
    .foot {{ font-size:12px; color:var(--muted); margin-top:22px; line-height:1.5; }}

    /* --- TOP BAR --- */
    .ph-eyebrow {{ font-size:12.5px; font-weight:600; color:var(--accent); letter-spacing:.01em; }}
    .ph-title {{ font-size:34px; font-weight:700; letter-spacing:-.03em; line-height:1.05;
                 color:var(--ink); margin:6px 0 6px; text-wrap:balance; }}
    .ph-sub {{ font-size:13.5px; color:var(--muted); margin-bottom:14px; }}

    /* --- INPUTS --- */
    div[data-baseweb="input"], div[data-baseweb="select"] > div {{
      border-radius:12px !important; background:var(--card) !important; border-color:var(--line) !important; }}
    div[data-baseweb="base-input"] {{ background:transparent !important; }}
    div[data-baseweb="input"] input {{ color:var(--ink) !important; -webkit-text-fill-color:var(--ink); }}
    div[data-baseweb="input"] input::placeholder {{ color:var(--muted) !important; -webkit-text-fill-color:var(--muted); }}
    div[data-baseweb="select"] > div, div[data-baseweb="select"] > div * {{ color:var(--ink); }}
    div[data-baseweb="input"]:focus-within, div[data-baseweb="select"] > div:focus-within {{
      border-color:var(--accent) !important; }}
    .stButton button, [data-testid="stPopover"] button {{
      border-radius:12px; border:1px solid var(--line); background:var(--card); color:var(--ink);
      font-weight:600; transition:transform .15s ease, border-color .2s ease, color .2s ease; }}
    .stButton button:hover, [data-testid="stPopover"] button:hover {{ border-color:var(--accent); color:var(--accent); }}
    .stButton button:active, [data-testid="stPopover"] button:active {{ transform:translateY(1px); }}
    [data-testid="stPopover"] button p {{ white-space:nowrap; }}
    [data-testid="stPopoverBody"] {{ background:var(--card); border-radius:14px; }}
    [data-testid="stButtonGroup"] button {{ border-radius:10px; font-weight:600; background:var(--card);
                                            color:var(--muted); border-color:var(--line); }}
    [data-testid="stButtonGroup"] button[kind*="Active"], [data-testid="stButtonGroup"] button[aria-checked="true"] {{
      background:var(--tint); color:var(--accent); border-color:var(--accent); }}
    [data-testid="stButtonGroup"] button p {{ color:inherit; }}
    /* toggles: give the off-state track a visible colour on both surfaces */
    label[data-baseweb="checkbox"]:not(:has(input:checked)) > div:first-child {{ background-color:var(--track) !important; }}

    /* --- CARDS · white, soft tinted shadow, no hard border --- */
    [class*="st-key-card"] {{ background:var(--card); border:1px solid var(--edge); border-radius:22px;
                              padding:20px 22px 18px; box-shadow:var(--shadow); }}
    .card-h {{ display:flex; align-items:baseline; justify-content:space-between; gap:12px; flex-wrap:wrap; }}
    .card-h .ttl {{ font-size:16px; font-weight:650; letter-spacing:-.01em; color:var(--ink); }}
    .card-h .aside {{ font-size:12.5px; color:var(--muted); }}
    .card-sub {{ font-size:12.5px; color:var(--muted); margin-top:2px; }}

    /* --- KPI tiles --- */
    .kpi {{ background:var(--card); border:1px solid var(--edge); border-radius:22px; padding:18px 20px;
            box-shadow:var(--shadow); display:flex; flex-direction:column; gap:14px;
            min-height:150px; box-sizing:border-box; margin-bottom:6px; }}
    .kpi .top {{ display:flex; align-items:center; gap:10px; }}
    .kpi .ico {{ width:36px; height:36px; border-radius:12px; display:grid; place-items:center;
                 background:var(--tint); color:var(--accent); flex:none; }}
    .kpi .l {{ font-size:13px; font-weight:600; color:var(--muted); line-height:1.2; }}
    .kpi .v {{ font-size:30px; font-weight:700; letter-spacing:-.02em; line-height:1; color:var(--ink);
               white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
    .kpi .s {{ font-size:12.5px; color:var(--muted); display:flex; align-items:center; gap:8px; flex-wrap:wrap; }}
    .kpi .badge {{ display:inline-flex; padding:3px 8px; border-radius:8px; background:var(--tint);
                   color:var(--accent); font-weight:700; font-size:11.5px; }}
    .kpi.hero {{ background:var(--hero); border-color:transparent; box-shadow:0 14px 30px -20px rgba(160,0,0,.5); }}
    .kpi.hero .l, .kpi.hero .s {{ color:rgba(255,255,255,.84); }}
    .kpi.hero .v {{ color:#fff; }}
    .kpi.hero .ico, .kpi.hero .badge {{ background:rgba(255,255,255,.18); color:#fff; }}

    /* --- donut legend --- */
    .legend {{ display:flex; flex-direction:column; gap:9px; margin:2px 0 6px; }}
    .legend .row {{ display:flex; align-items:center; gap:10px; font-size:13px; color:var(--ink); }}
    .legend .row i {{ width:10px; height:10px; border-radius:3px; flex:none; }}
    .legend .row .n {{ margin-left:auto; font-weight:600; font-variant-numeric:tabular-nums; }}
    .legend .row .p {{ width:54px; text-align:right; color:var(--muted); font-variant-numeric:tabular-nums; }}

    /* --- selected part --- */
    .part-code {{ font-size:13px; font-weight:600; color:var(--muted); display:flex; gap:10px;
                  align-items:center; flex-wrap:wrap; }}
    .part-title {{ font-size:26px; font-weight:700; letter-spacing:-.02em; color:var(--ink);
                   line-height:1.15; margin:8px 0 4px; }}
    .part-meta {{ font-size:13px; color:var(--muted); }}
    .pill {{ display:inline-flex; align-items:center; gap:6px; padding:3px 10px 3px 8px; border-radius:999px;
             font-size:12px; font-weight:600; color:var(--ink); background:var(--soft);
             border:1px solid var(--line); }}
    .pill i {{ width:8px; height:8px; border-radius:50%; display:inline-block; }}
    .stats {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:10px; margin-top:16px; }}
    .stat {{ background:var(--soft); border-radius:14px; padding:12px 14px; }}
    .stat .l {{ font-size:12px; color:var(--muted); font-weight:500; }}
    .stat .v {{ font-size:20px; font-weight:700; color:var(--ink); letter-spacing:-.01em; margin-top:4px; }}
    @media (max-width: 900px) {{ .stats {{ grid-template-columns:repeat(2, minmax(0, 1fr)); }} }}

    /* --- empty state --- */
    .empty {{ display:flex; flex-direction:column; align-items:center; text-align:center; gap:10px; padding:30px 16px; }}
    .empty .ico {{ width:52px; height:52px; border-radius:16px; background:var(--tint); color:var(--accent);
                   display:grid; place-items:center; }}
    .empty .t {{ font-weight:650; font-size:16px; color:var(--ink); }}
    .empty .d {{ font-size:13.5px; color:var(--muted); max-width:46ch; line-height:1.5; }}

    /* --- TABS · red underline --- */
    .stTabs [data-baseweb="tab-list"] {{ gap:28px; border-bottom:1px solid var(--line); }}
    .stTabs [data-baseweb="tab"] {{ padding:10px 0; font-size:14px; font-weight:600; color:var(--muted);
                                    background:transparent; transition:color .2s ease; }}
    .stTabs [data-baseweb="tab"]:hover {{ color:var(--ink); }}
    .stTabs [aria-selected="true"], .stTabs [aria-selected="true"] p {{ color:var(--ink) !important; }}
    .stTabs [data-baseweb="tab-highlight"] {{ background:var(--accent) !important; height:3px; border-radius:3px; }}
    .stTabs [data-baseweb="tab-border"] {{ display:none; }}

    /* --- EXPANDERS, DATAFRAME --- */
    [data-testid="stExpander"] details {{ border:1px solid var(--line); border-radius:16px; background:var(--card); }}
    [data-testid="stExpander"] summary, [data-testid="stExpander"] summary p {{ font-weight:600; color:var(--ink); }}
    [data-testid="stExpander"] summary:hover, [data-testid="stExpander"] summary:hover p {{ color:var(--accent); }}
    [data-testid="stDataFrame"] {{ border:1px solid var(--line); border-radius:14px; overflow:hidden; }}
    .caption {{ color:var(--muted); font-size:12.5px; }}
    .caption b {{ color:var(--ink); }}
    </style>
    """, unsafe_allow_html=True)


def card_header(title, sub="", aside=""):
    a = f"<span class='aside'>{aside}</span>" if aside else ""
    s = f"<div class='card-sub'>{sub}</div>" if sub else ""
    return f"<div class='card-h'><span class='ttl'>{title}</span>{a}</div>{s}"


def kpi_html(label, value, sub, ico, badge=None, hero=False, title=None):
    b = f"<span class='badge'>{badge}</span>" if badge else ""
    tt = f" title='{esc(title)}'" if title else ""
    return (f"<div class='kpi{' hero' if hero else ''}'>"
            f"<div class='top'><span class='ico'>{icon(ico)}</span><span class='l'>{label}</span></div>"
            f"<div class='v'{tt}>{value}</div><div class='s'>{b}<span>{sub}</span></div></div>")


def empty_html(ico, title, desc):
    return (f"<div class='empty'><div class='ico'>{icon(ico, 24)}</div>"
            f"<div class='t'>{title}</div><div class='d'>{desc}</div></div>")


def status_pill(status):
    c = STATUS[theme()][status]
    return f"<span class='pill'><i style='background:{c}'></i>{STATUS_LABEL[status]}</span>"


# --------------------------------------------------------------------------- #
#  CHARTS
# --------------------------------------------------------------------------- #
def chart_colors():
    return SERIES[theme()]


def base_layout(fig, h=430, ytitle=""):
    t = T()
    fig.update_layout(
        height=h, margin=dict(l=8, r=8, t=36, b=8),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Geist, 'Segoe UI', sans-serif", size=12, color=t["muted"]),
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, bgcolor="rgba(0,0,0,0)",
                    traceorder="normal", font=dict(size=12, color=t["ink"])),
        yaxis_title=ytitle, hovermode="x unified",
        hoverlabel=dict(bgcolor=t["tip_bg"], bordercolor=t["tip_bg"],
                        font=dict(family="Geist, sans-serif", size=12, color=t["tip_ink"])),
        xaxis=dict(showgrid=False, color=t["muted"], linecolor=t["line"]),
        yaxis=dict(gridcolor=t["line"], zeroline=False, color=t["muted"], tickformat=","),
        bargap=0.38, barcornerradius=6,
    )
    return fig


def chart_ordered_vs_forecast(rec, as_line, show_total, overlay_aop):
    x = MONTHS + [NEXT_MONTH]
    booked = rec["booked"]
    ema = rec["emaPre"] + [rec["proj"]]            # forecast level per month + projection
    band_hi = [e + rec["sigma"] for e in ema]
    band_lo = [max(0, e - rec["sigma"]) for e in ema]
    c = chart_colors()
    t = T()
    fig = go.Figure()
    # sigma band
    fig.add_trace(go.Scatter(x=x, y=band_hi, mode="lines", line=dict(width=0),
                             hoverinfo="skip", showlegend=False))
    fig.add_trace(go.Scatter(x=x, y=band_lo, mode="lines", line=dict(width=0), fill="tonexty",
                             fillcolor=c["band"], name="± σ (standard deviation)"))
    # ordered
    if as_line:
        fig.add_trace(go.Scatter(x=MONTHS, y=booked, mode="lines+markers",
                                 line=dict(color=c["ordered"], width=2.5), marker=dict(size=8),
                                 name="Ordered (customer orders)"))
    else:
        fig.add_trace(go.Bar(x=MONTHS, y=booked, marker_color=c["ordered"], name="Ordered (customer orders)"))
    # delivered
    fig.add_trace(go.Scatter(x=MONTHS, y=rec["delivered"], mode="lines+markers",
                             line=dict(color=c["delivered"], width=2, dash="dot"),
                             marker=dict(size=8, line=dict(width=2, color=t["card"])),
                             name="Customer delivered (Sales Orders)"))
    # ema forecast line
    fig.add_trace(go.Scatter(x=x[:-1], y=ema[:-1], mode="lines",
                             line=dict(color=c["fcast"], width=2.5), name="EMA forecast"))
    # projection
    fig.add_trace(go.Scatter(x=[MONTHS[-1], NEXT_MONTH], y=[ema[-2], ema[-1]], mode="lines+markers",
                             line=dict(color=c["fcast"], width=2.5, dash="dash"),
                             marker=dict(symbol="diamond", size=11, color=c["fcast"],
                                         line=dict(width=2, color=t["card"])),
                             name=f"Projection · {NEXT_MONTH}"))
    fig.add_annotation(x=NEXT_MONTH, y=ema[-1], text=f"<b>{q(rec['proj'])}/mo</b>",
                       showarrow=False, xshift=36, font=dict(color=t["ink"], size=12))
    if show_total:
        total = [b + d for b, d in zip(booked, rec["delivered"])]
        fig.add_trace(go.Scatter(x=MONTHS, y=total, mode="lines",
                                 line=dict(color=c["total"], width=2, dash="dashdot"),
                                 name="Total consumption"))
    if overlay_aop:
        fig.add_trace(go.Scatter(x=x, y=[rec["avgDemand"]] * len(x), mode="lines",
                                 line=dict(color=c["aop"], width=1.5, dash="longdash"), name="AOP / 12"))
    return base_layout(fig, 450, "units / month")


def chart_contribution(rec, alpha):
    """Newest -> oldest: ordered that month (wide bar) + contribution to forecast (narrow bar)."""
    labels = list(reversed(MONTHS))                       # Jun-26 ... Jul-25
    ordered = list(reversed(rec["booked"]))
    weights = [alpha * (1 - alpha) ** k for k in range(12)]
    contrib = [w * o for w, o in zip(weights, ordered)]
    c = chart_colors()
    fig = go.Figure()
    fig.add_trace(go.Bar(x=labels, y=ordered, marker_color=c["ordered"], name="Ordered that month"))
    fig.add_trace(go.Bar(x=labels, y=contrib, marker_color=c["fcast"], name="Contribution to forecast",
                         width=0.3))
    fig.update_layout(barmode="overlay")
    return base_layout(fig, 400, "units"), labels, weights, ordered, contrib


def chart_weights(rec, alpha, as_line):
    labels = list(reversed(MONTHS))
    weights = [alpha * (1 - alpha) ** k for k in range(12)]
    c = chart_colors()
    fig = go.Figure()
    if as_line:
        fig.add_trace(go.Scatter(x=labels, y=weights, mode="lines+markers",
                                 line=dict(color=c["fcast"], width=2.5), marker=dict(size=8)))
    else:
        fig.add_trace(go.Bar(x=labels, y=weights, marker_color=c["fcast"],
                             text=[pct(w, 2) for w in weights], textposition="outside",
                             textfont=dict(size=10, color=T()["muted"]), cliponaxis=False))
    base_layout(fig, 400, "weight")
    fig.update_yaxes(tickformat=".0%")
    return fig


def chart_demand_trend(parts):
    """Portfolio view: monthly ordered (area) vs delivered (line) across the filtered parts."""
    c = chart_colors()
    t = T()
    booked = [sum(r["booked"][i] for r in parts) for i in range(12)]
    deliv = [sum(r["delivered"][i] for r in parts) for i in range(12)]
    top = max(booked + deliv + [1])
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=MONTHS, y=booked, mode="lines", name="Ordered (customer orders)",
        line=dict(color=c["ordered"], width=2.5), fill="tozeroy",
        fillgradient=dict(type="vertical", start=0, stop=top,
                          colorscale=[[0, rgba(c["ordered"], 0.0)], [1, rgba(c["ordered"], 0.5)]])))
    fig.add_trace(go.Scatter(
        x=MONTHS, y=deliv, mode="lines+markers", name="Delivered",
        line=dict(color=c["delivered"], width=2),
        marker=dict(size=8, color=c["delivered"], line=dict(width=2, color=t["card"]))))
    base_layout(fig, 300, "units / month")
    # two-line ticks ("Jul / '25") keep twelve months upright in a 2/3-width card
    fig.update_xaxes(tickvals=MONTHS, ticktext=[m.replace("-", "<br>'") for m in MONTHS], tickangle=0)
    return fig


def chart_health(counts):
    t = T()
    s = STATUS[theme()]
    keys = ["belowss", "below", "ok"]
    fig = go.Figure(go.Pie(
        labels=[STATUS_LABEL[k] for k in keys], values=[counts[k] for k in keys],
        marker=dict(colors=[s[k] for k in keys], line=dict(color=t["card"], width=3)),
        hole=0.7, sort=False, direction="clockwise", textinfo="none",
        hovertemplate="%{label}: %{value:,} parts (%{percent})<extra></extra>"))
    fig.add_annotation(text=f"<span style='font-size:28px'><b>{sum(counts.values()):,}</b></span><br>parts",
                       showarrow=False, font=dict(color=t["ink"], size=13, family="Geist, sans-serif"))
    fig.update_layout(height=220, margin=dict(l=0, r=0, t=6, b=6), showlegend=False,
                      paper_bgcolor="rgba(0,0,0,0)",
                      hoverlabel=dict(bgcolor=t["tip_bg"], bordercolor=t["tip_bg"],
                                      font=dict(family="Geist, sans-serif", size=12, color=t["tip_ink"])))
    return fig


# --------------------------------------------------------------------------- #
#  APP
# --------------------------------------------------------------------------- #
if "theme_dark" not in st.session_state:
    st.session_state.theme_dark = False  # flagship look = light card grid
# legacy alias so downstream reads still work
st.session_state.dark = st.session_state.theme_dark
theme_in_sync = sync_streamlit_theme(theme())
inject_css()

# sidebar: brand + section nav, then parameter inputs (read first so model can use them)
NAV = [("overview", "Overview", "grid"), ("parts", "Parts", "list"), ("selected", "Selected part", "target")]
st.sidebar.markdown(
    "<div class='brand'><div class='logo'>S</div>"
    "<div class='name'>Safety Stock<span>Planner · A-class parts</span></div></div>"
    "<div class='side-h'>On this page</div><nav class='nav' aria-label='Sections'>"
    + "".join(f"<a href='#{a}'>{icon(i)}<span>{l}</span></a>" for a, l, i in NAV)
    + "</nav><div class='side-h'>Model parameters</div>",
    unsafe_allow_html=True)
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
st.sidebar.markdown("<div class='foot'>Synthetic demonstration data — no real company information.</div>",
                    unsafe_allow_html=True)

recs, note, alpha = build(DATA_FILE, N, Z)
by_code = {r["code"]: r for r in recs}

# theme switch — pinned to the top-right corner by the .st-key-theme_switch rule
with st.container(key="theme_switch"):
    st.toggle("Dark", key="theme_dark")
st.session_state.dark = st.session_state.theme_dark

# top bar: title · search
h1, h2 = st.columns([3.2, 1.6], vertical_alignment="center")
h1.markdown(
    f"<div class='ph-eyebrow'>{esc(COMPANY.title())} · {len(recs)} A-class parts</div>"
    f"<div class='ph-title'>Inventory planning for fast movers</div>"
    f"<div class='ph-sub'>EMA on customer orders · live safety stock</div>",
    unsafe_allow_html=True)
search = h2.text_input("Search parts", "", key="f_search", label_visibility="collapsed",
                       placeholder="Search item code or description")

ALL_COLUMNS = [
    "Item code", "Description", "Group", "Status",
    "Forecast (qty)", "Std dev (qty)", "Variance (%)",
    "Lead time (mo)", "Safety stock (qty)", "Reorder (qty)", "Position",
]
DEFAULT_COLUMNS = list(ALL_COLUMNS)

# filter row — one row above everything it scopes
brands = ["All"] + sorted({r["brand"] for r in recs})
groups = ["All"] + sorted({r["productGroup"] for r in recs})
igs    = ["All"] + sorted({r["itemGroup"] for r in recs})
fc1, fc2, fc3, fc4, fc5 = st.columns([1, 1, 1, 1, 0.62], vertical_alignment="center")
fb = fc1.selectbox("Brand", brands, key="f_brand", label_visibility="collapsed",
                   format_func=lambda v: f"Brand · {v}")
fg = fc2.selectbox("Product group", groups, key="f_pg", label_visibility="collapsed",
                   format_func=lambda v: f"Product group · {v}")
fi = fc3.selectbox("Item group", igs, key="f_ig", label_visibility="collapsed",
                   format_func=lambda v: f"Item group · {v}")
fs = fc4.selectbox("Status", ["All", "Below safety", "Below reorder", "Healthy"], key="f_status",
                   label_visibility="collapsed", format_func=lambda v: f"Status · {v}")
with fc5.popover("Columns", icon=":material/view_column:", width="stretch"):
    cols_shown = st.multiselect(
        "Columns to show",
        options=ALL_COLUMNS,
        default=DEFAULT_COLUMNS,
        key="f_cols",
    )
    reset = st.button("Reset filters and columns", key="f_reset")
    if reset:
        for k in ("f_brand", "f_pg", "f_ig", "f_status", "f_search", "f_cols"):
            st.session_state.pop(k, None)
        st.rerun()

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

# ---- overview: KPI tiles + trend + stock health (all scoped to the filtered parts)
n = len(flt)
counts = {k: sum(1 for r in flt if r["status"] == k) for k in ("belowss", "below", "ok")}
share = lambda k: counts[k] / n if n else 0.0
booked_all = sum(sum(r["booked"]) for r in flt)
deliv_all = sum(sum(r["delivered"]) for r in flt)
fill = deliv_all / booked_all if booked_all else 0.0
to_buy = [r for r in flt if r["purchaseValue"] > 0]
buy_val = sum(r["purchaseValue"] for r in to_buy)

st.markdown("<div id='overview' class='anchor'></div>", unsafe_allow_html=True)
k1, k2, k3, k4 = st.columns(4, gap="medium")
k1.markdown(kpi_html("Below safety", q(counts["belowss"]), "of parts in view", "alert",
                     badge=pct(share("belowss"), 1), hero=True), unsafe_allow_html=True)
k2.markdown(kpi_html("Below reorder", q(counts["below"]), "of parts in view", "down",
                     badge=pct(share("below"), 1)), unsafe_allow_html=True)
k3.markdown(kpi_html("Fill rate", pct(fill, 1), "delivered ÷ ordered · 12 mo", "truck"),
            unsafe_allow_html=True)
k4.markdown(kpi_html("Suggested purchase", "₹ " + inr_short(buy_val),
                     f"{len(to_buy):,} parts to reorder", "rupee",
                     title="₹ " + inr(buy_val)), unsafe_allow_html=True)

if not flt:
    with st.container(key="card_nomatch"):
        st.markdown(empty_html("filter", "No parts match these filters",
                               "Change a filter or clear the search to see parts again. "
                               "<b>Columns → Reset</b> clears everything at once."),
                    unsafe_allow_html=True)
else:
    o1, o2 = st.columns([2, 1], gap="medium")
    with o1:
        with st.container(key="card_trend"):
            st.markdown(card_header("Demand trend", f"Monthly totals across the {n:,} parts in view"),
                        unsafe_allow_html=True)
            st.plotly_chart(chart_demand_trend(flt), width="stretch", config=PLOT_CFG)
    with o2:
        with st.container(key="card_health"):
            st.markdown(card_header("Stock health", "Position against safety stock and reorder point"),
                        unsafe_allow_html=True)
            st.plotly_chart(chart_health(counts), width="stretch", config=PLOT_CFG)
            sc = STATUS[theme()]
            st.markdown(
                "<div class='legend'>" + "".join(
                    f"<div class='row'><i style='background:{sc[k]}'></i>{STATUS_LABEL[k]}"
                    f"<span class='n'>{counts[k]:,}</span><span class='p'>{pct(share(k), 1)}</span></div>"
                    for k in ("belowss", "below", "ok")) + "</div>",
                unsafe_allow_html=True)

with st.expander("The formulas, explained", expanded=False):
    st.markdown(f"""
- **Forecast (next month)** = EMA of the last 12 months of customer orders, α = 2/(N+1) = **{alpha*100:.2f}%**.
- **σ** = standard deviation of monthly orders — how much the forecast typically misses.
- **Variance %** = σ ÷ forecast.
- **Safety stock** = Z · σ · √(lead time), with Z = {Z:.3f}.
- **Reorder point** = forecast · lead time + safety stock.
- **Position** = on hand + on order − PSO.
""")

# ---- parts table
tbl = pd.DataFrame([{
    "Item code": r["code"], "Description": r["desc"], "Group": r["itemGroup"],
    "Status": STATUS_LABEL[r["status"]],
    "Forecast (qty)": round(r["forecast"]), "Std dev (qty)": round(r["sigma"]),
    "Variance (%)": round(r["variance"] * 100), "Lead time (mo)": r["leadTime"],
    "Safety stock (qty)": round(r["safety"]), "Reorder (qty)": round(r["reorder"]),
    "Position": round(r["position"]),
} for r in flt], columns=ALL_COLUMNS)

# honour the "Columns" multiselect from the Columns popover
_visible = [c for c in (cols_shown or DEFAULT_COLUMNS) if c in tbl.columns]
if not _visible:
    _visible = list(tbl.columns)
tbl = tbl[_visible]

# tint only the Status cell; the label text carries the meaning, colour backs it up
_sc = STATUS[theme()]
_status_css = {STATUS_LABEL[k]: f"background-color: {rgba(v, 0.22)}; font-weight: 600" for k, v in _sc.items()}
styled = tbl.style
if "Lead time (mo)" in tbl.columns:   # a Styler's float display would otherwise read 2.000000
    styled = styled.format("{:g}", subset=["Lead time (mo)"])
if "Status" in tbl.columns:
    styled = styled.map(lambda v: _status_css.get(v, ""), subset=["Status"])

st.markdown("<div id='parts' class='anchor'></div>", unsafe_allow_html=True)
with st.container(key="card_parts"):
    st.markdown(card_header("Parts", aside=f"{n:,} of {len(recs):,} parts shown · "
                                           f"select a row for its calculation trace"),
                unsafe_allow_html=True)
    event = st.dataframe(
        styled, width="stretch", hide_index=True, height=360,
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
sel = flt[sel_rows[0]] if sel_rows and sel_rows[0] < len(flt) else None

# ---- selected part
st.markdown("<div id='selected' class='anchor'></div>", unsafe_allow_html=True)
if not sel:
    with st.container(key="card_pick"):
        st.markdown(empty_html("cursor", "No part selected",
                               "Select any row in the parts table to see its forecast, safety stock "
                               "and the month-by-month arithmetic behind them."),
                    unsafe_allow_html=True)
else:
    with st.container(key="card_part"):
        st.markdown(
            f"<div class='part-code'><span>{esc(sel['code'])}</span>{status_pill(sel['status'])}</div>"
            f"<div class='part-title'>{esc(sel['desc'])}</div>"
            f"<div class='part-meta'>{esc(sel['brand'])} · {esc(sel['productGroup'])} · "
            f"Group {esc(sel['itemGroup'])} · Unit price ₹ {sel['unitPrice']:.2f}</div>"
            f"<div class='stats'>"
            f"<div class='stat'><div class='l'>Forecast · {NEXT_MONTH}</div><div class='v'>{q(sel['forecast'])}/mo</div></div>"
            f"<div class='stat'><div class='l'>Safety stock</div><div class='v'>{q(sel['safety'])}</div></div>"
            f"<div class='stat'><div class='l'>Reorder point</div><div class='v'>{q(sel['reorder'])}</div></div>"
            f"<div class='stat'><div class='l'>Position</div><div class='v'>{q(sel['position'])}</div></div>"
            f"</div>",
            unsafe_allow_html=True)

    # KPI tiles for the selected part
    dvo = sel["deliveredVsOrdered"]
    dvo_txt = f"{abs(dvo)*100:.1f}% {'short' if dvo < 0 else 'over'}"
    p1, p2, p3, p4 = st.columns(4, gap="medium")
    p1.markdown(kpi_html("Purchase value", "₹ " + inr(sel["purchaseValue"]),
                         f"{q(sel['purchaseUnits'])} units to reach reorder", "rupee"), unsafe_allow_html=True)
    p2.markdown(kpi_html("vs AOP/12", f"{abs(sel['vsAop'])*100:.1f}% {'more' if sel['vsAop']>=0 else 'less'}",
                         "forecast vs plan", "scale"), unsafe_allow_html=True)
    p3.markdown(kpi_html("Delivered vs ordered", dvo_txt, "12-mo fulfillment", "truck"),
                unsafe_allow_html=True)
    p4.markdown(kpi_html("Customer fill", pct(sel["customerFill"], 1), "on-hand ÷ PSO", "percent"),
                unsafe_allow_html=True)

    with st.container(key="card_detail"):
        t1, t2, t3 = st.tabs(["Ordered vs forecast", "The arithmetic", "The EMA, month by month"])

        with t1:
            c1, c2, c3 = st.columns([1.2, 1.4, 1.4], vertical_alignment="center")
            mode = c1.segmented_control("View", ["Bars", "Line"], default="Bars", key="view_main",
                                        label_visibility="collapsed") or "Bars"
            show_total = c2.toggle("Show total consumption", help="ordered + delivered")
            overlay_aop = c3.toggle("Overlay AOP/12")
            st.plotly_chart(chart_ordered_vs_forecast(sel, mode == "Line", show_total, overlay_aop),
                            width="stretch", config=PLOT_CFG)

        with t2:
            st.markdown("**What each month actually adds, in units**")
            fig, labels, weights, ordered, contrib = chart_contribution(sel, alpha)
            st.plotly_chart(fig, width="stretch", config=PLOT_CFG)
            st.markdown(
                f"<span class='caption'>Wide bars = what customers ordered. Narrow bars = that month × its "
                f"weight, i.e. how much of the <b>{q(sel['forecast'])}/mo</b> forecast this month is responsible "
                f"for. A big spike far back barely moves the forecast; a moderate month at the front moves it "
                f"a lot.</span>",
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
                f"Applying that rule every month is the same as taking a weighted average of all 12 months, where "
                f"each step further back is worth × **{1-alpha:.4f}** of the one after it.")
            st.markdown("**Weight each month carries in the forecast (newest → oldest)**")
            wmode = st.segmented_control("wview", ["Bars", "Line"], default="Bars", key="view_weights",
                                         label_visibility="collapsed") or "Bars"
            st.plotly_chart(chart_weights(sel, alpha, wmode == "Line"), width="stretch", config=PLOT_CFG)
            st.markdown(
                f"<span class='caption'>The newest month carries {pct(alpha,2)}, the one before it "
                f"{pct(alpha*(1-alpha),2)}, then {pct(alpha*(1-alpha)**2,2)} — the same ladder for every part. "
                f"The {pct(keep,1)} not shown sits in the warm-up seed F₀ (mean of the first {SEED_MONTHS} months, "
                f"= {q(sel['seed'])}), which is what the recursion starts from.</span>",
                unsafe_allow_html=True)

# Streamlit's theme for this run went out before the Dark switch flipped. Rerun once
# to resend it — here at the very end, after every widget has rendered, because a
# rerun that interrupts the script earlier drops the state of widgets it hadn't
# reached yet (the switch itself, filters, the selected row).
if not theme_in_sync:
    _tries = st.session_state.get("_theme_retry", 0)
    if _tries < 2:
        st.session_state["_theme_retry"] = _tries + 1
        st.rerun()
else:
    st.session_state["_theme_retry"] = 0
