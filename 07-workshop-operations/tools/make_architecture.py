"""Draws images/architecture.png (Pillow). Run: python tools/make_architecture.py"""
import pathlib

from PIL import Image, ImageDraw, ImageFont

OUT = pathlib.Path(__file__).resolve().parents[1] / "images" / "architecture.png"
W, H = 1800, 760
img = Image.new("RGB", (W, H), "white")
d = ImageDraw.Draw(img)


def font(size, bold=False):
    for name in (("segoeuib.ttf" if bold else "segoeui.ttf"), ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


F_T, F_B, F_S = font(30, True), font(21, True), font(17)
INK, MUTED, LINE = "#1f2430", "#5b6478", "#9aa3b5"


def box(x, y, w, h, title, sub, fill, edge, dashed=False):
    if dashed:
        for i in range(x, x + w, 14):
            d.line([(i, y), (min(i + 7, x + w), y)], fill=edge, width=3)
            d.line([(i, y + h), (min(i + 7, x + w), y + h)], fill=edge, width=3)
        for j in range(y, y + h, 14):
            d.line([(x, j), (x, min(j + 7, y + h))], fill=edge, width=3)
            d.line([(x + w, j), (x + w, min(j + 7, y + h))], fill=edge, width=3)
    else:
        d.rounded_rectangle([x, y, x + w, y + h], 14, fill=fill, outline=edge, width=3)
    d.text((x + w / 2, y + 30), title, font=F_B, fill=INK, anchor="mm")
    for k, line in enumerate(sub.split("\n")):
        d.text((x + w / 2, y + 62 + k * 22), line, font=F_S, fill=MUTED, anchor="mm")


def arrow(x1, y1, x2, y2, label=""):
    d.line([(x1, y1), (x2, y2)], fill=LINE, width=4)
    d.polygon([(x2, y2), (x2 - 14, y2 - 8), (x2 - 14, y2 + 8)], fill=LINE)
    if label:
        d.text(((x1 + x2) / 2, y1 - 16), label, font=F_S, fill=MUTED, anchor="mm")


d.text((40, 40), "Acme Motors workshop - operational system and analytics replica", font=F_T, fill=INK)
d.text((40, 82), "Top: the operational database is the system of record; analytics get a one-way, read-only copy. Bottom: this replica (dashed)", font=F_S, fill=MUTED)

y = 170
box(40, y, 250, 120, "Workshop app", "appointments, repairs,\nstock, invoicing", "#eef2ff", "#4E5185")
box(350, y, 250, 120, "Operational DB", "system of record\nkeys, checks, audit log", "#eef2ff", "#4E5185")
box(660, y, 270, 120, "Read-only replica", "incremental, one way\nthe app never writes here", "#fff4e6", "#E69F00")
box(990, y, 270, 120, "Analytics lakehouse", "Unity Catalog,\nsame tables, typed", "#fff4e6", "#E69F00")
arrow(290, y + 60, 350, y + 60)
arrow(600, y + 60, 660, y + 60)
arrow(930, y + 60, 990, y + 60)

y2 = 400
box(40, y2, 300, 140, "Synthetic generator", "Python, fixed seed\noperational tables,\nmonthly CSV per table", "#f4f4f6", "#5b6478", dashed=True)
box(400, y2, 260, 140, "UC Volume: landing", "stands in for the\nreplica feed", "#f4f4f6", "#5b6478", dashed=True)
arrow(340, y2 + 70, 400, y2 + 70, "writes")
arrow(660, y2 + 70, 720, y2 + 70)
d.line([(1125, 290), (1125, 350), (790, 350), (790, y2)], fill=LINE, width=4)

x0 = 720
for i, (t, s, fill, edge) in enumerate([
    ("Bronze", "14 streaming tables\nraw strings + lineage", "#fdf1e7", "#B6652E"),
    ("Silver", "typed, deduplicated\ndata-quality expectations", "#eef1f6", "#6b7a99"),
    ("Gold", "appointments, campaigns,\nmechanics, stock", "#fff8db", "#B8960C"),
]):
    box(x0 + i * 250, y2, 220, 140, t, s, fill, edge)
    if i:
        arrow(x0 + i * 250 - 30, y2 + 70, x0 + i * 250, y2 + 70)
d.text((x0 + 345, y2 - 22), "Lakeflow Spark Declarative Pipeline (serverless)", font=F_S, fill=MUTED, anchor="mm")

box(1490, 310, 270, 110, "Metric view", "governed KPI definitions", "#e8f6ef", "#009E73")
box(1490, 460, 270, 100, "Genie space", "natural-language Q&A", "#e8f6ef", "#009E73")
box(1490, 600, 270, 100, "AI/BI dashboard", "workshop overview", "#e8f6ef", "#009E73")
arrow(1440, y2 + 70, 1490, 365)
arrow(1440, y2 + 70, 1490, 510)
arrow(1440, y2 + 70, 1490, 650)

d.text((40, 700), "Deployed as one Declarative Automation Bundle (schema, volume, pipeline, job, dashboard). Genie space is created from genie/.",
       font=F_S, fill=MUTED)
OUT.parent.mkdir(exist_ok=True)
img.save(OUT)
print("written", OUT)
