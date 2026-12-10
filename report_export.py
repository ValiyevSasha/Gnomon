from __future__ import annotations

import html
import io
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.drawing.image import Image as XLImage
from openpyxl.formatting.rule import DataBarRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from PIL import Image, ImageDraw
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image as RLImage, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer,
                                Table, TableStyle)
from svglib import fonts as svg_fonts
from svglib.svglib import svg2rlg

import engine

FONT_DIR = Path(__file__).parent / "static" / "fonts"
PDF_FONT = "GnomonSans"
PDF_FONT_BOLD = "GnomonSans-Bold"

MONTHS_SHORT = ["Yan", "Fev", "Mar", "Apr", "May", "İyn", "İyl", "Avq", "Sen", "Okt", "Noy", "Dek"]

_FILL_HDR = PatternFill("solid", fgColor="0F172A")
_FILL_SUB = PatternFill("solid", fgColor="1E293B")
_FILL_ZEBRA = PatternFill("solid", fgColor="F8FAFC")
_FILL_WHITE = PatternFill("solid", fgColor="FFFFFF")
_FILL_TOT = PatternFill("solid", fgColor="F1F5F9")
_FILL_PART = PatternFill("solid", fgColor="EFF6FF")
_FILL_SAVE = PatternFill("solid", fgColor="ECFDF5")

_FONT_HDR = Font(name="Segoe UI", size=10.5, bold=True, color="FFFFFF")
_FONT_TITLE = Font(name="Segoe UI", size=14, bold=True, color="0F172A")
_FONT_SEC = Font(name="Segoe UI", size=11, bold=True, color="0F172A")
_FONT_BODY = Font(name="Segoe UI", size=10, color="0F172A")
_FONT_MUTED = Font(name="Segoe UI", size=9.5, color="475569")
_FONT_PART = Font(name="Segoe UI", size=10, bold=True, color="1E40AF")
_FONT_WASTE = Font(name="Segoe UI", size=10, bold=True, color="B91C1C")
_FONT_SAVE = Font(name="Segoe UI", size=10, bold=True, color="047857")
_FONT_TOT = Font(name="Segoe UI", size=10.5, bold=True, color="0F172A")

_SIDE_THIN = Side(style="thin", color="E2E8F0")
_SIDE_DARK = Side(style="medium", color="0F172A")
_SIDE_DBL = Side(style="double", color="0F172A")

_BDR_CELL = Border(left=_SIDE_THIN, right=_SIDE_THIN, top=_SIDE_THIN, bottom=_SIDE_THIN)
_BDR_HDR = Border(left=_SIDE_THIN, right=_SIDE_THIN, top=_SIDE_DARK, bottom=_SIDE_DARK)
_BDR_TOT = Border(left=_SIDE_THIN, right=_SIDE_THIN, top=_SIDE_DARK, bottom=_SIDE_DBL)

def _fmt(val: float | int | None, dec: int = 0) -> str:
    if val is None or (isinstance(val, float) and (math.isnan(val) or math.isinf(val))):
        return "-"
    num = float(val)
    if dec == 0:
        s = f"{abs(num):,.0f}".replace(",", " ")
    else:
        s = f"{abs(num):,.{dec}f}".replace(",", " ").replace(".", ",")
    return ("-" if num < 0 else "") + s

def _est_row_height(row_vals: list[Any], col_widths: list[int], min_h: float = 22.0) -> float:
    max_lines = 1
    for val, w in zip(row_vals, col_widths):
        txt = str(val or "")
        usable = max(w - 3, 8)
        lines = 0
        for part in txt.splitlines() or [""]:
            lines += max(1, math.ceil(len(part) / usable))
        if lines > max_lines:
            max_lines = lines
    return max(min_h, max_lines * 14.5 + 8)

def _style_table_sheet(
    ws,
    df: pd.DataFrame,
    col_widths: list[int],
    center_cols: set[int] | None = None,
    num_cols: dict[int, str] | None = None,
    part_col: int | None = None,
    waste_cols: set[int] | None = None,
    save_cols: set[int] | None = None,
    databar_col: int | None = None,
    sum_cols: set[int] | None = None,
    start_row: int = 1,
) -> int:
    center_cols = center_cols or set()
    num_cols = num_cols or {}
    waste_cols = waste_cols or set()
    save_cols = save_cols or set()
    sum_cols = sum_cols or set()

    ncols = len(df.columns)
    for c_idx, name in enumerate(df.columns, 1):
        cell = ws.cell(row=start_row, column=c_idx, value=name)
        cell.fill = _FILL_HDR
        cell.font = _FONT_HDR
        cell.border = _BDR_HDR
        cell.alignment = Alignment(
            horizontal="center" if c_idx in center_cols else ("right" if c_idx in num_cols else "left"),
            vertical="center",
            wrap_text=True,
        )
    ws.row_dimensions[start_row].height = 30

    for c_idx, w in enumerate(col_widths, 1):
        ws.column_dimensions[get_column_letter(c_idx)].width = w

    nrows = len(df)
    for r_offset, (_, row) in enumerate(df.iterrows(), 1):
        r_idx = start_row + r_offset
        zebra = r_offset % 2 == 0
        row_vals = list(row.values)
        for c_idx, val in enumerate(row_vals, 1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.border = _BDR_CELL
            cell.fill = _FILL_ZEBRA if zebra else _FILL_WHITE
            cell.font = _FONT_BODY
            horiz = "left"
            if c_idx in center_cols:
                horiz = "center"
            elif c_idx in num_cols:
                horiz = "right"
                cell.number_format = num_cols[c_idx]
            if c_idx == part_col:
                cell.fill = _FILL_PART
                cell.font = _FONT_PART
                horiz = "center"
            elif c_idx in waste_cols:
                cell.font = _FONT_WASTE
            elif c_idx in save_cols:
                cell.fill = _FILL_SAVE
                cell.font = _FONT_SAVE
            cell.alignment = Alignment(horizontal=horiz, vertical="top", wrap_text=True)
        ws.row_dimensions[r_idx].height = _est_row_height(row_vals, col_widths)

    end_row = start_row + nrows
    if nrows > 0 and databar_col:
        col_ltr = get_column_letter(databar_col)
        ws.conditional_formatting.add(
            f"{col_ltr}{start_row + 1}:{col_ltr}{end_row}",
            DataBarRule(start_type="min", end_type="max", color="EF4444"),
        )

    if sum_cols and nrows > 0:
        tot_row = end_row + 1
        for c_idx in range(1, ncols + 1):
            cell = ws.cell(row=tot_row, column=c_idx)
            cell.fill = _FILL_TOT
            cell.border = _BDR_TOT
            cell.font = _FONT_TOT
            if c_idx == 1:
                cell.value = "CƏMİ"
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif c_idx in sum_cols:
                col_ltr = get_column_letter(c_idx)
                cell.value = f"=SUM({col_ltr}{start_row + 1}:{col_ltr}{end_row})"
                cell.number_format = num_cols.get(c_idx, "#,##0")
                cell.alignment = Alignment(horizontal="right", vertical="center")
                if c_idx in waste_cols:
                    cell.font = _FONT_WASTE
                elif c_idx in save_cols:
                    cell.font = _FONT_SAVE
            elif c_idx == 2:
                cell.value = f"{nrows} tapıntı"
                cell.font = _FONT_MUTED
                cell.alignment = Alignment(horizontal="left", vertical="center")
        ws.row_dimensions[tot_row].height = 26
        end_row = tot_row

    ws.freeze_panes = f"A{start_row + 1}"
    if ncols > 0:
        ws.auto_filter.ref = f"A{start_row}:{get_column_letter(ncols)}{start_row + nrows}"
    ws.views.sheetView[0].showGridLines = True
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    return end_row

def findings_excel_bytes(res: engine.Result, tariff: float = engine.DEFAULT_TARIFF, eq: pd.DataFrame | None = None) -> bytes:
    wb = Workbook()

    ws1 = wb.active
    ws1.title = "Tapıntılar"
    selected = engine.export_findings(res.findings)
    ft = engine.findings_table(selected)
    _style_table_sheet(
        ws1,
        ft,
        col_widths=[7, 15, 15, 18, 24, 46, 68],
        center_cols={1, 2, 3},
        num_cols={5: "#,##0"},
        part_col=4,
        waste_cols={5},
        databar_col=5,
        sum_cols={5},
    )

    ws2 = wb.create_sheet("Tədbirlər planı")
    ap = engine.action_plan_table(selected, tariff, eq)
    _style_table_sheet(
        ws2,
        ap,
        col_widths=[7, 23, 17, 34, 30, 56, 56, 20, 21, 19, 18, 16],
        center_cols={1, 2},
        num_cols={8: "#,##0", 9: "#,##0", 10: "#,##0", 11: "#,##0", 12: "#,##0"},
        part_col=3,
        waste_cols={8},
        save_cols={9, 10, 11, 12},
        databar_col=8,
        sum_cols={8, 9, 10, 11, 12},
    )

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

def _lerp_rgb(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * t)),
        int(round(c1[1] + (c2[1] - c1[1]) * t)),
        int(round(c1[2] + (c2[2] - c1[2]) * t)),
    )

