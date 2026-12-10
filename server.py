from __future__ import annotations

import io
import json
import os
import re
import secrets
from datetime import datetime, timezone
from collections import OrderedDict
from pathlib import Path
from threading import BoundedSemaphore, Lock, RLock, Thread

import numpy as np
import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import ai_explain
import building
import chat_engine
import engine
import report_export

ROOT = Path(__file__).parent
SAMPLE = ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"
SAMPLE_EQ = ROOT / "data" / "Avadanliqlar_Uzre_Illik_Istehlak_2025_v2.xlsx"
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_CACHE = max(1, int(os.getenv("GNOMON_CACHE_SIZE", "8")))
MAX_PARALLEL = max(1, int(os.getenv("GNOMON_MAX_PARALLEL", "2")))
HISTORY_LIMIT = max(1, int(os.getenv("GNOMON_HISTORY_LIMIT", "200")))
UPLOAD_DIR = Path(os.getenv("GNOMON_UPLOAD_DIR") or ROOT / "uploads")
FILE_ID = re.compile(r"^[A-Za-z0-9_-]{43}$")
DEFAULT_TARIFF = engine.DEFAULT_TARIFF
UPLOAD_PATHS = {"/api/building/telemetry", "/api/building/plan", "/api/upload", "/api/preview"}

app = FastAPI(title="Gnomon")
_uploads_lock = RLock()

@app.middleware("http")
async def _security_headers(request: Request, call_next):
    if os.getenv("ENERGY_SAMPLE_ONLY") == "1" and request.method == "POST" and request.url.path in UPLOAD_PATHS:
        return JSONResponse({"detail": "Nümunə rejimində fayl yükləmələri bağlıdır."}, status_code=403)
    resp = await call_next(request)
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "private, no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "same-origin"
    return resp

async def _read_limited(up: UploadFile) -> bytes:
    data = await up.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Fayl həcmi 25 MB limitini aşır.")
    return data

def _upload_file(file_id: str, kind: str) -> Path:
    return UPLOAD_DIR / f"{file_id}.{kind}"

def _upload_alive(file_id: str) -> bool:
    return bool(FILE_ID.match(file_id or "")) and _upload_file(file_id, "data").exists()

def _remove_upload(file_id: str) -> None:
    for kind in ("data", "name", "eq", "json", "findings"):
        _upload_file(file_id, kind).unlink(missing_ok=True)

def _prune_uploads() -> None:
    entries = []
    for path in UPLOAD_DIR.glob("*.data"):
        try:
            entries.append((path.stat().st_mtime, path.stem))
        except OSError:
            continue
    entries.sort()
    while len(entries) > HISTORY_LIMIT:
        _remove_upload(entries.pop(0)[1])

def _history_entry(file_id: str, name: str, res, equipment: bool, uploaded: str | None) -> dict:
    df = res.data
    total = float(df["kwh"].sum())
    waste = float(sum(f.excess_kwh for f in res.findings))
    meta = res.audit.get("_meta", {})
    return {
        "file_id": file_id, "name": name, "uploaded": uploaded, "sample": file_id == "sample",
        "building": str(meta.get("Obyektin adı", "")), "period": res.audit.get("dövr", ""),
        "hours": int(len(df)), "findings": len(res.findings),
        "total_kwh": round(total), "waste_kwh": round(waste),
        "waste_pct": round(waste / total * 100, 2) if total > 0 else 0.0, "equipment": equipment,
    }

def _write_history(file_id: str, entry: dict) -> None:
    tmp = _upload_file(file_id, "json.tmp")
    tmp.write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, _upload_file(file_id, "json"))

