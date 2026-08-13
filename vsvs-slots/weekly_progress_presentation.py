#!/usr/bin/env python3
"""Weekly progress update: track-filtering pipeline (identify_underperforming_targets.py),
cross-split replication analysis, cell-line confound diagnostic, and next steps.
Style matches pi_update_presentation.py / build_presentation.py."""

from pathlib import Path
import csv

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from PIL import Image

NAVY   = RGBColor(0x1E, 0x3A, 0x5F)
TEAL   = RGBColor(0x0F, 0x76, 0x6E)
RUST   = RGBColor(0xB0, 0x4A, 0x2E)
INK    = RGBColor(0x22, 0x2A, 0x33)
MUTED  = RGBColor(0x5B, 0x66, 0x72)
GRAY   = RGBColor(0xF2, 0xF4, 0xF6)
GRAYLN = RGBColor(0xD8, 0xDD, 0xE3)
WHITE  = RGBColor(0xFF, 0xFF, 0xFF)

prs = Presentation()
prs.slide_width  = Inches(13.333)
prs.slide_height = Inches(7.5)
SW, SH = prs.slide_width, prs.slide_height
BLANK = prs.slide_layouts[6]


def slide(bg=WHITE):
    s = prs.slides.add_slide(BLANK)
    r = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, SW, SH)
    r.shadow.inherit = False
    r.fill.solid(); r.fill.fore_color.rgb = bg
    r.line.fill.background()
    return s


def rect(s, x, y, w, h, fill=None, line=None, lw=1.0, shape=MSO_SHAPE.RECTANGLE):
    sp = s.shapes.add_shape(shape, x, y, w, h)
    sp.shadow.inherit = False
    if fill is None:
        sp.fill.background()
    else:
        sp.fill.solid(); sp.fill.fore_color.rgb = fill
    if line is None:
        sp.line.fill.background()
    else:
        sp.line.color.rgb = line; sp.line.width = Pt(lw)
    return sp


def textbox(s, x, y, w, h, anchor=MSO_ANCHOR.TOP):
    tb = s.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.05)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    return tb, tf


def setpar(p, text, size, color=INK, bold=False, italic=False, align=PP_ALIGN.LEFT,
           space_after=6, level=0, font="Calibri"):
    p.text = text
    p.alignment = align
    p.space_after = Pt(space_after)
    p.level = level
    r = p.runs[0]
    r.font.size = Pt(size); r.font.color.rgb = color
    r.font.bold = bold; r.font.italic = italic
    r.font.name = font
    return p


def bullets(tf, items, size=18, lead_color=INK):
    for i, it in enumerate(items):
        text, level, bold = it if isinstance(it, tuple) else (it, 0, False)
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        marker = "•  " if level == 0 else "◦  "
        setpar(p, marker + text, size, lead_color if level == 0 else MUTED,
               bold=bold, space_after=9, level=level)


def kicker_title(s, kicker, title, kcolor=TEAL):
    kb, kf = textbox(s, Inches(0.75), Inches(0.55), Inches(11.8), Inches(0.4))
    setpar(kf.paragraphs[0], kicker.upper(), 13.5, kcolor, bold=True, space_after=0)
    tb, tf = textbox(s, Inches(0.75), Inches(0.92), Inches(11.8), Inches(0.95))
    setpar(tf.paragraphs[0], title, 29, NAVY, bold=True, space_after=0)