def _ramp_rgb(stops: list[tuple[float, tuple[int, int, int]]], v: float) -> tuple[int, int, int]:
    if v <= stops[0][0]:
        return stops[0][1]
    for i in range(1, len(stops)):
        if v <= stops[i][0]:
            a, ca = stops[i - 1]
            b, cb = stops[i]
            return _lerp_rgb(ca, cb, (v - a) / max(b - a, 1e-9))
    return stops[-1][1]

_SEQ_RGB = [
    (0.00, (248, 250, 252)),
    (0.15, (219, 234, 254)),
    (0.40, (147, 197, 253)),
    (0.65, (59, 130, 246)),
    (0.85, (29, 78, 216)),
    (1.00, (30, 58, 138)),
]
_DIV_RGB = [
    (-1.0, (29, 78, 216)),
    (-0.4, (147, 197, 253)),
    (0.0, (248, 250, 252)),
    (0.4, (252, 165, 165)),
    (1.0, (220, 38, 38)),
]

def render_heatmap_png(df: pd.DataFrame, findings: list, mode: str = "load") -> bytes:
    dates = list(pd.date_range(df.date.min(), df.date.max(), freq="D"))
    nd = max(len(dates), 1)
    d_idx = {d: i for i, d in enumerate(dates)}

    mat = np.full((24, nd), np.nan, dtype=float)
    vals = df["kwh"].to_numpy(float) if mode == "load" else (df["kwh"] - df["expected"]).to_numpy(float)
    for dt, hr, v in zip(df["date"], df["hour"], vals):
        if 0 <= int(hr) < 24:
            mat[int(hr), d_idx[dt]] = v

    pad_l, pad_r, pad_t, pad_b = 58, 20, 14, 52 if mode == "load" else 28
    cw, ch = 3, 10
    plot_w, plot_h = nd * cw, 24 * ch
    W, H = pad_l + plot_w + pad_r, pad_t + plot_h + pad_b

    img = Image.new("RGB", (W, H), (255, 255, 255))
    draw = ImageDraw.Draw(img)

    if mode == "load":
        zmax = float(np.nanpercentile(mat, 99)) if np.isfinite(mat).any() else 1.0
        zmax = max(zmax, 1.0)
        for h in range(24):
            y0 = pad_t + h * ch
            for i in range(nd):
                v = mat[h, i]
                col = (241, 245, 249) if np.isnan(v) else _ramp_rgb(_SEQ_RGB, min(1.0, max(0.0, v / zmax)))
                x0 = pad_l + i * cw
                draw.rectangle([x0, y0, x0 + cw - 1, y0 + ch - 1], fill=col)
    else:
        lim = float(np.nanpercentile(np.abs(mat), 99)) if np.isfinite(mat).any() else 1.0
        lim = max(lim, 1.0)
        for h in range(24):
            y0 = pad_t + h * ch
            for i in range(nd):
                v = mat[h, i]
                col = (241, 245, 249) if np.isnan(v) else _ramp_rgb(_DIV_RGB, max(-1.0, min(1.0, v / lim)))
                x0 = pad_l + i * cw
                draw.rectangle([x0, y0, x0 + cw - 1, y0 + ch - 1], fill=col)

    draw.rectangle([pad_l, pad_t, pad_l + plot_w, pad_t + plot_h], outline=(203, 213, 225))
    for h in (0, 6, 12, 18, 23):
        yy = pad_t + h * ch + 1
        draw.text((10, yy), f"{h:02d}:00", fill=(71, 85, 105))

    strip_y = pad_t + plot_h + 6
    if mode == "load":
        draw.rectangle([pad_l, strip_y, pad_l + plot_w, strip_y + 14], fill=(248, 250, 252), outline=(226, 232, 240))
        d_str = [f"{pd.Timestamp(d):%Y-%m-%d}" for d in dates]
        for f in findings:
            x0 = next((i for i, s in enumerate(d_str) if s >= f.start), None)
            x1 = next((i for i in range(len(d_str) - 1, -1, -1) if d_str[i] <= f.end), None)
            if x0 is not None and x1 is not None and x1 >= x0:
                col = (252, 165, 165) if f.kind == "təkrarlanan" else (220, 38, 38)
                draw.rectangle([pad_l + x0 * cw, strip_y + 3, pad_l + (x1 + 1) * cw, strip_y + 11], fill=col)

    label_y = strip_y + (20 if mode == "load" else 4)
    seen_m = set()
    for i, d in enumerate(dates):
        ts = pd.Timestamp(d)
        if ts.month not in seen_m:
            seen_m.add(ts.month)
            xx = pad_l + i * cw
            draw.line([xx, pad_t + plot_h, xx, pad_t + plot_h + 3], fill=(148, 163, 184))
            draw.text((xx + 2, label_y), MONTHS_SHORT[ts.month - 1], fill=(71, 85, 105))

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()

def _esc(s: Any) -> str:
    return html.escape(str(s), quote=True)

def _svg_wrap(w: int, h: int, body: str) -> str:
    body = body.replace('font-weight="600"', 'font-weight="bold"').replace("<text ", f'<text font-family="{PDF_FONT}" ')
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">{body}</svg>'

