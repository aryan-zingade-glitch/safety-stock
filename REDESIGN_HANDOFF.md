# Frontend redesign — handoff notes

Status as of 2026-09-13 (updated): **the redesign is implemented** in `streamlit_app.py`
and `.streamlit/config.toml`, and has been checked in headless Chrome (light, dark, row
selected, sidebar links). Nothing is committed. This file records the brief, the
research, and the plan the build followed.

---

## 1. The brief (from the user)

> Use this colour palette as the theme for the frontend, use the Pinterest link as the
> design backbone, and change the current frontend for this project. Keep most of the
> functionality similar, and add the changes that were suggested.

- **Target:** `streamlit_app.py`, the Streamlit dashboard. The README treats it as the
  main app. There is also an older static version in `dashboard/` (`index.html`,
  `app.js`, `chart.js`, `styles.css`); it is **not** part of this brief unless the user
  says so.
- **Design reference:** https://pin.it/2EhUvbQWf
- **Palette:** an image the user pasted into the chat (five red swatches). The image
  was never saved to disk, so the hex values below were read by eye. **Confirm them
  with the user** or sample the original image before finalising.

### Palette (estimated from the screenshot, lightest → darkest)

| Token | Hex (estimated) | Look |
|---|---|---|
| `RED_1` | `#F7979A` | light pink (largest swatch) |
| `RED_2` | `#F76A6A` | salmon |
| `RED_3` | `#F83434` | bright red |
| `RED_4` | `#F70000` | pure red |
| `RED_5` | `#C00000` | dark red |

---

## 2. The design reference

- The pin redirects to Pinterest pin `428334614577379488`.
- Source: Freepik, *"UI UX infographic dashboard UI design with graphs, charts and
  diagrams, web interface template"*, a **Premium (paid) vector**:
  https://www.freepik.com/premium-vector/ui-ux-infographic-dashboard-ui-design-with-graphs-charts-diagrams-web-interface-template_226949693.htm
- Full image: https://i.pinimg.com/originals/4a/e8/e6/4ae8e619b607d4c427c2a59d4e052790.jpg (626×447)
- **Licensing:** use it for layout and style ideas only. Don't copy the image or its
  assets into the repo.

### What the mockup does

- **Shell:** a white left sidebar with a square logo tile and icon + label nav, and a
  slim top bar with a search field on the left and a user chip on the right.
- **Canvas:** a pale grey background with a grid of white cards. Cards have large
  rounded corners, soft shadows and no heavy borders.
- **Colour use:** mostly neutral, with a few accents. Numbers and headings are in dark
  text.
- **Main chart:** a bar chart with a line drawn over it. Some bars are pale and one is
  dark (emphasis). Values show in small dark labels pinned above the bars. There are
  segmented "1 year / 3 years / 5 years" buttons and a Download button.
- **Other widgets:**
  - an area chart with a soft gradient fill
  - a pie chart with a legend underneath
  - a payments table with "Done" status tags
  - stat cards: a big number, a small green change badge (+1.10%) and a round icon
  - small bar charts in the bottom row

---

## 3. The current app (`streamlit_app.py`, 636 lines)

Environment checked: **Streamlit 1.58.0, Plotly 6.7.0, pandas 2.3.3, Node 24.11.1**.

| Area | Where | Notes |
|---|---|---|
| Config, palette constants | L25–57 | mint and peach accents, clay pastel KPI colours |
| Data load and model | L62–143 | `load_rows`, `ema_path`, `build`. **Don't change the maths.** |
| Format helpers | L146–169 | `inr` (Indian digit grouping), `q`, `pct` |
| CSS | L172–321 | `inject_css(dark)`; injected with `st.markdown` |
| Chart palette and layout | L327–354 | `chart_palette()`, `base_layout()` |
| Charts | L357–429 | ordered vs forecast, contribution, weights |
| Theme toggle | L435–445 | `st.toggle(key="theme_dark")`, **defaults to dark**, pinned top-right via the CSS `:has(.dark-toggle-anchor)` rules |
| Sidebar parameters | L448–461 | N slider, σ note, Z slider (in expanders) |
| Hero | L466–475 | large 64px title block |
| Formulas expander | L477–485 | |
| Filters and columns expander | L494–522 | keys `f_brand`, `f_pg`, `f_ig`, `f_status`, `f_search`, `f_cols`. The reset button pops these keys, so **keep the key names**. |
| Parts table | L539–568 | `st.dataframe` with `on_select="rerun"` and single-row selection |
| Selected-part KPI cards | L570–585 | 4 clay cards **in the sidebar**: purchase value, vs AOP/12, delivered vs ordered, customer fill |
| Detail | L587–635 | header plus 3 tabs: Ordered vs forecast, The arithmetic, The EMA month by month |

Status values: `belowss` (below safety), `below` (below reorder), `ok` (healthy).

---

## 4. The plan

### Design decisions

