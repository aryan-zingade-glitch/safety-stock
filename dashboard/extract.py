# Extracts the source workbook -> dashboard/data.json
# Run: python dashboard/extract.py   (from project root)
import json, os, openpyxl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.environ.get("SAFETY_STOCK_WORKBOOK", os.path.join(ROOT, "Synthetic_Build_Ready_748.xlsx"))
OUT = os.path.join(ROOT, "dashboard", "data.json")

MONTHS = ["Jul-25","Aug-25","Sep-25","Oct-25","Nov-25","Dec-25",
          "Jan-26","Feb-26","Mar-26","Apr-26","May-26","Jun-26"]

wb = openpyxl.load_workbook(SRC, data_only=True)
ws = wb["Build Ready"]

note = ws.cell(1, 1).value  # methodology note from row 1

def num(v):
    if v is None: return 0
    try: return round(float(v), 4)
    except (TypeError, ValueError): return 0

rows = []
for r in range(3, ws.max_row + 1):
    code = ws.cell(r, 1).value
    if code is None:
        continue
    delivered = [num(ws.cell(r, 16 + i).value) for i in range(12)]  # P..AA
    booked    = [num(ws.cell(r, 28 + i).value) for i in range(12)]  # AB..AM
    rows.append({
        "code": str(code),
        "desc": ws.cell(r, 2).value or "",
        "itemGroup": ws.cell(r, 3).value or "",
        "brand": ws.cell(r, 4).value or "",
        "productGroup": ws.cell(r, 5).value or "",
        "cls": ws.cell(r, 6).value or "",
        "activeMonths": num(ws.cell(r, 7).value),
        "avgDemand": num(ws.cell(r, 8).value),
        "leadTime": num(ws.cell(r, 9).value),
        "moq": num(ws.cell(r, 10).value),
        "unitPrice": num(ws.cell(r, 11).value),
        "onHand": num(ws.cell(r, 12).value),
        "onOrder": num(ws.cell(r, 13).value),
        "pso": num(ws.cell(r, 14).value),
        "position": num(ws.cell(r, 15).value),
        "delivered": delivered,
        "booked": booked,
    })

payload = {
    "generatedFrom": os.path.basename(SRC),
    "note": note,
    "months": MONTHS,
    "count": len(rows),
    "rows": rows,
}

with open(OUT, "w", encoding="utf-8") as f:
    json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))

# Also emit a JS file so index.html works via file:// (double-click, no server).
OUT_JS = os.path.join(ROOT, "dashboard", "data.js")
with open(OUT_JS, "w", encoding="utf-8") as f:
    f.write("window.SS_DATA=")
    json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    f.write(";")

print(f"Wrote {len(rows)} rows -> {OUT} and {OUT_JS}")