def _store_upload(name: str, data: bytes, equipment: bytes | None, findings: bytes | None = None,
                  findings_name: str = "") -> str:
    fid = secrets.token_urlsafe(32)
    with _uploads_lock:
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        _upload_file(fid, "name").write_text(name, encoding="utf-8")
        if equipment:
            _upload_file(fid, "eq").write_bytes(equipment)
        if findings:
            ext = ".csv" if findings_name.lower().endswith((".csv", ".txt")) else ".xlsx"
            _upload_file(fid, "findings").write_bytes(ext.encode() + b"\n" + findings)
        _upload_file(fid, "data").write_bytes(data)
    return fid

def _src(file_id: str):
    if file_id == "sample":
        return SAMPLE, SAMPLE.name
    if not _upload_alive(file_id):
        raise HTTPException(404, "Yüklənmiş fayl tapılmadı. Tarixçədən başqa analiz seçin və ya faylı yenidən yükləyin.")
    name = _upload_file(file_id, "name").read_text(encoding="utf-8")
    b = io.BytesIO(_upload_file(file_id, "data").read_bytes())
    b.name = name
    return b, name

def _min_kwh(value) -> float | None:
    if value is None or str(value).strip().lower() in ("", "auto", "none"):
        return None
    try:
        v = float(value)
    except ValueError:
        raise HTTPException(422, "Minimum tapıntı həcmi rəqəm və ya 'auto' olmalıdır.")
    if not (0 <= v < float("inf")):
        raise HTTPException(422, "Minimum tapıntı həcmi mənfi ola bilməz.")
    return v

def _findings_table(file_id: str):
    path = _upload_file(file_id, "findings")
    if file_id == "sample" or not FILE_ID.match(file_id or "") or not path.exists():
        return None
    ext, _, body = path.read_bytes().partition(b"\n")
    stream = io.BytesIO(body)
    stream.name = "findings" + ext.decode()
    return engine.load_findings_table(stream)

def _compute_analysis(file_id: str, sens: float, gap: int, min_days: int, min_kwh: float | None):
    src, name = _src(file_id)
    try:
        df, audit = engine.load_dataset(src)
        res = engine.analyze(df, audit, sensitivity=sens, gap_days=gap, min_days=min_days, min_kwh=min_kwh)
        table = _findings_table(file_id)
    except ValueError as e:
        raise HTTPException(422, str(e))
    if table is not None:
        res.findings = engine.table_findings(res.data, table)
        res.info["findings_table"] = True
    return res, name

class _AnalysisCache:

    def __init__(self, maxsize: int, parallel: int):
        self.maxsize = maxsize
        self._items: OrderedDict = OrderedDict()
        self._locks: dict = {}
        self._lock = Lock()
        self._slots = BoundedSemaphore(parallel)

    def get(self, key):
        with self._lock:
            if key in self._items:
                self._items.move_to_end(key)
                return self._items[key]
            key_lock = self._locks.setdefault(key, Lock())
        with key_lock:
            with self._lock:
                if key in self._items:
                    self._items.move_to_end(key)
                    return self._items[key]
            try:
                with self._slots:
                    value = _compute_analysis(*key)
            finally:
                with self._lock:
                    self._locks.pop(key, None)
            with self._lock:
                self._items[key] = value
                while len(self._items) > self.maxsize:
                    self._items.popitem(last=False)
            return value

    def cache_clear(self):
        with self._lock:
            self._items.clear()

_cache = _AnalysisCache(MAX_CACHE, MAX_PARALLEL)

def _cached_analysis(file_id: str, sens: float, gap: int, min_days: int, min_kwh: float | None):
    return _cache.get((file_id, sens, gap, min_days, min_kwh))

_cached_analysis.cache_clear = _cache.cache_clear

def _analyze(file_id, sens=2.0, gap=1, min_days=3, min_kwh=None):
    if file_id != "sample" and not _upload_alive(file_id):
        raise HTTPException(404, "Yüklənmiş fayl tapılmadı. Tarixçədən başqa analiz seçin və ya faylı yenidən yükləyin.")
    min_kwh = _min_kwh(min_kwh)
    sens = round(float(sens), 2)
    if not (0 < sens <= 20 and 0 <= gap <= 365 and 1 <= min_days <= 366):
        raise HTTPException(422, "Aşkarlama parametrləri etibarlı diapazondan kənardadır.")
    return _cached_analysis(file_id, sens, gap, min_days, min_kwh)

