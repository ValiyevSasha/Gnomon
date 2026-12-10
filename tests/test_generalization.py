import ast
import io
import math
import pathlib
import re
import tokenize

import numpy as np
import openpyxl
import pandas as pd
from fastapi.testclient import TestClient

import server

def _make_hourly_xlsx(
    start_date: str,
    days: int,
    area: float | None = 9200.0,
    staff: int | None = 420,
    drop_dates: set[str] | None = None,
    date_format: str = "iso",
    hour_format: str = "hhmm",
    drop_people: bool = False,
    with_metadata: bool = True,
    inject_anomalies: bool = True,
) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Dataset"
    if with_metadata:
        ws.append(["Gnomon Sınaq Dataseti"])
        ws.append(["Obyektin adı:", "Sınaq İnzibati Kompleksi B"])
        ws.append(["Obyektin təyinatı:", "İnzibati bina"])
        ws.append(["Obyektin sahəsi (m²):", area])
        ws.append(["İşçi sayı:", staff])
        ws.append(["İş günləri:", "Bazar ertəsi – Cümə"])
        ws.append(["İş saatları:", "08:00 – 18:00"])
        ws.append([])
        ws.append([])
    ws.append([
        "Tarix",
        "Saat",
        "Elektrik enerjisi sərfiyyatı (kVt·saat)",
        "İş / qeyri-iş günü",
        "İş / qeyri-iş saatı",
        "Xarici temperatur (°C)",
        "İşçi / istifadəçi sayı (mövcuddursa)",
        "Qeyd (mövcuddursa)",
    ])

    rng = np.random.default_rng(42)
    base = pd.date_range(start_date, periods=days, freq="D")
    drop_dates = drop_dates or set()
    for d_idx, dt in enumerate(base):
        iso = f"{dt:%Y-%m-%d}"
        if iso in drop_dates:
            continue
        is_work = dt.day_of_week < 5
        doy = dt.day_of_year
        t_mean = 16.0 - 11.5 * math.cos(2 * math.pi * (doy - 20) / 365.0)
        for hr in range(24):
            temp = round(t_mean + 4.5 * math.sin(2 * math.pi * (hr - 9) / 24.0) + float(rng.normal(0, 0.3)), 1)
            if is_work and 8 <= hr <= 17:
                ppl = float(round(360 - 18 * abs(hr - 12.5) + rng.normal(0, 5)))
                ppl = max(40.0, ppl)
            elif is_work and hr in (6, 7, 18, 19, 20):
                ppl = 45.0
            else:
                ppl = 6.0 if is_work else 8.0

            base_kwh = 52.0 + 0.55 * max(0.0, 14.0 - temp) + 0.35 * max(0.0, temp - 21.0)
            if is_work and 8 <= hr <= 17:
                load = base_kwh + 78.0 + 0.16 * ppl + 6.5 * max(0.0, temp - 22.0) + 4.2 * max(0.0, 15.0 - temp)
            elif is_work and hr in (5, 6, 7):
                load = base_kwh + 22.0 + 0.12 * ppl
            elif is_work and 18 <= hr <= 22:
                load = base_kwh + 18.0 + 0.12 * ppl
            else:
                load = base_kwh

            if inject_anomalies:
                if not is_work:
                    load += 24.0
                if is_work and 186 <= d_idx <= 200 and 8 <= hr <= 17:
                    load += 72.0
                if is_work and 10 <= d_idx <= 20 and hr in (23, 0, 1, 2, 3, 4):
                    load += 48.0

            load = round(max(10.0, load + float(rng.normal(0, 1.4))), 2)

            if date_format == "ddmmyyyy":
                d_cell = f"{dt:%d.%m.%Y}"
            elif date_format == "excel":
                d_cell = dt.to_pydatetime()
            else:
                d_cell = iso

            if hour_format == "range":
                h_cell = f"{hr:02d}:00-{hr:02d}:59"
            else:
                h_cell = f"{hr:02d}:00"

            p_cell = None if (drop_people and hr % 3 == 0) else (None if drop_people and not is_work else ppl)
            if drop_people:
                p_cell = None
            day_lbl = "İş günü" if is_work else "Qeyri-iş günü"
            hr_lbl = "İş saatı" if (is_work and 8 <= hr <= 17) else "Qeyri-iş saatı"
            ws.append([d_cell, h_cell, load, day_lbl, hr_lbl, temp, p_cell, None])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

