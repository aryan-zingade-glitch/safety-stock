# Inventory Planning for Fast Movers

An inventory planning dashboard for A-class (fast-moving) parts: an EMA forecast on
customer orders, a live safety-stock calculation, and a reorder point that respects
lead time and stock position. Every number on screen is traceable — click any row and
the app shows the arithmetic that produced it, month by month.

**This repo ships synthetic data.** See [Data](#data) below.

## Run it

```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
```

Opens on <http://localhost:8501>.

## Deploy

**Streamlit Cloud** — push to GitHub, point it at `streamlit_app.py`. `requirements.txt`
is picked up automatically.

**Docker / anything else** — start with:

```bash
streamlit run streamlit_app.py --server.port $PORT --server.address 0.0.0.0
```

## Data

`Synthetic_Build_Ready_748.xlsx` is **generated demonstration data and contains no
real company information**. Item codes, brand names, quantities, prices and stock
positions are all randomly generated.

Regenerate it any time:

```bash
python make_synthetic_data.py
```

The generator is self-contained — it hard-codes the distribution parameters it needs
and never reads a real workbook. What it reproduces is *shape*, so the model behaves
realistically:

| Property | Target |
|---|---|
| Rows / schema | 748 A-class parts, 39 columns, sheet `Build Ready` |
| Demand level | log-normal, median ~250/mo, heavy right tail |
| Demand volatility | CV log-normal, median ~0.98 |
| Intermittency | empirical zero-month distribution (median 11 of 12 active) |
| Unit price | log-normal per product group, median ~₹48, long tail |
| Fill rate | delivered / booked ≈ 88% |
| Stock position | `On Hand + On Order − PSO`, ~2.4× mean monthly demand, negatives included |
| Alert mix | ≈ 46% below safety · 18% below reorder · 36% healthy |

Seasonality uses a generic curve, not any real month-by-month pattern.

### Pointing it at real data

Set `DATA_FILE` in `streamlit_app.py` to a workbook with the same 39-column layout
(header on row 2, data from row 3; columns 16–27 delivered history, 28–39 booked
history). Nothing else needs to change.

`.gitignore` denies all spreadsheets by default and re-allows only the synthetic file,
so a real export dropped into this folder is ignored automatically rather than needing
a new rule. Check before your first commit:

```bash
git status --porcelain          # no .xlsx beyond the synthetic one
git check-ignore -v "Order Book data.xlsx"
```

## The model

| Quantity | Formula |
|---|---|
| Forecast | EMA of booked orders, α = 2/(N+1), N = 12 → 15.38% |
| σ | standard deviation of monthly orders |
| Variance % | σ ÷ forecast |
| Safety stock | Z · σ · √(lead time), Z = 1.645 (~95% service) |
| Reorder point | forecast · lead time + safety stock |
| Position | on hand + on order − PSO |

`N` and `Z` are live sliders in the sidebar; everything recomputes.

## Layout

| File | Purpose |
|---|---|
| `streamlit_app.py` | the whole app — data load, model, charts, UI |
| `make_synthetic_data.py` | regenerates the demo workbook |
| `Synthetic_Build_Ready_748.xlsx` | demo data (safe to publish) |
| `.streamlit/config.toml` | base theme; the app's own CSS handles dark mode |