def pic_fit(s, path, cx, cy, max_w, max_h):
    iw, ih = Image.open(path).size
    ar = iw / ih
    w = max_w; h = int(w / ar)
    if h > max_h:
        h = max_h; w = int(h * ar)
    return s.shapes.add_picture(path, cx - w // 2, cy - h // 2, w, h)


def table(s, x, y, w, h, headers, rows, col_w_ratios=None, header_fill=NAVY,
          highlight_rows=None, font_size=13):
    n_cols = len(headers)
    n_rows = len(rows) + 1
    gs = s.shapes.add_table(n_rows, n_cols, x, y, w, h)
    tbl = gs.table
    if col_w_ratios:
        for i, ratio in enumerate(col_w_ratios):
            tbl.columns[i].width = int(w * ratio)
    highlight_rows = highlight_rows or set()
    for c, htext in enumerate(headers):
        cell = tbl.cell(0, c)
        cell.text = htext
        cell.fill.solid(); cell.fill.fore_color.rgb = header_fill
        p = cell.text_frame.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.runs[0]; r.font.size = Pt(font_size); r.font.bold = True; r.font.color.rgb = WHITE
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    for ri, row in enumerate(rows, start=1):
        is_hl = (ri - 1) in highlight_rows
        for c, val in enumerate(row):
            cell = tbl.cell(ri, c)
            cell.text = str(val)
            cell.fill.solid()
            cell.fill.fore_color.rgb = RGBColor(0xFC, 0xEC, 0xE8) if is_hl else (WHITE if ri % 2 else GRAY)
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER if c > 0 else PP_ALIGN.LEFT
            r = p.runs[0]; r.font.size = Pt(font_size)
            r.font.color.rgb = RUST if is_hl else INK
            r.font.bold = is_hl
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    return tbl


def pfmt(p):
    return f"{p:.5f}".rstrip("0") if p >= 1e-4 else f"{p:.1e}"


def read_rows(path):
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


CT = Path("results_targets_filtered_test")
CV = Path("results_targets_filtered_val")
CC = Path("results_targets_filtered_common")

sba_test = {r["stage"]: r for r in read_rows(CT / "summary_before_after_test.csv")}
sba_val = {r["stage"]: r for r in read_rows(CV / "summary_before_after_val.csv")}
common_rows = read_rows(CC / "summary_before_after_common.csv")
cellline_diag = read_rows(CC / "cellline_exclusion_diagnostic.csv")
common_excluded = read_rows(CC / "common_excluded_targets.csv")

n_val_ex = len(read_rows(CV / "underperforming_targets_val.csv"))
n_test_ex = len(read_rows(CT / "underperforming_targets_test.csv"))
n_common_ex = len(common_excluded)

# =====================================================================
# SLIDE 1 — TITLE
# =====================================================================
s = slide()
rect(s, 0, 0, Inches(0.35), SH, fill=NAVY)
rect(s, Inches(0.75), Inches(2.35), Inches(1.9), Inches(0.09), fill=TEAL)
tb, tf = textbox(s, Inches(0.75), Inches(2.55), Inches(11.4), Inches(2.2))
setpar(tf.paragraphs[0], "Weekly Progress Update", 42, NAVY, bold=True, space_after=14)
p = tf.add_paragraph()
setpar(p, "Track filtering, cross-split replication, and a cell-line confound",
       21, MUTED, space_after=0)
tb, tf = textbox(s, Inches(0.75), Inches(5.55), Inches(11.4), Inches(1.0))
setpar(tf.paragraphs[0], "Joshua Ye", 19, INK, bold=True, space_after=2)
p = tf.add_paragraph(); setpar(p, "2026-08-11", 15, MUTED, space_after=0)

# =====================================================================
# SECTION A — SLIDE 2: WHAT WAS BUILT
# =====================================================================
s = slide()
kicker_title(s, "A. Programming — Filtering Pipeline", "identify_underperforming_targets.py")
tb, tf = textbox(s, Inches(0.75), Inches(1.75), Inches(11.8), Inches(0.5))
setpar(tf.paragraphs[0],
       "New script, repo root, reuses compare_transfer_borzoi.py / filter_enformer_tracks.py style",
       15, MUTED, space_after=0)
steps = [
    ("1. Load", NAVY,
     ["Reads transfer_vs_filtered_borzoi_{split}.csv from results_comparison_{split}/",
      "Per-target table already has a winner column (transfer / borzoi / tie), "
      "0.01 tie tolerance applied upstream"]),
    ("2. Split by winner", TEAL,
     ["winner == \"borzoi\": transfer model loses beyond tolerance → excluded",
      "everything else (transfer wins + tie): kept",
      "Keyed by target_idx, not target_name — some genes (POLR2A, HNF4A, NFYA) "
      "have multiple tracks/cell-lines"]),
    ("3. Write artifacts", NAVY,
     ["New dir results_targets_filtered_{split}/ — results_comparison_{split}/ is never touched",
      "underperforming_targets_{split}.csv — excluded rows, full metadata + delta",
      "kept_targets_{split}.csv — the filtered target list to carry forward"]),
    ("4. Recompute + print", TEAL,
     ["summary_before_after_{split}.csv — mean/median r, % transfer wins, before vs. after",
      "6 figure sets (PNG+PDF) regenerated on the kept set only",
      "Printed to stdout for a quick sanity check each run"]),
]
cw, ch, gapx, gapy = Inches(5.75), Inches(2.15), Inches(0.3), Inches(0.15)
for i, (title, col, pts) in enumerate(steps):
    x = Inches(0.75) + (i % 2) * (cw + gapx)
    y = Inches(2.4) + (i // 2) * (ch + gapy)
    rect(s, x, y, cw, ch, fill=WHITE, line=GRAYLN, lw=1.25)
    rect(s, x, y, Inches(0.1), ch, fill=col)
    tb, tf = textbox(s, x + Inches(0.3), y + Inches(0.12), cw - Inches(0.5), Inches(0.4))
    setpar(tf.paragraphs[0], title, 15.5, col, bold=True, space_after=0)
    tb, tf = textbox(s, x + Inches(0.3), y + Inches(0.58), cw - Inches(0.5), ch - Inches(0.72))
    for j, t in enumerate(pts):
        p = tf.paragraphs[0] if j == 0 else tf.add_paragraph()
        setpar(p, "•  " + t, 12, INK, space_after=5)

# =====================================================================
# SECTION A — SLIDE 3: RESULT OF THE FILTER, BOTH SPLITS
# =====================================================================
s = slide()
kicker_title(s, "A. Programming — Filtering Pipeline", "Filter applied to val and test independently")
headers = ["Split", "Excluded", "Kept", "Mean transfer r\n(before → after)", "Mean borzoi r\n(before → after)", "% transfer wins\n(before → after)"]
rows = [
    ["Val", f"{n_val_ex}", sba_val["after (underperforming targets removed)"]["n_targets"],
     f"{float(sba_val['before (all targets)']['mean_transfer_r']):.3f} → {float(sba_val['after (underperforming targets removed)']['mean_transfer_r']):.3f}",
     f"{float(sba_val['before (all targets)']['mean_borzoi_r']):.3f} → {float(sba_val['after (underperforming targets removed)']['mean_borzoi_r']):.3f}",
     f"{float(sba_val['before (all targets)']['pct_transfer_wins']):.0f}% → {float(sba_val['after (underperforming targets removed)']['pct_transfer_wins']):.0f}%"],
    ["Test", f"{n_test_ex}", sba_test["after (underperforming targets removed)"]["n_targets"],
     f"{float(sba_test['before (all targets)']['mean_transfer_r']):.3f} → {float(sba_test['after (underperforming targets removed)']['mean_transfer_r']):.3f}",
     f"{float(sba_test['before (all targets)']['mean_borzoi_r']):.3f} → {float(sba_test['after (underperforming targets removed)']['mean_borzoi_r']):.3f}",
     f"{float(sba_test['before (all targets)']['pct_transfer_wins']):.0f}% → {float(sba_test['after (underperforming targets removed)']['pct_transfer_wins']):.0f}%"],
]
table(s, Inches(0.75), Inches(1.9), Inches(11.8), Inches(1.3), headers, rows,
      col_w_ratios=[0.1, 0.11, 0.1, 0.23, 0.23, 0.23], font_size=13.5)
tb, tf = textbox(s, Inches(0.75), Inches(3.55), Inches(11.8), Inches(1.1))
bullets(tf, [
    ("Each split filtered on its own per-target table: 183 → 150 (val, 33 excluded), "
     "183 → 149 (test, 34 excluded)", 0, False),
    ("But the two exclusion lists don't fully agree — 3 targets are borderline "
     "(discussed next)", 0, True),
], size=16)
rect(s, Inches(0.75), Inches(4.85), Inches(11.8), Inches(1.35), fill=GRAY, line=NAVY, lw=1.5)
tb, tf = textbox(s, Inches(1.05), Inches(4.85), Inches(11.2), Inches(1.35), MSO_ANCHOR.MIDDLE)
setpar(tf.paragraphs[0],
       "Consistent, split-independent gain: dropping the underperforming ~18% of targets raises "
       "the transfer model's mean r by ~0.02-0.024 and its win rate from ~66% to ~80% on both "
       "held-out splits.", 16, NAVY, bold=True, italic=True, space_after=0)

# =====================================================================
# SECTION B — SLIDE 4: THE QUESTION
# =====================================================================
s = slide()
kicker_title(s, "B. Findings — Chance or Real?", "Is underperformance chance, or genuinely harder-to-transfer tracks?", kcolor=RUST)
tb, tf = textbox(s, Inches(0.75), Inches(1.85), Inches(11.8), Inches(1.6))
bullets(tf, [
    ("Val and test are different genomic intervals — independent evaluations of the same model / targets", 0, False),
    ("If a target underperforms on BOTH splits, that's a much stronger signal than a single-split fluke: "
     "unlikely to be sampling noise happening twice", 0, False),
    ("Test: this is the cross-split replication check we ran to separate signal from chance", 0, True),
], size=18)
rect(s, Inches(0.75), Inches(4.1), Inches(11.8), Inches(2.3), fill=GRAY, line=NAVY, lw=1.5)
tb, tf = textbox(s, Inches(1.05), Inches(4.3), Inches(11.2), Inches(2.0))
setpar(tf.paragraphs[0], "Overlap between the two splits' excluded sets", 16, NAVY, bold=True, space_after=8)
bullets(tf, [
    (f"Excluded in val only: target 62 (NFYC) — |Δ| small, borderline", 0, False),
    (f"Excluded in test only: targets 47 (CTCF), 160 (SP1) — |Δ| small, borderline", 0, False),
    (f"Excluded in BOTH splits (replicated): {n_common_ex} of 183 targets — this is the trustworthy set", 0, True),
], size=15)

# =====================================================================
# SECTION B — SLIDE 5: THE CELL-LINE DIAGNOSTIC
# =====================================================================
_diagpng = CC / "cellline_exclusion_diagnostic.png"
s = slide()
kicker_title(s, "B. Findings — Chance or Real?", "The replicated exclusions are not TF-specific — they're cell-line-specific", kcolor=RUST)
diag_sorted = sorted(cellline_diag, key=lambda r: -float(r["pct_excluded"]))
headers = ["Cell line", "Excluded / total", "% excluded"]
rows = []
highlight = set()
zero_lines = []
for i, r in enumerate(diag_sorted):
    n_ex, n_tot = int(r["n_excluded_common"]), int(r["n_total"])
    pct = float(r["pct_excluded"])
    if pct == 0:
        zero_lines.append(r["target_cell_line"])
        continue
    rows.append([r["target_cell_line"], f"{n_ex} / {n_tot}", f"{pct:.1f}%"])
    if pct >= 50:
        highlight.add(len(rows) - 1)
rows.append([", ".join(zero_lines), f"0 / {sum(int(r['n_total']) for r in diag_sorted if float(r['pct_excluded'])==0)}", "0%"])
table(s, Inches(0.75), Inches(1.85), Inches(6.0), Inches(3.0), headers, rows,
      col_w_ratios=[0.45, 0.3, 0.25], font_size=13, highlight_rows=highlight)
if _diagpng.exists():
    pic_fit(s, str(_diagpng), Inches(10.1), Inches(3.7), Inches(6.4), Inches(4.6))
tb, tf = textbox(s, Inches(0.75), Inches(5.1), Inches(6.0), Inches(1.9))
bullets(tf, [
    ("HCT-116 (90/183 targets, the largest cell line) is almost never excluded (3.3%)", 0, False),
    ("LoVo and Caco-2 lose a majority of their targets (58.5%, 71.4%)", 0, True),
    ("7 other cell lines (25 targets combined): 0% excluded", 0, False),
], size=13.5)

# =====================================================================
# SECTION B — SLIDE 6: INTERPRETATION
# =====================================================================
s = slide()
kicker_title(s, "B. Findings — Chance or Real?", "Interpretation: revise the causal story", kcolor=RUST)
tb, tf = textbox(s, Inches(0.75), Inches(1.85), Inches(11.8), Inches(2.2))
bullets(tf, [
    (f"Cross-split replication is a valid screen for chance flukes — the {n_common_ex} replicated "
     "exclusions are not noise", 0, False),
    ("But the skew across cell lines rules out \"these TFs are intrinsically harder to transfer-learn\" "
     "as the explanation", 0, True),
    ("Most likely: a data/track-quality issue confined to LoVo and Caco-2 bigwigs — fewer replicates, "
     "different ChIP batch, lower sequencing depth — where Borzoi's baseline happens to hold up better "
     "and/or the transfer signal is noisier", 0, False),
], size=17.5)
rect(s, Inches(0.75), Inches(4.35), Inches(11.8), Inches(1.5), fill=GRAY, line=RUST, lw=1.5)
tb, tf = textbox(s, Inches(1.05), Inches(4.35), Inches(11.2), Inches(1.5), MSO_ANCHOR.MIDDLE)
setpar(tf.paragraphs[0],
       "Write-up framing: \"targets systematically underperforming across both splits, concentrated in "
       "LoVo/Caco-2\" — not a claim about TF-level learnability. Flag as a limitation; worth checking "
       "replicate count / sequencing depth for LoVo and Caco-2 bigwigs specifically.",
       16, RUST, bold=True, italic=True, space_after=0)
tb, tf = textbox(s, Inches(0.75), Inches(6.1), Inches(11.8), Inches(0.9))
bullets(tf, [
    ("Built a single split-independent filtered list on this replicated criterion: "
     "results_targets_filtered_common/ (151 targets kept, 32 excluded)", 0, True),
], size=15)

# =====================================================================
# SECTION B — SLIDE 7: COMMON FILTERED SET, RESULTS
# =====================================================================
s = slide()
kicker_title(s, "B. Findings — Chance or Real?", "Common filtered set: one target list, both splits", kcolor=RUST)
headers = ["Split", "Stage", "n", "Mean transfer r", "Mean borzoi r", "% transfer wins"]
rows = []
for r in common_rows:
    rows.append([r["split"], r["stage"].split(": ", 1)[1], r["n_targets"],
                 f"{float(r['mean_transfer_r']):.3f}", f"{float(r['mean_borzoi_r']):.3f}",
                 f"{float(r['pct_transfer_wins']):.1f}%"])
table(s, Inches(0.75), Inches(1.85), Inches(11.8), Inches(2.1), headers, rows,
      col_w_ratios=[0.12, 0.28, 0.1, 0.17, 0.17, 0.16], font_size=13)
tb, tf = textbox(s, Inches(0.75), Inches(4.25), Inches(11.8), Inches(1.3))
bullets(tf, [
    (f"32 targets excluded only if they underperform on BOTH val and test (the replicated criterion) "
     "— more conservative than each split's own 33/34-target filter", 0, False),
    ("151 targets kept, identical list applied to both splits — same gain shape: "
     "mean r +0.023 (val) / +0.023 (test), win rate ~79-81%", 0, False),
], size=15.5)
rect(s, Inches(0.75), Inches(5.7), Inches(11.8), Inches(1.1), fill=GRAY, line=NAVY, lw=1.5)
tb, tf = textbox(s, Inches(1.05), Inches(5.7), Inches(11.2), Inches(1.1), MSO_ANCHOR.MIDDLE)
setpar(tf.paragraphs[0],
       "results_targets_filtered_common/common_kept_targets.csv is the recommended target list "
       "for the paper's headline filtered comparison.",
       16.5, NAVY, bold=True, italic=True, space_after=0)

# =====================================================================
# SECTION C — SLIDE 8: NEXT STEPS
# =====================================================================
s = slide()
kicker_title(s, "C. Next Steps", "What's next")
tb, tf = textbox(s, Inches(0.75), Inches(1.85), Inches(11.8), Inches(4.5))
bullets(tf, [
    ("Enformer / AlphaGenome comparison — temporarily halted", 0, True),
    ("ACCRE undergoing repairs; Colab and personal machine aren't viable substitutes for these jobs", 1, False),
    ("Resumes once ACCRE is back — pipeline (baseline_enformer.py, compare_transfer_enformer.py) is ready to go", 1, False),
    ("Open decision: retrain including the underperforming tracks?", 0, True),
    ("Current consensus: not worth a week of effort — the bottleneck is the frozen Borzoi trunk "
     "embedding, which we aren't changing, so retraining the head is unlikely to fix a track-quality "
     "issue in the input data", 1, False),
    ("Paper draft (research_paper_draft.md) exists — will bring PI a preliminary report next week "
     "to align on scope before going further", 0, True),
], size=18)

prs.save("weekly_progress.pptx")
print("Saved weekly_progress.pptx —", len(prs.slides._sldIdLst), "slides")