def _make_equipment_xlsx() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "İllik Avadanlıq İstehlakı"
    ws.append(["Avadanlıq sınaq faylı"])
    ws.append([])
    ws.append([])
    ws.append(["Avadanlıq qrupu", "İllik istehlak, kVt·saat", "Payı, %"])
    rows = [
        ("Çiller və VRF soyutma sistemi", 120000, 42.9),
        ("AHU/VAV havalandırma", 65000, 23.2),
        ("İşıqlandırma və liftlər", 55000, 19.6),
        ("Server otağı", 40000, 14.3),
        ("CƏMİ", 280000, 100.0),
    ]
    for r in rows:
        ws.append(list(r))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

def _assert_finite_json(obj):
    if isinstance(obj, float):
        assert math.isfinite(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            _assert_finite_json(v)
    elif isinstance(obj, list):
        for v in obj:
            _assert_finite_json(v)

def test_unseen_full_year_2026_excel_end_to_end():
    c = TestClient(server.app)
    xbytes = _make_hourly_xlsx(
        "2026-01-01",
        days=365,
        area=9200.0,
        staff=420,
        drop_dates={"2026-05-10", "2026-05-11"},
        inject_anomalies=True,
    )
    f_tuple = ("dataset_2026_bina_b.xlsx", xbytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    pr = c.post("/api/preview", files={"file": f_tuple})
    assert pr.status_code == 200, pr.text
    aud = pr.json()
    assert aud["analizə daxil sətir"] == (365 - 2) * 24
    assert aud["çatışmayan saat"] == 48

    up = c.post("/api/upload", files={"file": f_tuple})
    assert up.status_code == 200, up.text
    fid = up.json()["file_id"]

    ar = c.get("/api/analyze", params={"file_id": fid})
    assert ar.status_code == 200, ar.text
    ad = ar.json()
    _assert_finite_json(ad)
    assert ad["hybrid"]["architecture"] == "hybrid"
    assert ad["engineering"]["clean_r2"] > 0.85
    assert ad["kpi"]["findings"] >= 3
    h = ad["hourly"]
    assert max(h["day_index"]) == len(h["dates"]) - 1
    assert any(f["part"] == "iş saatları" and "2026-07" in f["start"] for f in ad["findings"])
    assert any(f["part"] == "gecə" and "2026-01" in f["start"] for f in ad["findings"])
    assert any(f["kind"] == "təkrarlanan" for f in ad["findings"])

    er = c.post("/api/explain", json={"file_id": fid, "tariff": 0.14})
    assert er.status_code == 200, er.text
    ej = er.json()
    assert ej["ungrounded"] == []
    assert all(chk["valid"] for chk in ej["evidence_checks"])

    for q, exp_status, min_rows in [
        ("2026-07-15 tarixində istehlak necə olub?", "verified", 24),
        ("İyul ayında cəmi istehlak nə qədərdir?", "verified", 744),
        ("Ən böyük tapıntı hansıdır?", "verified", 1),
        ("Azərbaycanın paytaxtı haradır?", "out_of_scope", 0),
    ]:
        cr = c.post("/api/chat", json={"question": q, "file_id": fid, "tariff": 0.14})
        assert cr.status_code == 200, cr.text
        cj = cr.json()
        assert cj["status"] == exp_status
        assert cj["audit"]["rows_matched"] >= min_rows

    assert c.get("/api/export.xlsx", params={"file_id": fid}).content[:2] == b"PK"
    assert c.get("/api/export.csv", params={"file_id": fid}).status_code == 200
    ih = c.get("/api/export/icmal.pdf", params={"file_id": fid})
    assert ih.status_code == 200 and ih.content[:5] == b"%PDF-"
    ix = c.get("/api/export/icmal.xlsx", params={"file_id": fid})
    assert ix.status_code == 200 and ix.content[:2] == b"PK"

    br = c.get("/api/building/default", params={"file_id": fid})
    assert br.status_code == 200
    assert abs(br.json()["params"]["gross_area"] - 9200.0) < 1.0

def test_unseen_short_ddmmyyyy_missing_people_and_equipment():
    c = TestClient(server.app)
    xbytes = _make_hourly_xlsx(
        "2027-02-01",
        days=45,
        date_format="ddmmyyyy",
        hour_format="range",
        drop_people=True,
        with_metadata=False,
        inject_anomalies=True,
    )
    eqbytes = _make_equipment_xlsx()
    up = c.post(
        "/api/upload",
        files={
            "file": ("short_2027.xlsx", xbytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            "equipment": ("eq_2027.xlsx", eqbytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        },
    )
    assert up.status_code == 200, up.text
    fid = up.json()["file_id"]

    ad = c.get("/api/analyze", params={"file_id": fid}).json()
    _assert_finite_json(ad)
    assert ad["equipment"] is not None and len(ad["equipment"]) == 4
    assert all(p == 0 for p in ad["hourly"]["people"])

    assert c.post("/api/explain", json={"file_id": fid}).status_code == 200
    assert c.get("/api/export.xlsx", params={"file_id": fid}).content[:2] == b"PK"
    assert c.get("/api/export/icmal.pdf", params={"file_id": fid}).status_code == 200
    assert c.get("/api/export/icmal.xlsx", params={"file_id": fid}).content[:2] == b"PK"

def test_unseen_zero_findings_clean_building():
    c = TestClient(server.app)
    xbytes = _make_hourly_xlsx(
        "2026-03-01",
        days=60,
        date_format="excel",
        inject_anomalies=False,
    )
    up = c.post(
        "/api/upload",
        files={"file": ("clean_60d.xlsx", xbytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert up.status_code == 200, up.text
    fid = up.json()["file_id"]

    ad = c.get("/api/analyze", params={"file_id": fid, "sens": 4.0}).json()
    assert ad["findings"] == []
    assert c.post("/api/explain", json={"file_id": fid, "sens": 4.0}).json()["ungrounded"] == []
    for q in ["Ümumi icmal", "Ən böyük tapıntı hansıdır?", "70% qənaət nə qədərdir?"]:
        cr = c.post("/api/chat", json={"question": q, "file_id": fid, "sens": 4.0})
        assert cr.status_code == 200 and cr.json()["status"] == "verified"

    assert c.get("/api/export.xlsx", params={"file_id": fid, "sens": 4.0}).content[:2] == b"PK"
    assert c.get("/api/export.csv", params={"file_id": fid, "sens": 4.0}).status_code == 200
    assert c.get("/api/export/icmal.pdf", params={"file_id": fid, "sens": 4.0}).status_code == 200
    assert c.get("/api/export/icmal.xlsx", params={"file_id": fid, "sens": 4.0}).content[:2] == b"PK"

def test_no_comments_in_project_code():
    root = pathlib.Path(__file__).parent.parent
    py_files = [
        p for p in root.rglob("*.py")
        if not any(part in p.parts for part in (".agents", ".pytest_cache", "__pycache__", "vendor"))
    ]
    bad_py = []
    for p in py_files:
        src = p.read_text(encoding="utf-8")
        toks = list(tokenize.generate_tokens(io.StringIO(src).readline))
        for tok in toks:
            if tok.type == tokenize.COMMENT:
                bad_py.append(f"{p.name}:L{tok.start[0]}")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                if ast.get_docstring(node, clean=False) is not None:
                    bad_py.append(f"{p.name}:docstring@{getattr(node, 'lineno', 1)}")
    assert bad_py == [], f"Python fayllarında komment/docstring tapıldı: {bad_py}"

    idx_html = (root / "static" / "index.html").read_text(encoding="utf-8")
    assert "<!--" not in idx_html

    for css_name in ("app.css", "fonts.css"):
        css_txt = (root / "static" / css_name).read_text(encoding="utf-8")
        assert "/*" not in css_txt, f"{css_name} içində komment qalıb"

    for js_name in ("app.js", "building3d.js", "icons.js"):
        js_txt = (root / "static" / js_name).read_text(encoding="utf-8")
        assert not re.search(r"(?m)^\s*(//|/\*)", js_txt), f"{js_name} içində komment qalıb"