def _equipment(file_id: str):
    if file_id == "sample":
        return engine.load_equipment(SAMPLE_EQ) if SAMPLE_EQ.exists() else None
    path = _upload_file(file_id, "eq")
    if FILE_ID.match(file_id or "") and path.exists():
        return engine.load_equipment(io.BytesIO(path.read_bytes()))
    return None

def _r(x, n=1):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), n)

def _alerts(res, sens: float) -> list[dict]:
    df = res.data
    daily = df.groupby(["date", "part"]).agg(ex=("excess", "sum"), exp=("expected", "sum"),
                                              t=("temp", "mean")).reset_index()
    out = []
    spans = [(pd.Timestamp(f.start), pd.Timestamp(f.end), f.part, i) for i, f in enumerate(res.findings) if f.kind == "dövr"]
    for part, g in daily.groupby("part"):
        sigma = res.info["sigma_daily"].get(part, 1.0)
        center = float(g["ex"].median())
        thr = center + sens * sigma
        for _, r in g[g["ex"] > thr].iterrows():
            level = "kritik" if r["ex"] > center + 2 * sens * sigma else "xəbərdarlıq"
            fid = next((i for a, b, p, i in spans if p in (part, engine.ALL_DAY) and a <= r["date"] <= b), None)
            out.append({"date": f"{r['date']:%Y-%m-%d}", "part": part, "excess": _r(r["ex"], 0),
                        "pct": _r(r["ex"] / max(r["exp"], 1e-9) * 100, 1), "temp": _r(r["t"], 1),
                        "level": level, "finding": fid})
    out.sort(key=lambda a: (a["date"], engine.PART_ORDER.index(a["part"])))
    return out

def _finding_view(res, f, idx, eq=None, total_waste: float = 0.0):
    df = res.data
    sub = engine.proof_rows(df, f, 10)
    d = sub.groupby("date").agg(act=("kwh", "sum"), exp=("expected", "sum")).reset_index()
    notes: list[str] = []
    if "note" in df.columns:
        span = engine.proof_rows(df, f)
        notes = [n for n in span["note"].unique().tolist() if n][:5]
    view = {
        "id": idx, "start": f.start, "end": f.end, "part": f.part, "kind": f.kind,
        "headline": engine.problem_headline(f),
        "system": engine.matched_equipment(f.part, f.mean_temp, eq),
        "solutions": engine.solution_steps(f.part, f.mean_temp, f.kind),
        "verification": engine.verification_rule(f),
        "daily_excess": _r(f.excess_kwh / max(f.days, 1), 0),
        "waste_share_pct": _r(f.excess_kwh / max(total_waste, 1e-9) * 100, 1),
        "notes": notes,
        "excess": f.excess_kwh, "actual": f.actual_kwh, "expected": f.expected_kwh,
        "days": f.days, "temp": f.mean_temp, "people": f.mean_people, "cause": f.cause,
        "evidence": f.evidence, "confidence": f.confidence, "alert_date": f.alert_date,
        "preventable": f.preventable_kwh, "peak_day": f.peak_day, "twin_day": f.twin_day,
        "pct": f.extra.get("pct", _r((f.actual_kwh / max(f.expected_kwh, 1) - 1) * 100, 1)),
        "season": engine._season(f.mean_temp),
        "window": {"date": [f"{x:%Y-%m-%d}" for x in d["date"]], "act": d["act"].tolist(),
                   "exp": d["exp"].tolist()},
    }
    if f.twin_day:
        for key, day in (("peak", f.peak_day), ("twin", f.twin_day)):
            h = df[(df["date"] == pd.Timestamp(day)) & (df["part"] == f.part)]
            view[key] = {"day": day, "hour": h["hour"].tolist(), "kwh": h["kwh"].round(1).tolist(),
                         "temp": _r(h["temp"].mean(), 1), "people": _r(h["people"].mean(), 0)}
        candidates = df[df["part"] == f.part].copy()
        for other in res.findings:
            if other.part == f.part:
                candidates = candidates.loc[~candidates["date"].between(other.start, other.end)]
        peak = view["peak"]
        profiles = candidates.groupby("date").agg(t=("temp", "mean"), p=("people", "mean"), hours=("hour", "size"))
        profiles = profiles.loc[profiles.hours == len(peak["hour"])]
        if not profiles.empty:
            distance = ((profiles.t - peak["temp"]).abs() / max(profiles.t.std(ddof=0), 1) +
                        (profiles.p - peak["people"]).abs() / max(profiles.p.std(ddof=0), 1))
            nearest = distance.nsmallest(10).index
            groups = candidates[candidates.date.isin(nearest)].groupby("hour")["kwh"]
            if len(nearest) >= 3:
                view["peers"] = {"days": len(nearest), "hour": sorted(groups.groups),
                                 "lo": groups.quantile(.1).round(1).tolist(),
                                 "hi": groups.quantile(.9).round(1).tolist()}
    return view