def _svg_monthly(df: pd.DataFrame) -> str:
    m = df.groupby("month").agg(act=("kwh", "sum"), exp=("expected", "sum")).reset_index().sort_values("month")
    W, H, pl, pr, pt, pb = 620, 250, 52, 16, 28, 34
    pw, ph = W - pl - pr, H - pt - pb
    ymax = max(float(m["act"].max()), float(m["exp"].max()), 1.0) / 1000.0 * 1.12
    parts = [
        '<rect x="52" y="8" width="10" height="10" rx="2" fill="#1d4ed8"/>'
        '<text x="66" y="17" font-size="11" fill="#334155">Faktiki (MVt·saat)</text>'
        '<line x1="176" y1="13" x2="196" y2="13" stroke="#334155" stroke-width="2" stroke-dasharray="4 3"/>'
        '<text x="202" y="17" font-size="11" fill="#334155">Normal yük (model)</text>'
    ]
    for frac in (0, 0.25, 0.5, 0.75, 1.0):
        yy = pt + ph * (1 - frac)
        parts.append(f'<line x1="{pl}" y1="{yy:.1f}" x2="{W - pr}" y2="{yy:.1f}" stroke="#f1f5f9"/>')
        parts.append(f'<text x="{pl - 6}" y="{yy + 4:.1f}" text-anchor="end" font-size="10.5" fill="#64748b">{_fmt(ymax * frac, 0)}</text>')

    step = pw / max(len(m), 1)
    bw = step * 0.56
    pts = []
    for idx, (_, r) in enumerate(m.iterrows()):
        cx = pl + (idx + 0.5) * step
        bh = (float(r["act"]) / 1000.0) / ymax * ph
        by = pt + ph - bh
        parts.append(f'<rect x="{cx - bw / 2:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="3" fill="#1d4ed8"/>')
        parts.append(f'<text x="{cx:.1f}" y="{H - 12}" text-anchor="middle" font-size="10.5" fill="#475569">{MONTHS_SHORT[int(r["month"]) - 1]}</text>')
        ey = pt + ph - (float(r["exp"]) / 1000.0) / ymax * ph
        pts.append((cx, ey))
    if pts:
        d_path = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))
        parts.append(f'<path d="{d_path}" fill="none" stroke="#334155" stroke-width="2" stroke-dasharray="4 3"/>')
        for x, y in pts:
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="#fff" stroke="#334155" stroke-width="1.8"/>')
    return _svg_wrap(W, H, "".join(parts))

def _svg_dayparts(res: engine.Result) -> str:
    part_names = engine.finding_parts(res.findings)
    pw_map = {p: 0.0 for p in part_names}
    for f in res.findings:
        pw_map[f.part] += f.excess_kwh
    W, H, pl, pr, pt, pb = 540, 250, 110, 74, 18, 28
    pw, ph = W - pl - pr, H - pt - pb
    xmax = max(max(pw_map.values()), 1.0) * 1.15
    step = ph / len(part_names)
    bh = step * 0.52
    parts = []
    for i, p in enumerate(part_names):
        v = pw_map[p]
        cy = pt + (i + 0.5) * step
        bw = (v / xmax) * pw
        col = "#dc2626" if v > 0 else "#e2e8f0"
        parts.append(f'<text x="{pl - 8}" y="{cy + 4:.1f}" text-anchor="end" font-size="11.5" fill="#334155">{_esc(p)}</text>')
        parts.append(f'<rect x="{pl}" y="{cy - bh / 2:.1f}" width="{max(bw, 2):.1f}" height="{bh:.1f}" rx="3" fill="{col}"/>')
        lbl = f"{_fmt(v, 0)} kVt·s" if v > 0 else "0"
        parts.append(f'<text x="{pl + bw + 6:.1f}" y="{cy + 4:.1f}" font-size="11" font-weight="600" fill="#0f172a">{lbl}</text>')
    return _svg_wrap(W, H, "".join(parts))