1. **Red conflicts with alert meaning.** In a stock dashboard, red normally means
   "below safety". To keep that readable:
   - Use `RED_5` as the brand accent: logo tile, active tab, primary buttons, focus
     rings.
   - Status colours are reserved and always shown with a text label:
     - Below safety → `RED_5` `#C00000`
     - Below reorder → `RED_2` `#F76A6A`
     - Healthy → a neutral grey (no green, because green isn't in the palette)
2. **Default to light mode.** The mockup is light. Keep the dark toggle, but flip the
   default to light (currently `theme_dark = True`) and build a matching warm dark
   theme.
3. **Font:** replace Inter / Inter Tight with **Geist** (Google Fonts) and use one
   family throughout. Use `tabular-nums` in tables and axis ticks only, not on large
   stat values.
4. **No made-up data.** The mockup's "+1.10%" badges need a comparison period we don't
   have. Use factual sub-labels instead, e.g. "46% of parts".
5. **No dead nav links.** Sidebar nav items must be real anchors to page sections
   (Overview, Parts, Selected part), not fake pages.

### Proposed tokens

| Token | Light | Dark |
|---|---|---|
| background | `#F7F2F2` | `#140E0F` |
| card | `#FFFFFF` | `#1E1617` |
| ink | `#1F1416` | `#F7EDED` |
| muted | `#7A6A6C` | `#A8999A` |
| line | `#EFE4E4` | `#2E2324` |

### Chart series colours (draft, not yet validated)

| Series | Light | Dark | Other cues besides colour |
|---|---|---|---|
| Ordered (bars) | `RED_1` | `#6B3A3C` | bars, not lines |
| Delivered | ink `#2A1E20` | `#F3E9E9` | 2px line with markers |
| EMA forecast | `RED_5` | `RED_3` | 2.5px solid line |
| Projection | same as forecast | same | dashed line, diamond marker |
| ±σ band | `RED_2` at ~12% opacity | `RED_3` at ~14% | filled area |
| Total consumption | grey `#A89A9B` | `#8C7C7E` | dotted line |
| AOP / 12 | `RED_3` | `RED_1` | thin long-dash line |

**Before finalising, run the dataviz skill's palette validator** on both light and dark
versions against the card surface. A palette of reds will likely fail the colour-blind
separation check, which is acceptable **only** because every series also differs by
mark type or dash style. Record the result.

### New page layout

```
SIDEBAR   logo tile + "Safety Stock / Planner"
          nav anchors: Overview · Parts · Selected part
          Parameters (the existing N / σ / Z expanders, unchanged)
          footnote: synthetic data

MAIN      Top bar: page title + subtitle (company · 748 A-class parts) | search input (f_search)
          Filter row: Brand | Product group | Item group | Status | "Columns" popover
                      (the popover holds the column multiselect + Reset)
          KPI row (4 cards, scoped to the filtered parts):
              Below safety (count, % of parts) — the one filled RED_5 card
              Below reorder (count, %)
              Fill rate (12-month delivered ÷ booked)
              Suggested purchase (₹ total, Indian grouping)
          Row: Demand trend (2/3 width) | Stock health donut (1/3 width)
              - trend = monthly sum of booked (area with gradient) + delivered (line), one y-axis
              - donut = below safety / below reorder / healthy; centre label = part count;
                legend with counts and %; 2px gaps between segments
          Formulas expander (kept)
          Parts card: count caption + table, with a new colour-coded "Status" column
          Selected part:
              no selection → empty-state card ("Select a part in the table…")
              selected     → header card (code, description, brand · group · unit price)
                             + the 4 existing KPI cards, moved from the sidebar into a row
                             + the 3 existing tabs, restyled
```

### Implementation notes

- **Cards:** `st.container(key="card_xyz")` gives the element the CSS class
  `st-key-card_xyz`. Style `[class*="st-key-card"]` as cards; this is steadier than
  guessing Streamlit's internal test IDs.
- **Plotly 6.7** supports:
  - `marker_cornerradius` for rounded bars
  - `fillgradient` for the area chart
  - `hoverlabel` with a dark background and white text, to match the mockup's value
    labels
- **Status column:** pass a pandas `Styler` to `st.dataframe` so only the Status cell
  is coloured. **Check that row selection and `column_config` number formats still
  work with a Styler.** If they don't, fall back to plain text labels.
- **Columns popover:** `st.popover("Columns")` can hold the multiselect and the Reset
  button. Reset must still pop all six `f_*` keys, including `f_search`, which moves to
  the top bar.
- **Keep the header CSS workaround.** The existing rules that let clicks through the
  header and hide Deploy / the menu are needed, or the pinned toggle stops working.
- **Chart text:** labels and values use text colours (ink or muted), never the series
  colour.
- **Charts:** don't use a second y-axis. Show a legend on every chart with 2+ series.
- **Don't change:** the model and numbers, the sliders, the filters, row selection, or
  the three detail tabs and their content.

---

## 5. Next steps

1. [ ] Confirm the five palette hex values with the user. The build uses the estimates
   above; they live in `RED_1`…`RED_5` at the top of `streamlit_app.py`.
2. [x] Run the palette validator and adjust the series colours. Colour-blind and
   normal-vision separation pass in both modes. The remaining "fails" are the
   deliberately grey series. Final values are in `SERIES` / `STATUS`: healthy grey is
   `#BFB2B3` in light mode, and "below reorder" is `RED_1` in dark mode.
3. [x] Rewrite the palette constants, `inject_css`, `chart_colors` (was
   `chart_palette`) and `base_layout`.
4. [x] Rebuild the page layout as above.
5. [x] Restyle the three existing detail charts.
6. [x] Run the app and check in the browser (headless Chrome over CDP; the script was in
   the session scratchpad):
   - light and dark themes
   - filters and the reset button
   - row selection
   - all three tabs
   - the sliders recompute
   - a narrow window
7. [x] Update the `.streamlit/config.toml` base colours. The README "Layout" table
   still reads correctly, so it's unchanged.
   - **Known limitation:** the parts table stays light in dark mode. Streamlit's data
     grid takes its colours from `config.toml`, not page CSS. The old app had the same
     behaviour.
8. [ ] Commit only when the user asks. `main` has a single commit (`8801c22`) and the
   working tree was clean before this file.

---

## 6. Resume prompt (paste into the new session)

> Read `REDESIGN_HANDOFF.md` in this repo and continue the Streamlit frontend redesign
> from section 5, "Next steps". Start by confirming the palette hex values with me.
