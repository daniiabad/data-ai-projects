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


d.text((40, 40), "Acme Motors Plant A - quality analytics and Genie assistant", font=F_T, fill=INK)
d.text((40, 82), "Top: the migration, replayed on demand. Bottom: the daily lakehouse (synthetic source dashed)", font=F_S, fill=MUTED)

y = 170
box(40, y, 300, 120, "Legacy warehouse export", "one-off history up to cutover\nold names, text dates, codes", "#eef2ff", "#4E5185")
box(400, y, 300, 120, "New platform staging", "rolling window: rows vanish\nwhen the vehicle leaves", "#eef2ff", "#4E5185")
box(760, y, 300, 120, "Idempotent MERGE", "accumulate daily, never delete\nvalidate field by field", "#fff4e6", "#E69F00")
d.line([(190, y), (190, y - 30), (840, y - 30)], fill=LINE, width=4)
arrow(840, y - 30, 840, y)
arrow(700, y + 60, 760, y + 60)

y2 = 400
box(40, y2, 300, 140, "Synthetic generator", "Python, seed per day\n~33k vehicles, ~55k defects\n+1 production day per run", "#f4f4f6", "#5b6478", dashed=True)
box(400, y2, 260, 140, "UC Volume: landing", "one file per table\nand production day", "#f4f4f6", "#5b6478", dashed=True)
arrow(340, y2 + 70, 400, y2 + 70, "writes")
arrow(660, y2 + 70, 720, y2 + 70)
d.line([(1060, y + 60), (1100, y + 60), (1100, 350), (1095, 350)], fill=LINE, width=4)
d.text((1110, 350), "migrated_defects, checked against gold", font=F_S, fill=MUTED, anchor="lm")

x0 = 720
for i, (t, s, fill, edge) in enumerate([
    ("Bronze", "5 streaming tables\nraw strings + lineage", "#fdf1e7", "#B6652E"),
    ("Silver", "typed, deduplicated\ndata-quality expectations", "#eef1f6", "#6b7a99"),
    ("Gold", "vehicle quality, defects,\nKPI reconciliation", "#fff8db", "#B8960C"),
]):
    box(x0 + i * 250, y2, 220, 140, t, s, fill, edge)
    if i:
        arrow(x0 + i * 250 - 30, y2 + 70, x0 + i * 250, y2 + 70)
d.text((x0 + 345, y2 - 22), "Lakeflow Spark Declarative Pipeline (serverless)", font=F_S, fill=MUTED, anchor="mm")

box(1490, 330, 270, 110, "Metric view", "DPU, first-pass yield,\nrepair rate...", "#e8f6ef", "#009E73")
box(1490, 520, 270, 110, "Genie space", "natural-language Q&A\n11 trusted examples", "#e8f6ef", "#009E73")
arrow(1440, y2 + 70, 1490, 385)
arrow(1625, 440, 1625, 520)

d.text((40, 700), "Deployed as one Declarative Automation Bundle; a daily Lakeflow Job runs generator -> pipeline -> metric view -> KPI checks. The Genie space is created from genie/.",
       font=F_S, fill=MUTED)
OUT.parent.mkdir(exist_ok=True)
img.save(OUT)
print("written", OUT)