@app.get("/api/analyze")
def analyze(file_id: str = "sample", sens: float = 2.0, gap: int = 1, min_days: int = 3, min_kwh: str = "auto"):
    res, name = _analyze(file_id, sens, gap, min_days, min_kwh)
    df = res.data
    F = res.findings
    total = float(df["kwh"].sum())
    waste = float(sum(f.excess_kwh for f in F))

    m = df.groupby("month").agg(act=("kwh", "sum"), exp=("expected", "sum"), t=("temp", "mean")).reset_index()
    part_names = engine.finding_parts(F)
    parts = {p: 0.0 for p in part_names}
    for f in F:
        parts[f.part] += f.excess_kwh

    dd = df.groupby(["date", "is_work"]).agg(t=("temp", "mean"), kwh=("kwh", "sum"), ex=("excess", "sum")).reset_index()
    dd["season"] = dd["t"].apply(engine._season)
    seasons = []
    for (s, w), g in dd.groupby(["season", "is_work"]):
        seasons.append({"season": s, "daytype": "iş günü" if w else "qeyri-iş günü", "days": len(g),
                        "temp": _r(g["t"].mean()), "kwh_day": _r(g["kwh"].mean(), 0), "excess": _r(g["ex"].sum(), 0)})

    w = df[df["is_work"] & df["hour"].between(8, 17)].copy()
    w["tb"] = (w["temp"] // 2) * 2
    curve = w.groupby("tb").agg(act=("kwh", "median"), exp=("expected", "median"), n=("kwh", "size")).reset_index()
    prof = df.groupby(["is_work", "hour"]).agg(k=("kwh", "median"), p=("people", "median")).reset_index()

    eq = _equipment(file_id)
    residuals = df.groupby(["is_work", "hour"])["excess"]
    centers = residuals.transform("median")
    spread = (df.excess - centers).abs().groupby([df.is_work, df.hour]).transform("median") * 1.4826
    score = (df.excess - centers) / spread.where(spread > 0)
    hourly = {
        "score": [float(v) if pd.notna(v) else None for v in score],
        "threshold": [float(v) if pd.notna(v) else None for v in (df.expected + centers + sens * spread.where(spread > 0))],
        "kwh": df["kwh"].round(2).tolist(), "exp": df["expected"].round(2).tolist(),
        "temp": df["temp"].round(1).tolist(), "people": df["people"].round().astype(int).tolist(),
        "part": df["part"].map({p: i for i, p in enumerate(engine.PART_ORDER)}).tolist(),
        "start": f"{df['ts'].min():%Y-%m-%dT%H:00}", "dates": sorted({f"{x:%Y-%m-%d}" for x in df["date"]}),
        "hour": df["hour"].tolist(), "day_index": pd.factorize(df["date"], sort=True)[0].tolist(),
        "work": df["is_work"].astype(int).tolist(),
    }
    facts = ai_explain.facts_payload(F, res.audit, engine.savings_table(F, DEFAULT_TARIFF))
    return {
        "file": name, "file_id": file_id, "meta": res.audit.get("_meta", {}),
        "audit": {k: v for k, v in res.audit.items() if not k.startswith("_")},
        "model": {"iterations": res.info["iterations"], "excluded": res.info["excluded_day_parts"],
                  "sigma": {k: _r(v) for k, v in res.info["sigma_daily"].items()},
                  "min_kwh": _r(res.info["min_kwh"], 1), "min_kwh_auto": _min_kwh(min_kwh) is None},
        "impact": engine.impact_factors(),
        "tariff_default": DEFAULT_TARIFF,
        "parts": part_names,
        "kpi": {"total": _r(total, 0), "waste": _r(waste, 0), "waste_pct": _r(waste / total * 100 if total > 0 else 0, 2),
                "findings": len(F), "preventable": _r(sum(f.preventable_kwh for f in F), 0),
                "work_days": res.audit["iş günü"], "nonwork_days": res.audit["qeyri-iş günü"]},
        "findings": [_finding_view(res, f, i, eq=eq, total_waste=waste) for i, f in enumerate(F)],
        "monthly": {"month": m["month"].tolist(), "act": m["act"].round(0).tolist(),
                    "exp": m["exp"].round(0).tolist(), "temp": m["t"].round(1).tolist()},
        "part_waste": [{"part": p, "kwh": _r(v, 0)} for p, v in parts.items()],
        "seasons": seasons,
        "curve": {"t": curve["tb"].tolist(), "act": curve["act"].round(1).tolist(),
                  "exp": curve["exp"].round(1).tolist(), "n": curve["n"].tolist()},
        "profile": {"work": prof[prof.is_work]["k"].round(1).tolist(), "nonwork": prof[~prof.is_work]["k"].round(1).tolist(),
                    "people_work": prof[prof.is_work]["p"].round(0).tolist()},
        "equipment": None if eq is None else eq.to_dict(orient="records"),
        "empty_monthly": res.empty_monthly.to_dict(orient="records"),
        "alerts": _alerts(res, sens),
        "hourly": hourly,
        "engineering": engine.engineering_metrics(res),
        "validation": res.info["validation"], "signals": res.info["signals"],
        "hybrid": ai_explain.hybrid_metadata(),
        "summary": ai_explain.template_summary(facts),
        "ai_available": True,
    }

@app.post("/api/preview")
async def preview(file: UploadFile = File(...)):
    if os.getenv("ENERGY_SAMPLE_ONLY") == "1":
        raise HTTPException(403, "Nümunə rejimi aktivdir.")
    stream = io.BytesIO(await _read_limited(file))
    stream.name = file.filename or "data.xlsx"
    try:
        _, audit = engine.load_dataset(stream)
    except (ValueError, OSError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return {k: v for k, v in audit.items() if not k.startswith("_")}

@app.post("/api/upload")
async def upload(file: UploadFile = File(...), equipment: UploadFile | None = File(None),
                 findings: UploadFile | None = File(None)):
    if os.getenv("ENERGY_SAMPLE_ONLY") == "1":
        raise HTTPException(403, "Bu rejimdə yalnız nümunə məlumatları göstərilir.")
    data = await _read_limited(file)
    if not data:
        raise HTTPException(422, "Fayl boşdur.")
    e = await _read_limited(equipment) if equipment is not None else None
    t = await _read_limited(findings) if findings is not None else None
    name = Path(file.filename or "data.xlsx").name[:200]
    fid = _store_upload(name, data, e or None, t or None, (findings.filename or "") if findings is not None else "")
    try:
        if e and _equipment(fid) is None:
            raise ValueError("Avadanlıq cədvəli oxunmadı.")
        res, _ = _analyze(fid)
        uploaded = datetime.now(timezone.utc).isoformat(timespec="seconds")
        entry = _history_entry(fid, name, res, bool(e), uploaded)
        _write_history(fid, entry)
        with _uploads_lock:
            _prune_uploads()
    except Exception as exc:
        _remove_upload(fid)
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(422, f"Fayl oxunmadı: {exc}" if isinstance(exc, ValueError) else
                            "Fayl oxunmadı. Formatı və sütunları yoxlayın.") from exc
    return {"file_id": fid, "name": name, "entry": entry}

@app.get("/api/history")
def history():
    items = []
    if UPLOAD_DIR.exists():
        for path in UPLOAD_DIR.glob("*.json"):
            if not _upload_alive(path.stem):
                continue
            try:
                items.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
    items.sort(key=lambda x: x.get("uploaded") or "", reverse=True)
    return {"items": [_sample_entry()] + items, "limit": HISTORY_LIMIT}

_sample_cache: dict = {}

def _sample_entry() -> dict:
    if "entry" not in _sample_cache:
        res, _ = _analyze("sample")
        _sample_cache["entry"] = _history_entry("sample", SAMPLE.name, res, SAMPLE_EQ.exists(), None)
    return _sample_cache["entry"]

def _latest_upload() -> str | None:
    best = None
    for path in UPLOAD_DIR.glob("*.json") if UPLOAD_DIR.exists() else []:
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if _upload_alive(path.stem) and (best is None or (entry.get("uploaded") or "") > (best.get("uploaded") or "")):
            best = entry
    return best["file_id"] if best else None

def _warm_up() -> None:
    try:
        latest = _latest_upload()
        if latest:
            _analyze(latest)
        _sample_entry()
    except Exception:
        pass

@app.on_event("startup")
def _start_warm_up() -> None:
    if os.getenv("GNOMON_WARMUP", "1") == "1":
        Thread(target=_warm_up, daemon=True).start()

@app.get("/api/export.xlsx")
def export(file_id: str = "sample", sens: float = 2.0, gap: int = 1, min_days: int = 3, min_kwh: str = "auto",
           tariff: float = DEFAULT_TARIFF):
    res, _ = _analyze(file_id, sens, gap, min_days, min_kwh)
    eq = _equipment(file_id)
    return Response(engine.to_excel_bytes(res, tariff, eq),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="gnomon_tapintilar.xlsx"'})

@app.get("/api/export.csv")
def export_csv(file_id: str = "sample", sens: float = 2.0, gap: int = 1, min_days: int = 3, min_kwh: str = "auto"):
    res, _ = _analyze(file_id, sens, gap, min_days, min_kwh)
    data = engine.findings_table(engine.export_findings(res.findings)).to_csv(index=False).encode("utf-8-sig")
    return Response(data, media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="gnomon_tapintilar.csv"'})

@app.get("/api/export/icmal.pdf")
def export_icmal_pdf(file_id: str = "sample", sens: float = 2.0, gap: int = 1, min_days: int = 3,
                     min_kwh: str = "auto", tariff: float = DEFAULT_TARIFF):
    if not (0 <= tariff <= 10):
        raise HTTPException(422, "Tarif 0 ilə 10 AZN arasında olmalıdır.")
    res, _ = _analyze(file_id, sens, gap, min_days, min_kwh)
    data = report_export.overview_report_pdf(res, _equipment(file_id), tariff)
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="gnomon_umumi_icmal.pdf"'})

@app.get("/api/export/icmal.xlsx")
def export_icmal_xlsx(file_id: str = "sample", sens: float = 2.0, gap: int = 1, min_days: int = 3,
                      min_kwh: str = "auto", tariff: float = DEFAULT_TARIFF):
    res, _ = _analyze(file_id, sens, gap, min_days, min_kwh)
    eq = _equipment(file_id)
    data = report_export.overview_excel_bytes(res, eq, _alerts(res, sens), tariff)
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="gnomon_umumi_icmal.xlsx"'})

class ExplainReq(BaseModel):
    file_id: str = "sample"
    sens: float = 2.0
    gap: int = 1
    min_days: int = 3
    min_kwh: float | str = "auto"
    tariff: float = DEFAULT_TARIFF

@app.post("/api/explain")
def explain(req: ExplainReq):
    res, _ = _analyze(req.file_id, req.sens, req.gap, req.min_days, req.min_kwh)
    facts = ai_explain.facts_payload(res.findings, res.audit, engine.savings_table(res.findings, req.tariff))
    try:
        text, bad = ai_explain.ai_summary(facts)
    except Exception as e:
        raise HTTPException(500, f"Hesabat şərhi yaradılmadı: {type(e).__name__}: {e}")
    evidence = []
    for idx, finding in enumerate(res.findings, 1):
        rows = engine.proof_rows(res.data, finding)
        actual = float(rows.kwh.sum())
        expected = float(rows.expected.sum())
        if res.info.get("findings_table"):
            valid = (abs(actual - finding.actual_kwh) <= 0.051 and
                     abs(finding.actual_kwh - finding.expected_kwh - finding.excess_kwh) <= 0.051)
        else:
            valid = (abs(actual - finding.actual_kwh) <= 0.051 and
                     abs(expected - finding.expected_kwh) <= 0.051 and
                     abs((actual - expected) - finding.excess_kwh) <= 0.051)
        evidence.append({"finding": idx, "hours": len(rows), "valid": valid})
    return {"text": text, "ungrounded": bad, "evidence_checks": evidence}

class ChatReq(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)
    file_id: str = "sample"
    finding_id: int | None = None
    sens: float = 2.0
    gap: int = 1
    min_days: int = 3
    min_kwh: float | str = "auto"
    tariff: float = DEFAULT_TARIFF

@app.post("/api/chat")
def chat(req: ChatReq):
    q = (req.question or "").strip()
    if not q:
        raise HTTPException(422, "Sual boş ola bilməz.")
    res, _ = _analyze(req.file_id, req.sens, req.gap, req.min_days, req.min_kwh)
    eq = _equipment(req.file_id)
    alerts = _alerts(res, req.sens)
    resp = chat_engine.answer_question(q, res, eq, alerts, req.tariff, finding_id=req.finding_id)
    if resp.get("status") == "verified" and ai_explain.remote_configured():
        facts = ai_explain.facts_payload(res.findings, res.audit, engine.savings_table(res.findings, req.tariff))
        return ai_explain.enhance_chat_response(q, resp, facts)
    return resp

@app.get("/api/verification")
def verification(file_id: str, finding_id: int, intervention: str, sens: float = 2.0,
                 gap: int = 1, min_days: int = 3, min_kwh: str = "auto"):
    res, _ = _analyze(file_id, sens, gap, min_days, min_kwh)
    if not 0 <= finding_id < len(res.findings):
        raise HTTPException(422, "Tapıntı seçilməlidir.")
    try:
        when = pd.Timestamp(intervention)
        if pd.isna(when) or when.tz is not None:
            raise ValueError
    except ValueError:
        raise HTTPException(422, "Tədbir tarixi düzgün deyil.")
    finding = res.findings[finding_id]
    before = engine.proof_rows(res.data, finding)
    before = before[before.date < when]
    after = res.data[(res.data.date > when) & (res.data.part == finding.part)]
    keys = ["hour", "temp", "people"]
    def comparable(rows):
        return rows.assign(temp=rows.temp.round(1))
    reference = comparable(before).groupby(keys).kwh.median().rename("prior")
    paired = comparable(after).join(reference, on=keys).dropna(subset=["prior"])
    return {"hours": len(paired), "available": len(after),
            "before": _r(paired.prior.sum(), 2) if len(paired) else None,
            "after": _r(paired.kwh.sum(), 2) if len(paired) else None,
            "difference": _r((paired.prior - paired.kwh).sum(), 2) if len(paired) else None}

@app.get("/api/chat/suggestions")
def chat_suggestions(file_id: str = "sample", sens: float = 2.0, gap: int = 1, min_days: int = 3, min_kwh: str = "auto"):
    res, name = _analyze(file_id, sens, gap, min_days, min_kwh)
    eq = _equipment(file_id)
    return {
        "suggestions": chat_engine.build_suggestions(res, eq),
        "scope": {
            "file": name,
            "rows": int(len(res.data)),
            "period": res.audit.get("dövr", ""),
            "work_days": int(res.audit.get("iş günü", 0)),
            "nonwork_days": int(res.audit.get("qeyri-iş günü", 0)),
            "findings": len(res.findings),
            "equipment_groups": 0 if eq is None else int(len(eq)),
            "columns": ["Tarix", "Saat", "İstehlak (kVt·saat)", "Gün tipi", "Temperatur (°C)", "İnsan sayı"],
        },
    }

def _gross_area(file_id: str) -> float:
    res, _ = _analyze(file_id)
    try:
        area = float(str(res.audit.get("_meta", {}).get("Obyektin sahəsi (m²)", "")).replace(" ", "").replace(",", "."))
    except ValueError:
        area = 0
    if not np.isfinite(area) or area <= 0:
        raise HTTPException(422, "Datasetdə bina sahəsi yoxdur. Sxem üçün ümumi sahəni daxil edin və ya plan yükləyin.")
    return area

@app.get("/api/building/default")
def building_default(file_id: str = "sample", floors: int = building.DEFAULT_FLOORS,
                     rooms: int = building.DEFAULT_ROOMS, floor_height: float = building.DEFAULT_FLOOR_HEIGHT,
                     gross_area: float | None = None):
    if gross_area is not None and (not np.isfinite(gross_area) or gross_area <= 0):
        raise HTTPException(422, "Bina sahəsi müsbət olmalıdır.")
    area = gross_area or _gross_area(file_id)
    model = building.default_model(floors, rooms, area, floor_height)
    if gross_area is not None:
        model["assumptions"] = [s.replace("datasetdəki ümumi sahədən", "daxil edilmiş sahədən") for s in model["assumptions"]]
    return model

@app.post("/api/building/plan")
async def building_plan(file: UploadFile = File(...), floors: int = Form(building.DEFAULT_FLOORS),
                        floor_height: float = Form(building.DEFAULT_FLOOR_HEIGHT)):
    data = await _read_limited(file)
    if not data:
        raise HTTPException(422, "Fayl boşdur.")
    try:
        return building.model_from_upload(data, file.filename or "plan.dxf", floors, floor_height)
    except ValueError as e:
        raise HTTPException(422, str(e))

@app.get("/api/building/sample.dxf")
def building_sample():
    return Response(building.sample_dxf(), media_type="application/dxf",
                    headers={"Content-Disposition": 'attachment; filename="numune_certyoj.dxf"'})

@app.get("/api/building/telemetry-template.csv")
def telemetry_template():
    return Response(building.telemetry_template(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="otaq_telemetriyasi_sablon.csv"'})

@app.post("/api/building/telemetry")
async def building_telemetry(file: UploadFile = File(...), model: str = Form(...), file_id: str = Form("sample")):
    import json
    data = await _read_limited(file)
    try:
        m = json.loads(model)
    except Exception:
        raise HTTPException(422, "Bina modeli oxunmadı.")
    res, _ = _analyze(file_id)
    d = res.data.groupby("date")["is_work"].first()
    workdays = {f"{k:%Y-%m-%d}": bool(v) for k, v in d.items()}
    try:
        return building.analyze_telemetry(data, file.filename or "telemetry.csv", m, workdays, res.data)
    except ValueError as e:
        raise HTTPException(422, str(e))

app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")