def _svg_temp_curve(df: pd.DataFrame) -> str:
    w = df[df["is_work"] & df["hour"].between(8, 17)].copy()
    if w.empty:
        return _svg_wrap(580, 240, '<text x="20" y="120" font-size="12" fill="#64748b">İş saatı ölçməsi yoxdur</text>')
    w["tb"] = (w["temp"] // 2) * 2
    g = w.groupby("tb").agg(act=("kwh", "median"), exp=("expected", "median")).reset_index().sort_values("tb")
    if g.empty:
        return _svg_wrap(580, 240, '<text x="20" y="120" font-size="12" fill="#64748b">Məlumat yoxdur</text>')
    W, H, pl, pr, pt, pb = 580, 240, 52, 16, 28, 34
    pw, ph = W - pl - pr, H - pt - pb
    ymin = min(float(g["act"].min()), float(g["exp"].min())) * 0.9
    ymax = max(float(g["act"].max()), float(g["exp"].max())) * 1.08
    tmin, tmax = float(g["tb"].min()), float(g["tb"].max())
    parts = [
        '<line x1="52" y1="13" x2="72" y2="13" stroke="#1d4ed8" stroke-width="2.4"/>'
        '<text x="78" y="17" font-size="11" fill="#334155">Faktiki (median)</text>'
        '<line x1="184" y1="13" x2="204" y2="13" stroke="#64748b" stroke-width="2" stroke-dasharray="4 3"/>'
        '<text x="210" y="17" font-size="11" fill="#334155">Normal model</text>'
    ]
    for frac in (0, 0.33, 0.66, 1.0):
        yy = pt + ph * (1 - frac)
        parts.append(f'<line x1="{pl}" y1="{yy:.1f}" x2="{W - pr}" y2="{yy:.1f}" stroke="#f1f5f9"/>')
        parts.append(f'<text x="{pl - 6}" y="{yy + 4:.1f}" text-anchor="end" font-size="10.5" fill="#64748b">{_fmt(ymin + (ymax - ymin) * frac, 0)}</text>')

    def _xy(t, v):
        x = pl + (t - tmin) / max(tmax - tmin, 1.0) * pw
        y = pt + ph - (v - ymin) / max(ymax - ymin, 1.0) * ph
        return x, y

    p_exp = " ".join(f"{'M' if i == 0 else 'L'}{_xy(r['tb'], r['exp'])[0]:.1f},{_xy(r['tb'], r['exp'])[1]:.1f}" for i, (_, r) in enumerate(g.iterrows()))
    p_act = " ".join(f"{'M' if i == 0 else 'L'}{_xy(r['tb'], r['act'])[0]:.1f},{_xy(r['tb'], r['act'])[1]:.1f}" for i, (_, r) in enumerate(g.iterrows()))
    parts.append(f'<path d="{p_exp}" fill="none" stroke="#64748b" stroke-width="2" stroke-dasharray="4 3"/>')
    parts.append(f'<path d="{p_act}" fill="none" stroke="#1d4ed8" stroke-width="2.4"/>')
    for idx, (_, r) in enumerate(g.iterrows()):
        x, y = _xy(r["tb"], r["act"])
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.2" fill="#1d4ed8"/>')
        if idx % 2 == 0:
            parts.append(f'<text x="{x:.1f}" y="{H - 12}" text-anchor="middle" font-size="10" fill="#475569">{int(r["tb"])}°C</text>')
    return _svg_wrap(W, H, "".join(parts))

def _svg_hourly_profile(df: pd.DataFrame) -> str:
    prof = df.groupby(["is_work", "hour"]).agg(k=("kwh", "median")).reset_index()
    w = prof[prof["is_work"]].sort_values("hour")
    nw = prof[~prof["is_work"]].sort_values("hour")
    W, H, pl, pr, pt, pb = 580, 240, 52, 16, 28, 34
    pw, ph = W - pl - pr, H - pt - pb
    w_max = float(w["k"].max()) if not w.empty else 0.0
    nw_max = float(nw["k"].max()) if not nw.empty else 0.0
    ymax = max(w_max, nw_max, 1.0) * 1.1
    parts = [
        '<line x1="52" y1="13" x2="72" y2="13" stroke="#1d4ed8" stroke-width="2.4"/>'
        '<text x="78" y="17" font-size="11" fill="#334155">İş günü</text>'
        '<line x1="138" y1="13" x2="158" y2="13" stroke="#d97706" stroke-width="2.4"/>'
        '<text x="164" y="17" font-size="11" fill="#334155">Qeyri-iş günü</text>'
    ]
    for frac in (0, 0.25, 0.5, 0.75, 1.0):
        yy = pt + ph * (1 - frac)
        parts.append(f'<line x1="{pl}" y1="{yy:.1f}" x2="{W - pr}" y2="{yy:.1f}" stroke="#f1f5f9"/>')
        parts.append(f'<text x="{pl - 6}" y="{yy + 4:.1f}" text-anchor="end" font-size="10.5" fill="#64748b">{_fmt(ymax * frac, 0)}</text>')

    def _path(sub):
        return " ".join(
            f"{'M' if i == 0 else 'L'}{pl + (int(r['hour']) / 23.0) * pw:.1f},{pt + ph - (float(r['k']) / ymax) * ph:.1f}"
            for i, (_, r) in enumerate(sub.iterrows())
        )

    parts.append(f'<path d="{_path(w)}" fill="none" stroke="#1d4ed8" stroke-width="2.4"/>')
    parts.append(f'<path d="{_path(nw)}" fill="none" stroke="#d97706" stroke-width="2.2"/>')
    for hr in range(0, 24, 3):
        xx = pl + (hr / 23.0) * pw
        parts.append(f'<text x="{xx:.1f}" y="{H - 12}" text-anchor="middle" font-size="10" fill="#475569">{hr:02d}:00</text>')
    return _svg_wrap(W, H, "".join(parts))

def _svg_cumulative(df: pd.DataFrame) -> str:
    d = df.groupby("date").agg(ex=("excess", "sum")).reset_index().sort_values("date")
    if d.empty:
        return _svg_wrap(580, 230, '<text x="20" y="115" font-size="12" fill="#64748b">Məlumat yoxdur</text>')
    cum = np.cumsum(d["ex"].to_numpy(float))
    W, H, pl, pr, pt, pb = 580, 230, 58, 16, 18, 30
    pw, ph = W - pl - pr, H - pt - pb
    ymin, ymax = min(0.0, float(cum.min())), max(float(cum.max()), 1.0) * 1.1
    parts = []
    for frac in (0, 0.5, 1.0):
        val = ymin + (ymax - ymin) * frac
        yy = pt + ph - (val - ymin) / max(ymax - ymin, 1.0) * ph
        parts.append(f'<line x1="{pl}" y1="{yy:.1f}" x2="{W - pr}" y2="{yy:.1f}" stroke="#f1f5f9"/>')
        parts.append(f'<text x="{pl - 6}" y="{yy + 4:.1f}" text-anchor="end" font-size="10.5" fill="#64748b">{_fmt(val / 1000, 0)}k</text>')
    n = max(len(cum) - 1, 1)
    pts = [(pl + (i / n) * pw, pt + ph - (v - ymin) / max(ymax - ymin, 1.0) * ph) for i, v in enumerate(cum)]
    y0 = pt + ph - (0.0 - ymin) / max(ymax - ymin, 1.0) * ph
    line_d = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))
    area_d = f"M{pts[0][0]:.1f},{y0:.1f} " + " ".join(f"L{x:.1f},{y:.1f}" for x, y in pts) + f" L{pts[-1][0]:.1f},{y0:.1f} Z"
    parts.append(f'<path d="{area_d}" fill="rgba(220,38,38,0.09)"/>')
    parts.append(f'<path d="{line_d}" fill="none" stroke="#dc2626" stroke-width="2"/>')
    if d["date"].dt.month.nunique() >= 10:
        for i, mname in enumerate(MONTHS_SHORT):
            xx = pl + (i / 11.5) * pw
            parts.append(f'<text x="{xx:.1f}" y="{H - 10}" font-size="10" fill="#475569">{mname}</text>')
    else:
        tick_idx = sorted({0, len(d) // 2, len(d) - 1})
        for idx in tick_idx:
            xx = pl + (idx / n) * pw
            anchor = "start" if idx == 0 else ("end" if idx == len(d) - 1 else "middle")
            parts.append(f'<text x="{xx:.1f}" y="{H - 10}" text-anchor="{anchor}" font-size="10" fill="#475569">{d.iloc[idx]["date"]:%d.%m.%Y}</text>')
    return _svg_wrap(W, H, "".join(parts))

def _svg_equipment(eq: pd.DataFrame) -> str:
    eq_s = eq.sort_values("kvt_saat", ascending=True)
    W, H, pl, pr, pt, pb = 580, 230, 175, 86, 14, 24
    pw, ph = W - pl - pr, H - pt - pb
    xmax = max(float(eq_s["kvt_saat"].max()) / 1000.0, 1.0) * 1.18
    step = ph / max(len(eq_s), 1)
    bh = step * 0.56
    parts = []
    for i, (_, r) in enumerate(eq_s.iterrows()):
        cy = pt + (i + 0.5) * step
        val = float(r["kvt_saat"]) / 1000.0
        bw = (val / xmax) * pw
        name = str(r["qrup"]).split(":")[0][:26]
        parts.append(f'<text x="{pl - 8}" y="{cy + 4:.1f}" text-anchor="end" font-size="11" fill="#334155">{_esc(name)}</text>')
        parts.append(f'<rect x="{pl}" y="{cy - bh / 2:.1f}" width="{max(bw, 2):.1f}" height="{bh:.1f}" rx="3" fill="#1d4ed8"/>')
        parts.append(f'<text x="{pl + bw + 6:.1f}" y="{cy + 4:.1f}" font-size="10.5" font-weight="600" fill="#0f172a">{_fmt(val, 1)} MVt·saat ({_fmt(r["pay_%"], 1)}%)</text>')
    return _svg_wrap(W, H, "".join(parts))

def _svg_empty_monthly(em: pd.DataFrame) -> str:
    W, H, pl, pr, pt, pb = 580, 230, 52, 16, 28, 30
    pw, ph = W - pl - pr, H - pt - pb
    ymax = max(float(em["faktiki"].max()), float(em["boş_bina_norması"].max()), 1.0) * 1.12
    parts = [
        '<rect x="52" y="8" width="10" height="10" rx="2" fill="#d97706"/>'
        '<text x="66" y="17" font-size="11" fill="#334155">Qeyri-iş günü faktiki</text>'
        '<line x1="186" y1="13" x2="206" y2="13" stroke="#334155" stroke-width="2" stroke-dasharray="4 3"/>'
        '<text x="212" y="17" font-size="11" fill="#334155">Boş bina norması</text>'
    ]
    step = pw / max(len(em), 1)
    bw = step * 0.52
    pts = []
    for idx, (_, r) in enumerate(em.iterrows()):
        cx = pl + (idx + 0.5) * step
        bh = float(r["faktiki"]) / ymax * ph
        parts.append(f'<rect x="{cx - bw / 2:.1f}" y="{pt + ph - bh:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="3" fill="#d97706"/>')
        parts.append(f'<text x="{cx:.1f}" y="{H - 10}" text-anchor="middle" font-size="10" fill="#475569">{MONTHS_SHORT[int(r["ay"]) - 1]}</text>')
        pts.append((cx, pt + ph - float(r["boş_bina_norması"]) / ymax * ph))
    if pts:
        d_path = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))
        parts.append(f'<path d="{d_path}" fill="none" stroke="#334155" stroke-width="2" stroke-dasharray="4 3"/>')
    return _svg_wrap(W, H, "".join(parts))

