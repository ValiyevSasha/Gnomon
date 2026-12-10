from __future__ import annotations

import io
import json
import math
import re
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

DEFAULT_FLOORS = 12
DEFAULT_ROOMS = 55
DEFAULT_FLOOR_HEIGHT = 3.6

def poly_area(p) -> float:
    a = 0.0
    for i in range(len(p)):
        x1, y1 = p[i]
        x2, y2 = p[(i + 1) % len(p)]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2

def point_in_poly(x, y, p) -> bool:
    inside = False
    j = len(p) - 1
    for i in range(len(p)):
        xi, yi = p[i]
        xj, yj = p[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi:
            inside = not inside
        j = i
    return inside

def centroid(p):
    xs, ys = zip(*p)
    return sum(xs) / len(xs), sum(ys) / len(ys)

def _rect(x0, y0, w, d):
    return [[round(x0, 3), round(y0, 3)], [round(x0 + w, 3), round(y0, 3)],
            [round(x0 + w, 3), round(y0 + d, 3)], [round(x0, 3), round(y0 + d, 3)]]

def _floor_label(i: int) -> str:
    return f"{i}-ci mərtəbə" if i in (1, 2, 5, 7, 8, 11, 12) else (
        f"{i}-cü mərtəbə" if i in (3, 4) else f"{i}-cı mərtəbə" if i in (6, 9, 10) else f"{i}. mərtəbə")

def _finish(model: dict) -> dict:
    rooms = [r for f in model["floors"] for r in f["rooms"]]
    fp = model["footprint"]
    xs = [x for x, _ in fp]
    ys = [y for _, y in fp]
    top = max(f["elevation"] + f["height"] for f in model["floors"])
    model["size"] = {"w": round(max(xs) - min(xs), 2), "d": round(max(ys) - min(ys), 2), "h": round(top, 2)}
    model["stats"] = {
        "floors": len(model["floors"]),
        "rooms": len(rooms),
        "rooms_per_floor": [len(f["rooms"]) for f in model["floors"]],
        "footprint_m2": round(poly_area(fp), 1),
        "gross_m2": round(poly_area(fp) * len(model["floors"]), 0),
        "room_m2": round(sum(r["area"] for r in rooms), 0),
    }
    return model

def default_model(floors: int = DEFAULT_FLOORS, rooms_per_floor: int = DEFAULT_ROOMS,
                  gross_area: float = 18600.0, floor_height: float = DEFAULT_FLOOR_HEIGHT,
                  aspect: float = 2.5) -> dict:
    floors = int(max(1, min(60, floors)))
    rooms_per_floor = int(max(4, min(200, rooms_per_floor)))
    A = gross_area / floors
    W = math.sqrt(A * aspect)
    D = A / W
    r = min(6.0, max(3.5, D * 0.24))
    c = 2.0
    segs = [
        (0, 0, W, r, "x"), (0, D - r, W, r, "x"),
        (0, r, r, D - 2 * r, "y"), (W - r, r, r, D - 2 * r, "y"),
    ]
    core = None
    inner_d = D - 2 * (r + c)
    inner_w = W - 2 * (r + c)
    if inner_d >= 6 and inner_w >= 16:
        core_w = max(10.0, inner_w * 0.24)
        x0 = r + c
        y0 = r + c
        side = (inner_w - core_w) / 2
        half = inner_d / 2
        for sx in (x0, x0 + side + core_w):
            segs += [(sx, y0, side, half, "x"), (sx, y0 + half, side, half, "x")]
        core = _rect(x0 + side, y0, core_w, inner_d)
    lengths = [s[2] if s[4] == "x" else s[3] for s in segs]
    raw = [rooms_per_floor * L / sum(lengths) for L in lengths]
    cnt = [max(1, int(v)) for v in raw]
    while sum(cnt) < rooms_per_floor:
        i = max(range(len(raw)), key=lambda k: raw[k] - cnt[k])
        cnt[i] += 1
    while sum(cnt) > rooms_per_floor:
        i = max(range(len(raw)), key=lambda k: (cnt[k] - raw[k]) if cnt[k] > 1 else -9)
        cnt[i] -= 1
    plan = []
    for (x0, y0, w, d, ax), k in zip(segs, cnt):
        for j in range(k):
            if ax == "x":
                plan.append(_rect(x0 + j * w / k, y0, w / k, d))
            else:
                plan.append(_rect(x0, y0 + j * d / k, w, d / k))
    model = {
        "name": "Standart sxem",
        "source": {"type": "norma", "label": f"Tapşırıq norması: {floors} mərtəbə × {rooms_per_floor} otaq"},
        "assumptions": [
            f"Mərtəbə sahəsi datasetdəki ümumi sahədən hesablanıb: {gross_area:,.0f} m² / {floors} = {A:,.0f} m².".replace(",", " "),
            f"Plan forması, dəhliz ({c:.1f} m) və otaq ölçüləri şərtidir; real çertyoj yükləndikdə əvəz olunur.",
            f"Mərtəbə hündürlüyü {floor_height:.1f} m qəbul edilib.",
        ],
        "params": {"floors": floors, "rooms_per_floor": rooms_per_floor, "gross_area": gross_area,
                   "floor_height": floor_height},
        "footprint": _rect(0, 0, W, D),
        "cores": [core] if core else [],
        "floors": [],
    }
    for fi in range(floors):
        model["floors"].append({
            "index": fi + 1, "label": _floor_label(fi + 1), "elevation": round(fi * floor_height, 3),
            "height": floor_height,
            "rooms": [{"id": f"{fi + 1:02d}-{j + 1:02d}", "name": f"Otaq {fi + 1:02d}-{j + 1:02d}",
                       "poly": p, "area": round(poly_area(p), 1)} for j, p in enumerate(plan)],
        })
    return _finish(model)

_UNITS = {1: 0.0254, 2: 0.3048, 4: 0.001, 5: 0.01, 6: 1.0}
_FLOOR_RE = re.compile(r"(?:m[əe]rt[əe]b[əe]|floor|etaj|level|mrt)[\s_\-]*(\d+)", re.I)

def _dxf_polys(msp):
    out = []
    for e in msp.query("LWPOLYLINE POLYLINE"):
        try:
            closed = e.closed if e.dxftype() == "LWPOLYLINE" else e.is_closed
            pts = [(float(p[0]), float(p[1])) for p in (e.get_points("xy") if e.dxftype() == "LWPOLYLINE" else
                                                          [v.dxf.location for v in e.vertices])]
        except Exception:
            continue
        if len(pts) >= 3 and pts[0] == pts[-1]:
            pts = pts[:-1]; closed = True
        if closed and len(pts) >= 3:
            out.append((e.dxf.layer, pts))
    return out

def _dxf_texts(msp):
    out = []
    for e in msp.query("TEXT MTEXT"):
        try:
            txt = e.plain_text() if e.dxftype() == "MTEXT" else e.dxf.text
            p = e.dxf.insert
            out.append((e.dxf.layer, (float(p[0]), float(p[1])), str(txt).strip()))
        except Exception:
            continue
    return out

def model_from_dxf(data: bytes, filename: str, floors: int = DEFAULT_FLOORS,
                   floor_height: float = DEFAULT_FLOOR_HEIGHT) -> dict:
    import ezdxf
    from ezdxf import recover

    tmp = tempfile.NamedTemporaryFile(suffix=".dxf", delete=False)
    try:
        tmp.write(data)
        tmp.close()
        try:
            doc = ezdxf.readfile(tmp.name)
        except Exception:
            try:
                doc, _ = recover.readfile(tmp.name)
            except Exception as e:
                raise ValueError(f"DXF faylı oxunmadı: {e}") from e
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    msp = doc.modelspace()
    polys = _dxf_polys(msp)
    if len(polys) < 2:
        raise ValueError("Çertyojda qapalı kontur (poliliniya) tapılmadı. Otaqlar qapalı poliliniya ilə çəkilməlidir.")
    texts = _dxf_texts(msp)
    ins = int(doc.header.get("$INSUNITS", 0) or 0)
    allx = [x for _, p in polys for x, _ in p]
    ally = [y for _, p in polys for _, y in p]
    span = max(max(allx) - min(allx), max(ally) - min(ally))
    scale = _UNITS.get(ins, 0.001 if span > 1000 else 1.0)
    unit_note = {1: "düym", 2: "fut", 4: "mm", 5: "sm", 6: "m"}.get(ins, "mm (təxmin)" if span > 1000 else "m (təxmin)")
    x0, y0 = min(allx), min(ally)
    norm = lambda pts: [[round((x - x0) * scale, 3), round((y - y0) * scale, 3)] for x, y in pts]
    polys = [(layer, norm(p)) for layer, p in polys]
    texts = [(layer, ((p[0] - x0) * scale, (p[1] - y0) * scale), t) for layer, p, t in texts]

    floor_of = {}
    for layer, _ in polys:
        m = _FLOOR_RE.search(layer)
        floor_of[layer] = int(m.group(1)) if m else None
    multi = sorted({v for v in floor_of.values() if v is not None})

    def build_floor(items, txts):
        items = sorted(items, key=lambda p: -poly_area(p))
        fp = items[0]
        fp_area = poly_area(fp)
        rooms_p = [p for p in items[1:] if 1.5 <= poly_area(p) < 0.9 * fp_area]
        rooms = []
        for j, p in enumerate(rooms_p):
            name = None
            cand = [(t, poly_area(p)) for _, (tx, ty), t in txts if t and point_in_poly(tx, ty, p)]
            if cand:
                name = cand[0][0]
            rooms.append({"poly": p, "area": round(poly_area(p), 1), "name": name})
        uniq, seen = [], set()
        for r in rooms:
            key = (round(r["area"], 1), tuple(map(tuple, r["poly"]))[:2])
            if key not in seen:
                seen.add(key); uniq.append(r)
        return fp, uniq

    floors_out = []
    if multi:
        fps = []
        for k, fl in enumerate(multi):
            items = [p for layer, p in polys if floor_of[layer] == fl]
            if len(items) < 2:
                continue
            fp, rooms = build_floor(items, texts)
            fps.append(fp)
            floors_out.append((fl, rooms))
        footprint = max(fps, key=poly_area)
        source_label = f"DXF çertyoj: {filename} (layer üzrə {len(floors_out)} mərtəbə)"
    else:
        footprint, rooms = build_floor([p for _, p in polys], texts)
        floors_out = [(i + 1, rooms) for i in range(int(max(1, min(60, floors))))]
        source_label = f"DXF çertyoj: {filename} (tipik mərtəbə × {len(floors_out)})"
    if not floors_out or not floors_out[0][1]:
        raise ValueError("Bina konturunun içində otaq konturu tapılmadı.")

    model = {
        "name": Path(filename).stem,
        "source": {"type": "dxf", "label": source_label, "file": filename},
        "assumptions": [f"Ölçü vahidi: {unit_note}.",
                        "Ən böyük qapalı kontur bina konturu, içindəki qapalı konturlar otaq sayılıb.",
                        f"Mərtəbə hündürlüyü {floor_height:.1f} m qəbul edilib."],
        "params": {"floors": len(floors_out), "floor_height": floor_height},
        "footprint": footprint, "cores": [], "floors": [],
    }
    for k, (fl, rooms) in enumerate(floors_out):
        model["floors"].append({
            "index": fl, "label": _floor_label(fl), "elevation": round(k * floor_height, 3), "height": floor_height,
            "rooms": [{"id": f"{fl:02d}-{j + 1:02d}", "name": r["name"] or f"Otaq {fl:02d}-{j + 1:02d}",
                       "poly": r["poly"], "area": r["area"]} for j, r in enumerate(rooms)],
        })
    return _finish(model)

def model_from_json(data: bytes, filename: str) -> dict:
    try:
        m = json.loads(data.decode("utf-8-sig"))
    except Exception as e:
        raise ValueError(f"JSON oxunmadı: {e}") from e
    if not isinstance(m, dict) or not m.get("floors") or not m.get("footprint"):
        raise ValueError("JSON-da 'footprint' və 'floors' sahələri olmalıdır (sistemin ixrac etdiyi format).")
    for f in m["floors"]:
        for r in f.get("rooms", []):
            r.setdefault("area", round(poly_area(r["poly"]), 1))
    m.setdefault("cores", [])
    m.setdefault("assumptions", [])
    m["source"] = {"type": "json", "label": f"JSON model: {filename}", "file": filename}
    return _finish(m)

def model_from_upload(data: bytes, filename: str, floors: int, floor_height: float) -> dict:
    ext = Path(filename or "").suffix.lower()
    if ext == ".dxf":
        return model_from_dxf(data, filename, floors, floor_height)
    if ext == ".json":
        return model_from_json(data, filename)
    if ext == ".dwg":
        raise ValueError("DWG qapalı formatdır. AutoCAD-da faylı 'Save As → DXF' ilə saxlayıb yükləyin.")
    raise ValueError("Dəstəklənən formatlar: DXF (çertyoj) və JSON (bina modeli).")

def sample_dxf() -> bytes:
    import ezdxf

    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    doc.layers.add("KONTUR"); doc.layers.add("OTAQLAR"); doc.layers.add("ADLAR")
    mm = lambda pts: [(x * 1000, y * 1000) for x, y in pts]
    msp.add_lwpolyline(mm([(0, 0), (48, 0), (48, 16), (16, 16), (16, 36), (0, 36)]), close=True,
                       dxfattribs={"layer": "KONTUR"})
    rooms = []
    for i in range(8):
        rooms.append(((16 + i * 4, 0), (4, 6)))
    for i in range(6):
        rooms.append(((24 + i * 4, 10), (4, 6)))
    for i in range(4):
        rooms.append(((0, 16 + i * 5), (6, 5)))
    for i in range(4):
        rooms.append(((10, 16 + i * 5), (6, 5)))
    rooms += [((0, 0), (16, 10)), ((0, 10), (6, 6)), ((16, 10), (8, 6))]
    names = [f"{100 + i + 1}" for i in range(len(rooms) - 3)] + ["Konfrans zalı", "Nüvə", "Yığıncaq otağı"]
    for ((x, y), (w, d)), n in zip(rooms, names):
        msp.add_lwpolyline(mm([(x, y), (x + w, y), (x + w, y + d), (x, y + d)]), close=True,
                           dxfattribs={"layer": "OTAQLAR"})
        msp.add_text(n, height=300, dxfattribs={"layer": "ADLAR", "insert": ((x + w / 2) * 1000, (y + d / 2) * 1000)})
    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue().encode("utf-8")

_TCOLS = {
    "floor": ("mərtəbə", "mertebe", "floor", "etaj", "level"),
    "room": ("otaq", "room", "kabinet", "zona", "zone"),
    "date": ("tarix", "date", "gün"),
    "hour": ("saat", "hour"),
    "kwh": ("kvt", "kwh", "istehlak", "enerji"),
}

def telemetry_template() -> bytes:
    return "mərtəbə,otaq,tarix,saat,kvt_saat\n".encode("utf-8-sig")

def analyze_telemetry(data: bytes, filename: str, model: dict, workdays: dict | None = None, meter=None) -> dict:
    b = io.BytesIO(data)
    if Path(filename).suffix.lower() in (".xlsx", ".xls"):
        df = pd.read_excel(b)
    else:
        df = pd.read_csv(b, sep=None, engine="python", encoding="utf-8-sig")
    cols = {}
    for key, names in _TCOLS.items():
        for c in df.columns:
            if any(n in str(c).lower() for n in names) and key not in cols and c not in cols.values():
                cols[key] = c
    missing = [k for k in ("room", "date", "hour", "kwh") if k not in cols]
    if missing:
        raise ValueError("Sütunlar tanınmadı. Lazım olan: mərtəbə, otaq, tarix, saat, kvt_saat.")
    t = pd.DataFrame({
        "floor": pd.to_numeric(df[cols["floor"]], errors="coerce") if "floor" in cols else np.nan,
        "room": df[cols["room"]].astype(str).str.strip(),
        "date": pd.to_datetime(df[cols["date"]], errors="coerce", format="mixed", dayfirst=True).dt.normalize(),
        "hour": pd.to_numeric(df[cols["hour"]].astype(str).str.strip().str.extract(r"^(\d{1,2})(?::00(?::00)?|\.0)?$", expand=False), errors="coerce"),
        "kwh": pd.to_numeric(df[cols["kwh"]], errors="coerce"),
    })
    valid = t.date.notna() & t.hour.between(0, 23) & t.kwh.ge(0) & np.isfinite(t.kwh)
    bad = int((~valid).sum())
    t = t.loc[valid].copy()
    if t.empty:
        raise ValueError("Faylda etibarlı sətir yoxdur.")

    index = {}
    for f in model["floors"]:
        for j, r in enumerate(f["rooms"]):
            index[r["id"].lower()] = r["id"]
            index[f"{f['index']}|{r['id'].lower()}"] = r["id"]
            key = str(r["name"]).lower()
            if key != r["id"].lower():
                index[key] = r["id"] if key not in index else None
            index[f"{f['index']}|{j + 1}"] = r["id"]
            index[f"{f['index']}|{str(r['name']).lower()}"] = r["id"]

    def match(row):
        name = row.room.lower()
        if not pd.isna(row.floor):
            fl = int(row.floor)
            if f"{fl}|{name}" in index:
                return index[f"{fl}|{name}"]
            m = re.fullmatch(r"(?:otaq\s*)?(\d+)", name)
            if m and f"{fl}|{int(m.group(1))}" in index:
                return index[f"{fl}|{int(m.group(1))}"]
            return None
        return index.get(name)

    keys = t[["floor", "room"]].drop_duplicates()
    keys["rid"] = [match(r) for r in keys.itertuples()]
    t = t.merge(keys, on=["floor", "room"], how="left") if "floor" in cols else \
        t.merge(keys.drop(columns="floor"), on="room", how="left")
    unmatched = sorted(t.loc[t["rid"].isna(), "room"].unique().tolist())[:20]
    t = t.dropna(subset=["rid"])
    if t.empty:
        raise ValueError("Fayldakı otaqlar bina modelinin otaqları ilə uyğunlaşmadı. Otaq kodu '07-23' formatında olmalıdır.")
    keys = ["rid", "date", "hour"]
    if t.groupby(keys).kwh.nunique().gt(1).any():
        raise ValueError("Eyni otaq və saat üçün ziddiyyətli ölçmələr var.")
    t = t.drop_duplicates(keys)

    if workdays:
        t["work"] = t["date"].dt.strftime("%Y-%m-%d").map(workdays)
        t["work"] = t["work"].fillna(t["date"].dt.day_of_week < 5)
    else:
        t["work"] = t["date"].dt.day_of_week < 5
    t["night"] = t["hour"].isin([23, 0, 1, 2, 3, 4])
    area = {r["id"]: r["area"] for f in model["floors"] for r in f["rooms"]}
    g = t.groupby("rid")
    res = pd.DataFrame({
        "kwh": g["kwh"].sum(),
        "hours": g["kwh"].size(),
        "night_share": g.apply(lambda x: x.loc[x["night"], "kwh"].sum() / max(x["kwh"].sum(), 1e-9)),
        "nonwork_share": g.apply(lambda x: x.loc[~x["work"].astype(bool), "kwh"].sum() / max(x["kwh"].sum(), 1e-9)),
    })
    res["kwh_m2"] = res["kwh"] / res.index.map(area)
    med = res["night_share"].median()
    mad = 1.4826 * (res["night_share"] - med).abs().median() or 1e-9
    res["z_night"] = (res["night_share"] - med) / mad
    prof = t.groupby(["rid", "hour"])["kwh"].mean().unstack().reindex(columns=range(24))
    rooms = {}
    for rid, r in res.iterrows():
        rooms[rid] = {"kwh": round(float(r.kwh), 1), "hours": int(r.hours), "kwh_m2": round(float(r.kwh_m2), 2),
                      "night_share": round(float(r.night_share) * 100, 1),
                      "nonwork_share": round(float(r.nonwork_share) * 100, 1),
                      "z_night": round(float(r.z_night), 2), "flag": bool(r.z_night > 3),
                      "profile": [round(float(v), 3) if pd.notna(v) else None for v in prof.loc[rid].tolist()]}
    floor_by_room = {r["id"]: f["index"] for f in model["floors"] for r in f["rooms"]}
    floor_tot = t.assign(fl=t.rid.map(floor_by_room)).groupby("fl")["kwh"].sum()
    balance = None
    if meter is not None:
        measured = t.groupby(["date", "hour"]).kwh.sum().rename("rooms")
        paired = measured.to_frame().join(meter.set_index(["date", "hour"]).kwh, how="inner")
        if len(paired):
            balance = {"hours": len(paired), "rooms": round(paired.rooms.sum(), 2),
                       "building": round(paired.kwh.sum(), 2),
                       "difference": round((paired.kwh - paired.rooms).sum(), 2)}
    return {
        "balance": balance,
        "file": filename, "rows": int(len(t)), "bad_rows": bad, "rooms_matched": len(rooms),
        "rooms_total": sum(len(f["rooms"]) for f in model["floors"]), "unmatched": unmatched,
        "period": [f"{t['date'].min():%Y-%m-%d}", f"{t['date'].max():%Y-%m-%d}"],
        "night_median": round(float(med) * 100, 1),
        "floors": {int(k): round(float(v), 1) for k, v in floor_tot.items()},
        "rooms": rooms,
    }