def _svg_finding_proof(res: engine.Result, f: engine.Finding) -> str:
    df = res.data
    sub = engine.proof_rows(df, f, 6)
    d = sub.groupby("date").agg(act=("kwh", "sum"), exp=("expected", "sum")).reset_index().sort_values("date")
    if len(d) > 45:
        d = d.tail(45)
    W, H, pl, pr, pt, pb = 540, 180, 48, 12, 22, 26
    pw, ph = W - pl - pr, H - pt - pb
    ymax = max(float(d["act"].max()), float(d["exp"].max()), 1.0) * 1.12
    parts = [
        '<rect x="48" y="5" width="9" height="9" rx="2" fill="#dc2626"/>'
        '<text x="61" y="13" font-size="10" fill="#334155">Anomal gün</text>'
        '<line x1="130" y1="9" x2="148" y2="9" stroke="#334155" stroke-width="1.8" stroke-dasharray="3 2"/>'
        '<text x="153" y="13" font-size="10" fill="#334155">Normal yük</text>'
    ]
    step = pw / max(len(d), 1)
    bw = max(2.0, step * 0.62)
    pts = []
    for i, (_, r) in enumerate(d.iterrows()):
        ds = f"{r['date']:%Y-%m-%d}"
        cx = pl + (i + 0.5) * step
        bh = float(r["act"]) / ymax * ph
        col = "#dc2626" if f.start <= ds <= f.end else "#93c5fd"
        parts.append(f'<rect x="{cx - bw / 2:.1f}" y="{pt + ph - bh:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="2" fill="{col}"/>')
        pts.append((cx, pt + ph - float(r["exp"]) / ymax * ph))
        if i == 0 or i == len(d) - 1 or i == len(d) // 2:
            parts.append(f'<text x="{cx:.1f}" y="{H - 8}" text-anchor="middle" font-size="9.5" fill="#64748b">{r["date"]:%d.%m}</text>')
    if pts:
        d_path = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))
        parts.append(f'<path d="{d_path}" fill="none" stroke="#334155" stroke-width="1.8" stroke-dasharray="3 2"/>')
    return _svg_wrap(W, H, "".join(parts))

def _pdf_fonts() -> None:
    if PDF_FONT in pdfmetrics.getRegisteredFontNames():
        return
    pdfmetrics.registerFont(TTFont(PDF_FONT, str(FONT_DIR / "WorkSans-Regular.ttf")))
    pdfmetrics.registerFont(TTFont(PDF_FONT_BOLD, str(FONT_DIR / "WorkSans-Bold.ttf")))
    pdfmetrics.registerFontFamily(PDF_FONT, normal=PDF_FONT, bold=PDF_FONT_BOLD, italic=PDF_FONT, boldItalic=PDF_FONT_BOLD)
    svg_fonts.register_font(PDF_FONT, str(FONT_DIR / "WorkSans-Regular.ttf"), rlgFontName=PDF_FONT)
    svg_fonts.register_font(PDF_FONT, str(FONT_DIR / "WorkSans-Bold.ttf"), weight="bold", rlgFontName=PDF_FONT_BOLD)

def _pdf_styles() -> dict[str, ParagraphStyle]:
    base = ParagraphStyle("base", fontName=PDF_FONT, fontSize=8.6, leading=11.2, textColor=colors.HexColor("#0f172a"))
    return {
        "base": base,
        "small": ParagraphStyle("small", parent=base, fontSize=7.6, leading=9.6, textColor=colors.HexColor("#475569")),
        "cell": ParagraphStyle("cell", parent=base, fontSize=7.6, leading=9.6),
        "head": ParagraphStyle("head", parent=base, fontName=PDF_FONT_BOLD, fontSize=7.6, leading=9.6, textColor=colors.white),
        "num": ParagraphStyle("num", parent=base, fontSize=7.6, leading=9.6, alignment=TA_RIGHT),
        "h1": ParagraphStyle("h1", parent=base, fontName=PDF_FONT_BOLD, fontSize=17, leading=21),
        "h2": ParagraphStyle("h2", parent=base, fontName=PDF_FONT_BOLD, fontSize=12, leading=15, spaceBefore=8, spaceAfter=6),
        "h3": ParagraphStyle("h3", parent=base, fontName=PDF_FONT_BOLD, fontSize=9.4, leading=12, spaceAfter=3),
        "kpi_l": ParagraphStyle("kpi_l", parent=base, fontSize=7.4, leading=9, textColor=colors.HexColor("#64748b")),
        "kpi_v": ParagraphStyle("kpi_v", parent=base, fontName=PDF_FONT_BOLD, fontSize=13.5, leading=16.5),
    }

def _pdf_chart(svg: str, width: float):
    drawing = svg2rlg(io.StringIO(svg))
    scale = width / drawing.width
    drawing.width, drawing.height = drawing.width * scale, drawing.height * scale
    drawing.scale(scale, scale)
    return drawing

def _pdf_table(rows: list[list[Any]], widths: list[float], st: dict, num_cols: set[int] = frozenset(),
               total: bool = False, tones: dict[int, str] | None = None) -> Table:
    tones = tones or {}
    data = [[Paragraph(_esc(c), st["head"]) for c in rows[0]]]
    for row in rows[1:]:
        cells = []
        for j, v in enumerate(row):
            text = _esc(v)
            if j in tones:
                text = f'<font color="{tones[j]}"><b>{text}</b></font>'
            cells.append(Paragraph(text, st["num"] if j in num_cols else st["cell"]))
        data.append(cells)
    t = Table(data, colWidths=widths, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, colors.HexColor("#e2e8f0")),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]
    for i in range(2, len(data), 2):
        style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f8fafc")))
    if total:
        style += [("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#f1f5f9")),
                  ("LINEABOVE", (0, -1), (-1, -1), 1, colors.HexColor("#0f172a"))]
    t.setStyle(TableStyle(style))
    return t

def _pdf_kpis(items: list[tuple[str, str, str, str]], width: float, st: dict) -> Table:
    cells = [[Paragraph(_esc(label), st["kpi_l"]),
              Paragraph(f'<font color="{tone}">{_esc(value)}</font>', st["kpi_v"]),
              Paragraph(_esc(note), st["small"])] for label, value, note, tone in items]
    t = Table([cells], colWidths=[width / len(items)] * len(items))
    t.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#e2e8f0")),
        ("INNERGRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#e2e8f0")),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
    ]))
    return t

def _pdf_panel(title: str, flow, width: float, st: dict) -> Table:
    t = Table([[Paragraph(_esc(title), st["h3"])], [flow]], colWidths=[width])
    t.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#e2e8f0")),
        ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return t

def _pdf_pairs(panels: list, width: float) -> list:
    out = []
    for i in range(0, len(panels), 2):
        pair = panels[i:i + 2] + ([""] if len(panels[i:i + 2]) == 1 else [])
        t = Table([pair], colWidths=[width / 2] * 2)
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        out.append(t)
    return out

def _pdf_footer(canvas, doc) -> None:
    canvas.saveState()
    canvas.setFont(PDF_FONT, 7.2)
    canvas.setFillColor(colors.HexColor("#64748b"))
    canvas.drawString(doc.leftMargin, 9 * mm, "Gnomon — Ümumi icmal hesabatı")
    canvas.drawRightString(doc.pagesize[0] - doc.rightMargin, 9 * mm, f"Səhifə {doc.page}")
    canvas.restoreState()

def overview_report_pdf(res: engine.Result, eq: pd.DataFrame | None, tariff: float = engine.DEFAULT_TARIFF) -> bytes:
    _pdf_fonts()
    st = _pdf_styles()
    df = res.data
    F = res.findings
    meta = res.audit.get("_meta", {})
    aud = {k: v for k, v in res.audit.items() if not k.startswith("_")}
    eng = engine.engineering_metrics(res)
    share = engine.SAVING_SHARE
    total = float(df["kwh"].sum())
    waste = float(sum(f.excess_kwh for f in F))
    prev = float(sum(f.preventable_kwh for f in F))
    imp = engine.energy_impact(waste * share)
    factors = engine.impact_factors()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=13 * mm, rightMargin=13 * mm,
                            topMargin=12 * mm, bottomMargin=15 * mm, title="Gnomon — Ümumi icmal",
                            author="Gnomon", subject=str(meta.get("Obyektin adı", "")))
    W = doc.width
    story: list = []

    story.append(Paragraph(_esc(meta.get("Obyektin adı", "Enerji analitikası icmalı")), st["h1"]))
    story.append(Paragraph(
        f"Dövr: <b>{_esc(aud.get('dövr', ''))}</b> · Analiz edilən saat: <b>{_fmt(aud.get('analizə daxil sətir', len(df)))}</b> · "
        f"Tarif: <b>{_fmt(tariff, 3)} AZN/kVt·saat</b> · Minimum tapıntı həcmi: <b>{_fmt(res.info.get('min_kwh', 0), 0)} kVt·saat</b>",
        st["small"]))
    story.append(Spacer(1, 5))
    if meta:
        items = list(meta.items())
        half = (len(items) + 1) // 2
        rows = []
        for i in range(half):
            row = []
            for k, v in (items[i], items[i + half] if i + half < len(items) else ("", "")):
                row += [Paragraph(f"<b>{_esc(k)}</b>", st["small"]), Paragraph(_esc(v), st["cell"])]
            rows.append(row)
        mt = Table(rows, colWidths=[W * 0.14, W * 0.36, W * 0.14, W * 0.36])
        mt.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#e2e8f0")),
                                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        story += [mt, Spacer(1, 8)]

    story.append(_pdf_kpis([
        ("Dövr üzrə istehlak", f"{_fmt(total / 1000, 1)} MVt·saat", f"{_fmt(total, 0)} kVt·saat", "#0f172a"),
        ("Aşkarlanan artıq istehlak", f"{_fmt(waste / 1000, 1)} MVt·saat", f"{_fmt(waste / max(total, 1) * 100, 2)}% · {len(F)} tapıntı", "#b91c1c"),
        ("Erkən xəbərdarlıqla önlənə bilən", f"{_fmt(prev / 1000, 1)} MVt·saat", f"artıqlığın {_fmt(prev / max(waste, 1) * 100, 0)}%-i", "#0f172a"),
        ("70% qənaət potensialı", f"{_fmt(imp['kwh'] * tariff, 0)} AZN", f"{_fmt(imp['kwh'], 0)} kVt·saat", "#047857"),
    ], W, st))
    story.append(Spacer(1, 6))
    story.append(_pdf_kpis([
        ("70% qənaətin təbii qaz ekvivalenti", f"{_fmt(imp['gas_m3'], 0)} m³", f"İES-də yandırılmayacaq qaz, {_fmt(factors['gas_m3_per_kwh'], 3)} m³/kVt·saat", "#047857"),
        ("70% qənaətlə CO2 azalması", f"{_fmt(imp['co2_kg'] / 1000, 1)} ton", f"{_fmt(factors['co2_kg_per_kwh'], 3)} kq CO2/kVt·saat", "#047857"),
        ("Bütün artıqlığın qaz ekvivalenti", f"{_fmt(engine.energy_impact(waste)['gas_m3'], 0)} m³", "100% aradan qaldırılsa", "#0f172a"),
        ("Bütün artıqlığın CO2 izi", f"{_fmt(engine.energy_impact(waste)['co2_kg'] / 1000, 1)} ton", "100% aradan qaldırılsa", "#0f172a"),
    ], W, st))
    story.append(Spacer(1, 6))
    slope = lambda v: ("+" + _fmt(v, 2)) if v is not None else "-"
    story.append(_pdf_kpis([
        ("Yük əmsalı", f"{_fmt(eng['load_factor_pct'], 1)}%", "orta / pik yük", "#0f172a"),
        ("Gecə / iş saatı nisbəti", f"{_fmt(eng['base_to_peak_pct'], 1)}%", "gecə baza yükü", "#0f172a"),
        ("Soyutma meyli (≥22°C)", slope(eng["cooling_slope"]), "kVt·saat / +1°C", "#0f172a"),
        ("İsitmə meyli (≤15°C)", slope(eng["heating_slope"]), "kVt·saat / −1°C", "#0f172a"),
        ("Model dəqiqliyi (R²)", _fmt(eng["clean_r2"], 3), f"MAE {_fmt(eng['clean_mae'], 1)} kVt·saat", "#047857"),
    ], W, st))
    story.append(Spacer(1, 4))
    story.append(Paragraph(f"CO2 və qaz ekvivalentinin mənbəyi: {_esc(factors['source'])}", st["small"]))

    story.append(PageBreak())
    story.append(Paragraph(f"Saatlıq enerji xəritələri ({df['date'].nunique()} gün × 24 saat)", st["h2"]))
    for title, mode in (("İlin yük xəritəsi və tapılmış israf dövrləri (aşağı zolaq)", "load"),
                        ("Artıq istehlak xəritəsi: faktiki − normal model (mavi: aşağı, qırmızı: artıq)", "diff")):
        png = render_heatmap_png(df, F, mode)
        iw, ih = Image.open(io.BytesIO(png)).size
        h = min(W * ih / iw, 78 * mm)
        story.append(Paragraph(_esc(title), st["h3"]))
        story.append(RLImage(io.BytesIO(png), width=h * iw / ih, height=h))
        story.append(Spacer(1, 6))

    half = W / 2 - 10
    panels = [
        _pdf_panel("Aylıq istehlak: faktiki və normal yük", _pdf_chart(_svg_monthly(df), half - 12), half, st),
        _pdf_panel("Artıq istehlak günün hissələri üzrə", _pdf_chart(_svg_dayparts(res), half - 12), half, st),
        _pdf_panel("İş saatlarında temperatur asılılığı", _pdf_chart(_svg_temp_curve(df), half - 12), half, st),
        _pdf_panel("24 saatlıq median profil: iş və qeyri-iş günü", _pdf_chart(_svg_hourly_profile(df), half - 12), half, st),
        _pdf_panel("Yığılan artıq istehlak", _pdf_chart(_svg_cumulative(df), half - 12), half, st),
    ]
    if eq is not None and not eq.empty:
        panels.append(_pdf_panel("Avadanlıq qrupları üzrə illik istehlak", _pdf_chart(_svg_equipment(eq), half - 12), half, st))
    if not res.empty_monthly.empty:
        panels.append(_pdf_panel("Boş bina norması, aylar üzrə", _pdf_chart(_svg_empty_monthly(res.empty_monthly), half - 12), half, st))
    story.append(PageBreak())
    story.append(Paragraph("Qrafiklər", st["h2"]))
    story += _pdf_pairs(panels, W)

    story.append(PageBreak())
    story.append(Paragraph("Tapıntı dosyeləri: problem, data sübutu, həll və qənaət", st["h2"]))
    if not F:
        story.append(Paragraph("Seçilmiş parametrlərlə normadan kənar dövr tapılmayıb.", st["base"]))
    for i, f in enumerate(sorted(F, key=lambda x: -x.excess_kwh), 1):
        pct = f.extra.get("pct", (f.actual_kwh / max(f.expected_kwh, 1e-9) - 1) * 100)
        fi = engine.energy_impact(f.excess_kwh * share)
        sols = "<br/>".join(f"{n}. {_esc(s)}" for n, s in enumerate(engine.solution_steps(f.part, f.mean_temp, f.kind), 1))
        text = [
            Paragraph(f'<b>#{i} · {_esc(f.part)} · {_esc(f.start)} – {_esc(f.end)}</b> ({f.days} gün) '
                      f'<font color="#b91c1c"><b>+{_fmt(f.excess_kwh, 0)} kVt·saat (+{_fmt(pct, 1)}%)</b></font>', st["base"]),
            Spacer(1, 3),
            Paragraph(f"<b>Problem.</b> {_esc(engine.problem_headline(f))}. {_esc(engine.matched_equipment(f.part, f.mean_temp, eq))}", st["cell"]),
            Paragraph(f"<b>Data sübutu.</b> {_esc(f.evidence)}", st["cell"]),
            Paragraph(f"<b>Təklif olunan həll.</b><br/>{sols}", st["cell"]),
            Paragraph(f"<b>Doğrulama və qənaət.</b> {_esc(engine.verification_rule(f))} 70% qənaət: "
                      f'<font color="#047857"><b>{_fmt(fi["kwh"], 0)} kVt·saat · {_fmt(fi["kwh"] * tariff, 0)} AZN · '
                      f'{_fmt(fi["gas_m3"], 0)} m³ qaz · {_fmt(fi["co2_kg"], 0)} kq CO2</b></font>', st["cell"]),
        ]
        card = Table([[text, _pdf_chart(_svg_finding_proof(res, f), W * 0.38)]], colWidths=[W * 0.58, W * 0.42])
        card.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#e2e8f0")),
            ("LINEBEFORE", (0, 0), (0, -1), 2.4, colors.HexColor("#dc2626")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        story += [KeepTogether(card), Spacer(1, 7)]

    story.append(PageBreak())
    story.append(Paragraph("1. Tapıntılar cədvəli", st["h2"]))
    ft = engine.findings_table(F)
    rows = [list(ft.columns)] + [[r["№"], r["Başlanğıc tarixi"], r["Son tarix"], r["Günün hissəsi"],
                                  _fmt(r["Artıq istehlak, kVt·saat"], 0), r["Ehtimal olunan səbəb"], r["Sübut (qısa)"]]
                                 for _, r in ft.iterrows()]
    rows.append(["CƏMİ", "", "", f"{len(F)} tapıntı", _fmt(waste, 0), f"Dövr üzrə istehlakın {_fmt(waste / max(total, 1) * 100, 2)}%-i", ""])
    story.append(_pdf_table(rows, [W * x for x in (0.04, 0.08, 0.08, 0.09, 0.08, 0.22, 0.41)], st, {0, 4}, True, {4: "#b91c1c"}))

    story.append(Paragraph("2. Tədbirlər planı və gözlənilən qənaət (70%)", st["h2"]))
    ap = engine.action_plan_table(F, tariff, eq)
    rows = [["№", "Dövr", "Problem", "Əlaqəli sistem", "Artıq, kVt·saat", "Qənaət, kVt·saat", "Qənaət, AZN", "Qaz, m³", "CO2, kq"]]
    rows += [[r["№"], r["Dövr"], r["Problem"], r["Əlaqəli sistem"], _fmt(r["Artıq istehlak, kVt·saat"], 0),
              _fmt(r["Gözlənilən qənaət 70%, kVt·saat"], 0), _fmt(r["Gözlənilən qənaət 70%, AZN"], 0),
              _fmt(r["Təbii qaz ekvivalenti, m³"], 0), _fmt(r["CO2 azalması, kq"], 0)] for _, r in ap.iterrows()]
    rows.append(["CƏMİ", f"{len(F)} tədbir", "", "", _fmt(waste, 0), _fmt(imp["kwh"], 0), _fmt(imp["kwh"] * tariff, 0),
                 _fmt(imp["gas_m3"], 0), _fmt(imp["co2_kg"], 0)])
    story.append(_pdf_table(rows, [W * x for x in (0.04, 0.12, 0.25, 0.21, 0.08, 0.08, 0.07, 0.07, 0.08)], st,
                            {0, 4, 5, 6, 7, 8}, True, {4: "#b91c1c", 5: "#047857", 6: "#047857", 7: "#047857", 8: "#047857"}))

    story.append(Paragraph("3. Temperatura görə fəsillər", st["h2"]))
    dd = df.groupby("date").agg(t=("temp", "mean"), kwh=("kwh", "sum")).reset_index()
    dd["season"] = dd["t"].apply(engine._season)
    rows = [["Fəsil", "Gün", "Orta °C", "Günlük orta, kVt·saat", "Cəmi, MVt·saat", "Tapıntı", "Artıq, kVt·saat"]]
    for s in ("isitmə", "keçid", "soyutma"):
        g = dd[dd["season"] == s]
        fs = [f for f in F if f.kind == "dövr" and engine._season(f.mean_temp) == s]
        rows.append([s.capitalize(), len(g), _fmt(g["t"].mean(), 1) if len(g) else "-", _fmt(g["kwh"].mean(), 0) if len(g) else "-",
                     _fmt(g["kwh"].sum() / 1000, 1), len(fs), _fmt(sum(f.excess_kwh for f in fs), 0)])
    story.append(_pdf_table(rows, [W * x for x in (0.16, 0.1, 0.12, 0.18, 0.16, 0.1, 0.18)], st, {1, 2, 3, 4, 5, 6}, tones={6: "#b91c1c"}))

    story.append(Paragraph("4. Qənaət ssenariləri", st["h2"]))
    sav = engine.savings_table(F, tariff)
    rows = [["Ssenari", "Qənaət, kVt·saat", "Erkən xəbərdarlıqla, kVt·saat", "Maliyyə qənaəti, AZN", "Təbii qaz, m³", "CO2, ton"]]
    rows += [[r["ssenari"], _fmt(r["qənaət, kVt·saat"], 0), _fmt(r["erkən xəbərdarlıqla, kVt·saat"], 0),
              _fmt(r["qənaət, AZN"], 0), _fmt(r["təbii qaz, m³"], 0), _fmt(r["CO2, ton"], 2)] for _, r in sav.iterrows()]
    story.append(_pdf_table(rows, [W * x for x in (0.2, 0.16, 0.2, 0.16, 0.14, 0.14)], st, {1, 2, 3, 4, 5},
                            tones={1: "#047857", 3: "#047857", 4: "#047857", 5: "#047857"}))

    story.append(Paragraph("5. Data audit", st["h2"]))
    rows = [["Göstərici", "Dəyər"]] + [[k[:1].upper() + k[1:], v if isinstance(v, str) else _fmt(v, 2 if isinstance(v, float) and v % 1 else 0)]
                                       for k, v in aud.items()]
    story.append(_pdf_table(rows, [W * 0.4, W * 0.6], st))

    doc.build(story, onFirstPage=_pdf_footer, onLaterPages=_pdf_footer)
    return buf.getvalue()

def overview_excel_bytes(res: engine.Result, eq: pd.DataFrame | None, alerts: list[dict], tariff: float = engine.DEFAULT_TARIFF) -> bytes:
    wb = Workbook()
    df = res.data
    F = res.findings
    eng = engine.engineering_metrics(res)
    total = float(df["kwh"].sum())
    waste = float(sum(f.excess_kwh for f in F))
    prev = float(sum(f.preventable_kwh for f in F))

    ws0 = wb.active
    ws0.title = "İcmal və Xəritələr"
    ws0["A1"] = f"Gnomon — Ümumi İcmal ({res.audit.get('_meta', {}).get('Obyektin adı', 'Obyekt')})"
    ws0["A1"].font = _FONT_TITLE
    ws0["A2"] = f"Dövr: {res.audit.get('dövr', '')} · {len(df)} saatlıq ölçmə · Tarif: {tariff:.3f} AZN/kVt·saat"
    ws0["A2"].font = _FONT_MUTED

    kpi_df = pd.DataFrame([
        {"Göstərici": "Dövr üzrə istehlak (kVt·saat)", "Dəyər": round(total, 0)},
        {"Göstərici": "Aşkarlanan artıq istehlak (kVt·saat)", "Dəyər": round(waste, 0)},
        {"Göstərici": "Önlənə bilən artıq istehlak (kVt·saat)", "Dəyər": round(prev, 0)},
        {"Göstərici": "70% qənaət (AZN)", "Dəyər": round(waste * engine.SAVING_SHARE * tariff, 0)},
        {"Göstərici": "70% qənaətin təbii qaz ekvivalenti (m³)", "Dəyər": round(engine.energy_impact(waste * engine.SAVING_SHARE)["gas_m3"], 0)},
        {"Göstərici": "70% qənaətlə CO2 azalması (ton)", "Dəyər": round(engine.energy_impact(waste * engine.SAVING_SHARE)["co2_kg"] / 1000, 2)},
        {"Göstərici": "Yük əmsalı (%)", "Dəyər": eng["load_factor_pct"]},
        {"Göstərici": "Model R² (normal saatlar)", "Dəyər": eng["clean_r2"]},
    ])
    _style_table_sheet(ws0, kpi_df, col_widths=[36, 18], num_cols={2: "#,##0.##"}, start_row=4)

    m = df.groupby("month").agg(act=("kwh", "sum"), exp=("expected", "sum")).reset_index().sort_values("month")
    mdf = pd.DataFrame({
        "Ay": [MONTHS_SHORT[int(x) - 1] for x in m["month"]],
        "Faktiki (MVt·saat)": (m["act"] / 1000).round(1).tolist(),
        "Normal yük (MVt·saat)": (m["exp"] / 1000).round(1).tolist(),
    })
    for c_idx, col in enumerate(mdf.columns, 4):
        c = ws0.cell(row=4, column=c_idx, value=col)
        c.fill, c.font, c.border = _FILL_HDR, _FONT_HDR, _BDR_HDR
        ws0.column_dimensions[get_column_letter(c_idx)].width = 16
    for r_i, (_, row) in enumerate(mdf.iterrows(), 5):
        for c_i, val in enumerate(row.values, 4):
            c = ws0.cell(row=r_i, column=c_i, value=val)
            c.border = _BDR_CELL
            c.font = _FONT_BODY
            if c_i > 4:
                c.number_format = "#,##0.0"

    if len(mdf) > 0:
        chart = BarChart()
        chart.title = "Aylıq istehlak: faktiki və normal yük (MVt·saat)"
        chart.y_axis.title = "MVt·saat"
        chart.width, chart.height = 18, 9
        max_m_row = 4 + len(mdf)
        data_ref = Reference(ws0, min_col=5, max_col=6, min_row=4, max_row=max_m_row)
        cats_ref = Reference(ws0, min_col=4, min_row=5, max_row=max_m_row)
        chart.add_data(data_ref, titles_from_data=True)
        chart.set_categories(cats_ref)
        ws0.add_chart(chart, "H4")

    ws0["A19"] = f"Yük xəritəsi ({df['date'].nunique()} gün × 24 saat)"
    ws0["A19"].font = _FONT_SEC
    img1 = XLImage(io.BytesIO(render_heatmap_png(df, F, "load")))
    img1.width, img1.height = 960, 260
    ws0.add_image(img1, "A20")

    ws0["A35"] = "Artıq istehlak xəritəsi (Faktiki − Normal model)"
    ws0["A35"].font = _FONT_SEC
    img2 = XLImage(io.BytesIO(render_heatmap_png(df, F, "diff")))
    img2.width, img2.height = 960, 240
    ws0.add_image(img2, "A36")

    ws_f = wb.create_sheet("Tapıntılar")
    _style_table_sheet(ws_f, engine.findings_table(F), [7, 15, 15, 18, 24, 46, 68], {1, 2, 3}, {5: "#,##0"}, 4, {5}, databar_col=5, sum_cols={5})

    ws_ap = wb.create_sheet("Tədbirlər planı")
    _style_table_sheet(ws_ap, engine.action_plan_table(F, tariff, eq), [7, 23, 17, 34, 30, 56, 56, 20, 21, 19, 18, 16], {1, 2}, {8: "#,##0", 9: "#,##0", 10: "#,##0", 11: "#,##0", 12: "#,##0"}, 3, {8}, {9, 10, 11, 12}, 8, {8, 9, 10, 11, 12})

    if eq is not None and not eq.empty:
        ws_eq = wb.create_sheet("Avadanlıq")
        _style_table_sheet(ws_eq, eq, [44, 20, 12], num_cols={2: "#,##0", 3: "0.0"})

    ws_sv = wb.create_sheet("Qənaət")
    _style_table_sheet(ws_sv, engine.savings_table(F, tariff), [26, 22, 26, 18, 18, 14], num_cols={2: "#,##0", 3: "#,##0", 4: "#,##0", 5: "#,##0", 6: "#,##0.00"}, save_cols={2, 4, 5, 6})

    ws_au = wb.create_sheet("Data audit")
    au_df = pd.DataFrame([(k, v) for k, v in res.audit.items() if not k.startswith("_")], columns=["Göstərici", "Dəyər"])
    _style_table_sheet(ws_au, au_df, [34, 28])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
