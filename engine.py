from __future__ import annotations

import csv
import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.linear_model import HuberRegressor

PARTS = {
    "gecə": [23, 0, 1, 2, 3, 4],
    "səhər tezdən": [5, 6, 7],
    "iş saatları": list(range(8, 18)),
    "axşam": [18, 19, 20, 21, 22],
}
NONWORK = "qeyri-iş günü"
PART_ORDER = ["gecə", "səhər tezdən", "iş saatları", "axşam", NONWORK]
ALL_DAY = "bütün gün"
FINDING_PARTS = PART_ORDER + [ALL_DAY]
HOUR_TO_PART = {h: p for p, hs in PARTS.items() for h in hs}

DEFAULT_TARIFF = 0.125
SAVING_SHARE = 0.7
MIN_FINDING_DAY_SHARE = 0.06
FUEL_GCE_PER_KWH = 232.0
GAS_GCE_PER_M3 = 1154.0
GAS_GJ_PER_M3 = 0.03382
CO2_KG_PER_GJ_GAS = 56.1
GAS_M3_PER_KWH = FUEL_GCE_PER_KWH / GAS_GCE_PER_M3
CO2_KG_PER_KWH = GAS_M3_PER_KWH * GAS_GJ_PER_M3 * CO2_KG_PER_GJ_GAS

def energy_impact(kwh: float) -> dict:
    kwh = float(kwh)
    return {"kwh": kwh, "gas_m3": kwh * GAS_M3_PER_KWH, "co2_kg": kwh * CO2_KG_PER_KWH}

def impact_factors() -> dict:
    return {
        "gas_m3_per_kwh": GAS_M3_PER_KWH,
        "co2_kg_per_kwh": CO2_KG_PER_KWH,
        "fuel_gce_per_kwh": FUEL_GCE_PER_KWH,
        "gas_gce_per_m3": GAS_GCE_PER_M3,
        "co2_kg_per_gj": CO2_KG_PER_GJ_GAS,
        "source": ("Azərbaycan İES-lərində 1 kVt·saat üçün 232 q şərti yanacaq (Azərenerji, 2025); "
                   "1 m³ təbii qaz = 1,154 kq şərti yanacaq; təbii qaz üçün 56,1 kq CO2/GJ (IPCC 2006)."),
    }

def auto_min_kwh(df: pd.DataFrame) -> float:
    daily = df.groupby("date")["kwh"].sum()
    return float(daily.mean()) * MIN_FINDING_DAY_SHARE if len(daily) else 0.0

COLMAP = {
    "date": ["tarix", "date"],
    "hour": ["saat", "hour", "time"],
    "kwh": ["sərfiyyat", "istehlak", "kvt", "kwh", "enerji"],
    "daytype": ["iş / qeyri-iş günü", "gün"],
    "temp": ["temperatur", "temp", "°c"],
    "people": ["işçi", "istifadəçi", "insan", "people", "occup"],
}
WORK_CONTAINS = ("iş gün", "is gun", "work", "bəli", "beli", "true", "yes")
WORK_EXACT = ("iş", "is", "1", "1.0")
NONWORK_CONTAINS = ("qeyri", "istirah", "bayram", "weekend", "holiday", "non", "false", "xeyr")
NONWORK_EXACT = ("0", "0.0", "no")
CSV_ENCODINGS = ("utf-8-sig", "cp1254", "cp1251", "latin-1")

def _fold(s: str) -> str:
    return str(s).replace("İ", "i").lower().replace("\u0307", "").strip()

def _read_csv_bytes(data: bytes) -> pd.DataFrame:
    for enc in CSV_ENCODINGS:
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise ValueError("CSV faylı boşdur.")
    header = next((ln for ln in lines[:50] if any(w in _fold(ln) for w in ("tarix", "date"))), lines[0])
    delim = max((";", ",", "\t", "|"), key=header.count)
    rows = list(csv.reader(lines, delimiter=delim))
    width = max(len(r) for r in rows)
    return pd.DataFrame([r + [None] * (width - len(r)) for r in rows])

def _read_raw(src) -> pd.DataFrame:
    name = getattr(src, "name", str(src)).lower()
    if name.endswith((".csv", ".txt")):
        data = src.read() if hasattr(src, "read") else open(src, "rb").read()
        return _read_csv_bytes(data)
    return pd.read_excel(src, header=None)

def _to_number(s: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(s):
        return pd.to_numeric(s, errors="coerce")
    txt = s.astype(str).str.strip().str.replace("\u00a0", "", regex=False).str.replace(" ", "", regex=False)
    both = txt.str.contains(",", regex=False) & txt.str.contains(".", regex=False)
    txt = txt.where(~both, txt.str.replace(".", "", regex=False))
    txt = txt.str.replace(",", ".", regex=False).str.replace("−", "-", regex=False)
    return pd.to_numeric(txt, errors="coerce")

def _find_header_row(raw: pd.DataFrame) -> int:
    for i in range(min(50, len(raw))):
        vals = [_fold(v) for v in raw.iloc[i].tolist()]
        if any(v in ("tarix", "date") or v.startswith(("tarix ", "date ", "tarix(", "date(")) for v in vals):
            return i
    raise ValueError("Başlıq sətri tapılmadı: 'Tarix' sütunu yoxdur.")

def _match_columns(cols: list[str]) -> dict:
    low = [_fold(c) for c in cols]
    out = {}
    used = set()
    for key in ["date", "hour", "daytype", "temp", "people", "kwh"]:
        for i, c in enumerate(low):
            if i in used:
                continue
            if key == "daytype":
                hit = "gün" in c and "saat" not in c and "tarix" not in c
            elif key == "hour":
                hit = c.startswith("saat") or c in ("hour", "time")
            else:
                hit = any(k in c for k in COLMAP[key])
            if hit:
                out[key] = cols[i]
                used.add(i)
                break
    missing = [k for k in ["date", "kwh", "temp"] if k not in out]
    if missing:
        raise ValueError(f"Bu sütunlar tapılmadı: {missing}. Mövcud sütunlar: {cols}")
    for i, c in enumerate(low):
        if i not in used and any(k in c for k in ("qeyd", "note", "comment")):
            out["note"] = cols[i]
            break
    return out

def _parse_dates(raw_dates: pd.Series) -> pd.Series:
    if pd.api.types.is_datetime64_any_dtype(raw_dates):
        return pd.to_datetime(raw_dates, errors="coerce")
    txt = raw_dates.astype(str).str.strip()
    parsed = pd.to_datetime(txt, format="%Y-%m-%d %H:%M:%S", errors="coerce")
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M"):
        na = parsed.isna()
        if na.any():
            parsed.loc[na] = pd.to_datetime(txt[na], format=fmt, errors="coerce")
    na = parsed.isna()
    if na.any():
        parsed.loc[na] = pd.to_datetime(txt[na], dayfirst=True, format="mixed", errors="coerce")
    return parsed

def _parse_hours(raw_hours: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(raw_hours):
        return pd.to_numeric(raw_hours, errors="coerce")
    txt = raw_hours.astype(str).str.strip()
    hour = txt.str.extract(r"^(\d{1,2})(?:[:.]00(?::00)?(?:\s*[-–]\s*\d{1,2}(?:[:.]\d{2})?)?|\.0|\s*[-–]\s*\d{1,2}(?:[:.]\d{2})?)?$", expand=False)
    stamp = pd.to_datetime(txt.where(hour.isna()), errors="coerce", format="mixed")
    return pd.to_numeric(hour, errors="coerce").fillna(stamp.dt.hour)

def _classify_days(values: pd.Series) -> tuple[pd.Series, pd.Series]:
    folded = values.map(_fold)
    nonwork = folded.map(lambda v: v in NONWORK_EXACT or any(w in v for w in NONWORK_CONTAINS))
    work = ~nonwork & folded.map(lambda v: v in WORK_EXACT or any(w in v for w in WORK_CONTAINS))
    return work, nonwork

def _fill_people(out: pd.DataFrame) -> tuple[pd.Series, int]:
    people = out["people"]
    missing = people.isna()
    if not missing.any():
        return people, 0
    if missing.all():
        return pd.Series(0.0, index=out.index), int(missing.sum())
    by_slot = people.groupby([out["is_work"], out["hour"]]).transform("median")
    filled = people.fillna(by_slot).fillna(float(people.median()))
    return filled, int(missing.sum())

def load_dataset(src) -> tuple[pd.DataFrame, dict]:
    raw = _read_raw(src)
    hdr = _find_header_row(raw)
    meta = {}
    for i in range(hdr):
        cells = [c for c in raw.iloc[i].tolist() if isinstance(c, (str, int, float)) and str(c).strip() not in ("", "nan", "None")]
        for j in range(0, len(cells) - 1):
            k = str(cells[j]).strip()
            if k.endswith(":"):
                meta[k.rstrip(":").strip()] = str(cells[j + 1]).strip()
    df = raw.iloc[hdr + 1:].copy()
    df.columns = [str(c).strip() for c in raw.iloc[hdr].tolist()]
    df = df.replace({"": np.nan, "nan": np.nan, "None": np.nan}).dropna(how="all")
    cmap = _match_columns(list(df.columns))
    stamps = _parse_dates(df[cmap["date"]])
    hours = _parse_hours(df[cmap["hour"]]) if "hour" in cmap else stamps.dt.hour.astype(float)
    if "hour" in cmap and hours.notna().any() and hours.min() >= 1 and hours.max() == 24:
        hours = hours - 1
    people_raw = _to_number(df[cmap["people"]]) if "people" in cmap else pd.Series(np.nan, index=df.index)
    if "daytype" in cmap:
        daytype_raw = df[cmap["daytype"]].astype(str).str.strip()
        work, nonwork = _classify_days(daytype_raw)
    else:
        daytype_raw = pd.Series("", index=df.index)
        work = stamps.dt.day_of_week.lt(5).fillna(False)
        nonwork = ~work
    out = pd.DataFrame({
        "date": stamps.dt.normalize(),
        "hour": hours,
        "kwh": _to_number(df[cmap["kwh"]]),
        "temp": _to_number(df[cmap["temp"]]),
        "people": people_raw,
        "daytype_raw": daytype_raw,
        "note": df[cmap["note"]].fillna("").astype(str).str.strip() if "note" in cmap else "",
    })
    out["note"] = out["note"].replace({"nan": "", "None": ""})
    n_raw = len(out)
    out["is_work"] = work.to_numpy()
    bad = (out["date"].isna() | ~np.isfinite(out[["hour", "kwh", "temp"]]).all(axis=1)
           | ~out["hour"].between(0, 23) | (out["hour"] % 1 != 0)
           | (out["kwh"] < 0) | (out["people"] < 0) | ~(work | nonwork).to_numpy())
    out = out.loc[~bad].copy()
    if out.empty:
        raise ValueError("Etibarlı saatlıq ölçmə tapılmadı. Tarix, saat, gün tipi və rəqəm sütunlarını yoxlayın.")
    if out.groupby("date")["is_work"].nunique().gt(1).any():
        raise ValueError("Eyni gün üçün ziddiyyətli gün tipləri var.")
    out["hour"] = out["hour"].astype(int)
    out["people"], people_filled = _fill_people(out)
    keys = ["date", "hour"]
    dup = out.duplicated(keys)
    if dup.any() and out.groupby(keys)[["kwh", "temp", "people", "is_work"]].nunique().gt(1).any().any():
        raise ValueError("Eyni tarix və saat üçün ziddiyyətli ölçmələr var.")
    out = out.loc[~dup].copy()
    out["ts"] = out["date"] + pd.to_timedelta(out["hour"], unit="h")
    out = out.sort_values("ts").reset_index(drop=True)
    out["part"] = np.where(out["is_work"], out["hour"].map(HOUR_TO_PART), NONWORK)
    out["dow"] = out["date"].dt.day_of_week
    out["month"] = out["date"].dt.month

    expected_hours = int((out["date"].max() - out["date"].min()).days + 1) * 24
    audit = {
        "tanınan sütunlar": ", ".join(str(c) for c in cmap.values()),
        "sətir (xam)": n_raw,
        "boş/yanlış dəyərli sətir": int(bad.sum()),
        "təkrar saat": int(dup.sum()),
        "analizə daxil sətir": len(out),
        "gözlənilən saat sayı": expected_hours,
        "çatışmayan saat": expected_hours - len(out),
        "dövr": f"{out['date'].min():%Y-%m-%d} — {out['date'].max():%Y-%m-%d}",
        "iş günü": int(out.loc[out.is_work, "date"].nunique()),
        "qeyri-iş günü": int(out.loc[~out.is_work, "date"].nunique()),
        "illik cəm, kVt·saat": round(float(out["kwh"].sum()), 2),
        "temperatur aralığı, °C": f"{out['temp'].min():.1f} … {out['temp'].max():.1f}",
    }
    if "people" not in cmap or people_filled == n_raw - int(bad.sum()):
        audit["insan sayı"] = "sütun yoxdur və ya boşdur: model yalnız temperatur və saatdan istifadə edir"
    elif people_filled:
        audit["insan sayı boş olan saat (eyni saatın medianı ilə doldurulub)"] = people_filled
    if "daytype" not in cmap:
        audit["gün tipi"] = "sütun yoxdur: bazar ertəsi–cümə iş günü sayılıb"
    note_cnt = int((out["note"] != "").sum())
    if note_cnt > 0:
        audit["operator qeydi olan saat"] = note_cnt
    audit["_meta"] = meta
    return out, audit

def load_equipment(src) -> pd.DataFrame | None:
    if src is None:
        return None
    raw = pd.read_excel(src, header=None)
    rows = []
    for _, r in raw.iterrows():
        if len(r) < 2 or not isinstance(r.iloc[0], str):
            continue
        val = pd.to_numeric(r.iloc[1], errors="coerce")
        name = r.iloc[0].strip()
        if pd.isna(val) or name.upper().startswith("CƏM"):
            continue
        rows.append({"qrup": name, "kvt_saat": float(val)})
    if not rows:
        return None
    eq = pd.DataFrame(rows)
    eq["pay_%"] = (eq["kvt_saat"] / eq["kvt_saat"].sum() * 100).round(1)
    return eq

KNOTS = np.arange(0, 33, 4)
REFERENCE_HOURLY_KWH = 100.0

def _features(temp: np.ndarray, people: np.ndarray) -> np.ndarray:
    hinge = np.column_stack([np.maximum(0.0, temp - k) for k in KNOTS])
    return np.c_[temp, hinge, people / 1000.0]

def _scale(y: np.ndarray) -> float:
    s = float(np.median(np.abs(y)))
    return s / REFERENCE_HOURLY_KWH if s > 0 else 1.0

def _fit_predict(g: pd.DataFrame, train_mask: np.ndarray) -> np.ndarray:
    X = _features(g["temp"].to_numpy(float), g["people"].to_numpy(float))
    y = g["kwh"].to_numpy(float)
    if train_mask.sum() < 15:
        train_mask = np.ones(len(g), bool)
    if np.ptp(y[train_mask]) == 0:
        return np.full(len(g), y[train_mask][0])
    scale = _scale(y[train_mask])
    m = HuberRegressor(max_iter=3000, alpha=1e-3).fit(X[train_mask], y[train_mask] / scale)
    return np.maximum(0, m.predict(X) * scale)

def _robust_sigma_diff(s: pd.Series) -> float:
    d = s.diff().dropna()
    if len(d) < 5:
        return float(s.std()) if len(s) > 1 else 0.0
    return float(1.4826 * np.median(np.abs(d - d.median())) / np.sqrt(2)) or 1.0

def build_baseline(df: pd.DataFrame, k_sigma: float = 2.5, max_iter: int = 6) -> tuple[pd.DataFrame, dict]:
    df = df.copy()
    excluded: set = set()
    sig = {}
    for it in range(max_iter):
        exp = pd.Series(np.nan, index=df.index)
        for (w, h), g in df.groupby(["is_work", "hour"]):
            mask = ~pd.Series(list(zip(g["date"], g["part"])), index=g.index).isin(excluded).to_numpy()
            exp.loc[g.index] = _fit_predict(g, mask)
        df["expected"] = exp
        df["excess"] = df["kwh"] - df["expected"]
        daily = df.groupby(["date", "part"]).agg(excess=("excess", "sum")).reset_index()
        new_ex = set()
        for p, g in daily.groupby("part"):
            s = g.set_index("date")["excess"]
            sigma = _robust_sigma_diff(s)
            sig[p] = sigma
            clean = s[[(d, p) not in excluded for d in s.index]]
            center = float(clean.median()) if len(clean) else 0.0
            for d in s.index[s > center + k_sigma * sigma]:
                new_ex.add((d, p))
        if new_ex == excluded:
            break
        excluded = new_ex
    info = {"iterations": it + 1, "sigma_daily": sig, "excluded_day_parts": len(excluded)}
    return df, info

@dataclass
class Finding:
    start: str
    end: str
    part: str
    excess_kwh: float
    expected_kwh: float
    actual_kwh: float
    days: int
    mean_temp: float
    mean_people: float
    cause: str
    evidence: str
    kind: str = "dövr"
    confidence: str = "yüksək"
    alert_date: str = ""
    preventable_kwh: float = 0.0
    peak_day: str = ""
    twin_day: str = ""
    extra: dict = field(default_factory=dict)

def _season(t: float) -> str:
    if t <= 15:
        return "isitmə"
    if t >= 22:
        return "soyutma"
    return "keçid"

_HVAC = {"soyutma": "soyutma (çiller/VRF)", "isitmə": "isitmə (qazanxana nasosları, fərdi qızdırıcılar)",
         "keçid": "ventilyasiya (AHU) və isitmə-soyutma"}

_UNIT = {"soyutma": "çiller/VRF", "isitmə": "qazanxana nasosları", "keçid": "AHU ventilyasiyası"}
_OF = {"soyutma": "soyutması", "isitmə": "isitməsi", "keçid": "ventilyasiyası"}

def _cap(x: str) -> str:
    return x[:1].upper() + x[1:]

def _kw(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ")

def _cause(part: str, t: float, rows: pd.DataFrame | None = None, people_typ: float = 0.0,
           night_kw: float = 0.0) -> str:
    s = _season(t)
    hvac, unit = _HVAC[s], _UNIT[s]
    if rows is None or rows.empty or "excess" not in rows:
        return (f"{part.capitalize()} üzrə modeldən yuxarı yük: {s} mövsümündə {hvac} rejimi yoxlanmalıdır.")
    hx = rows.groupby("hour")["excess"].mean()
    pos = hx.clip(lower=0)
    kw = float(rows["excess"].mean())
    p = float(rows["people"].mean())
    occ = p / people_typ if people_typ > 0 else 1.0
    top = [int(h) for h in pos.sort_values(ascending=False).head(3).index]
    share_top = float(pos.loc[top].sum() / max(pos.sum(), 1e-9))
    flat = len(hx) >= 5 and float((hx > 0).mean()) >= 0.8 and share_top < 0.5
    c = 0.0
    if rows["people"].std() > 0 and rows["excess"].std() > 0:
        c = float(rows["excess"].corr(rows["people"]))
    tail = (f" Gecə də eyni günlərdə +{_kw(night_kw)} kVt var: yükün bir hissəsi sutka boyu söndürülməyən avadanlıqdır."
            if night_kw >= max(5.0, 0.3 * kw) else "")
    pp = f"orta {_kw(p)} nəfər, adi halda {_kw(people_typ)}"
    occ_txt = "adam sayı normaldır" if occ < 1.15 else f"adam sayı adi haldan çoxdur ({pp}), amma yük onunla artmır"

    if part == NONWORK:
        early = all(5 <= h <= 10 for h in top) and share_top >= 0.5
        day = hx[(hx.index >= 8) & (hx.index <= 17)].mean() if len(hx) else 0.0
        night = hx[(hx.index <= 5) | (hx.index >= 22)].mean() if len(hx) else 0.0
        if early:
            return (f"HVAC iş günü qrafiki ilə səhər işə düşüb: artıq yük {min(top):02d}:00–{max(top)+1:02d}:00 arasında cəmlənib, "
                    f"binada {_kw(p)} nəfər var. Bu gün BMS təqvimində qeyri-iş günü kimi qeyd olunmayıb.")
        if p >= 50 and day > 0:
            return (f"Bütün binanın {_OF[s]} və işığı açılıb: binada {_kw(p)} nəfər olsa da, gündüz yükü +{_kw(day)} kVt artıb "
                    f"və insan sayından asılı deyil. Yalnız işləyən zonalar açılmalı idi.")
        if day > max(2 * night, 3.0):
            return (f"BMS qrafiki qeyri-iş gününü iş günü kimi işlədir: bina boşdur ({_kw(p)} nəfər), amma 08:00–18:00 arası "
                    f"yük +{_kw(day)} kVt artır, gecə isə normaldır. Ventilyasiya və işıq qrafikdən çıxarılmalıdır.")
        return (f"Avadanlıq söndürülməyib: boş binada sutka boyu orta +{_kw(kw)} kVt artıq yük ({unit}, işıq və ya server otağı).")

    if part == "gecə":
        if occ >= 1.5 and p >= 8:
            return (f"Gecə işləyən heyət üçün bütöv zonalar açıq qalıb: binada {pp}. Artıq yük +{_kw(kw)} kVt, "
                    f"bu az adamın özünün yaratdığı yükdən çoxdur: işıq və ventilyasiya bütün mərtəbədə yanır.")
        if flat or kw > 0:
            return (f"Gecə rejiminə keçilməyib: boş binada bütün gecə sabit +{_kw(kw)} kVt artıq yük var. "
                    f"Ehtimal: {unit} və ya server otağının kondisioneri gündüz rejimində qalıb.")

    if part == "səhər tezdən":
        return (f"HVAC tez işə salınıb: bina hələ boşdur ({_kw(p)} nəfər), amma {min(top):02d}:00-dan artıq yük +{_kw(kw)} kVt. "
                f"{_cap(unit)} start vaxtı iş başlanğıcına yaxınlaşdırılmalıdır.")

    if part == "axşam":
        if occ >= 1.3 and c >= 0.3:
            return (f"Axşam tədbiri zamanı bütöv zonalar açılıb: binada adam çox olub ({pp}), yük onunla birlikdə artıb "
                    f"və nəfər başına normadan yüksəkdir (orta +{_kw(kw)} kVt).{tail}")
        if all(h <= 19 for h in top[:2]) and share_top >= 0.45:
            return (f"{_cap(unit)} qrafiki 18:00-dan sonra uzadılıb: bina boşalır, amma artıq yük "
                    f"{min(top):02d}:00–{max(top)+1:02d}:00 arasında cəmlənib (orta +{_kw(kw)} kVt).{tail}")
        return (f"Axşam işıq və {hvac} söndürülməyib: bütün axşam saatlarında orta +{_kw(kw)} kVt artıq yük.{tail}")

    if occ <= 0.88:
        return (f"Yük doluluğa uyğunlaşdırılmayıb: binada adam az idi ({pp}), amma işıq və {hvac} tam rejimdə qalıb "
                f"(orta +{_kw(kw)} kVt).{tail}")
    if c >= 0.5 and occ >= 1.15:
        return (f"Əlavə adamla birlikdə yük artıb ({pp}): zonalar adam başına normadan çox enerji ilə açılıb.{tail}")
    if s == "keçid":
        return (f"Keçid mövsümündə ({t:.0f}°C) isitmə və soyutma eyni vaxtda işləyir: artıq yük bütün iş saatlarına "
                f"paylanıb (orta +{_kw(kw)} kVt), {occ_txt}.{tail}")
    if s == "soyutma":
        return (f"Soyutma artıq işləyib: {t:.0f}°C-də model bu yükü gözləmir, artıq yük bütün iş saatlarında orta +{_kw(kw)} kVt, "
                f"{occ_txt}. Ehtimal: çiller/VRF setpointi çox aşağıdır və ya səmərəliliyi düşüb.{tail}")
    return (f"İsitmə artıq işləyib: {t:.0f}°C-də model bu yükü gözləmir, artıq yük bütün iş saatlarında orta +{_kw(kw)} kVt, "
            f"{occ_txt}. Ehtimal: qazanxana setpointi yüksəkdir və ya fərdi qızdırıcılar işləyir.{tail}")

def _twin_day(df: pd.DataFrame, day: pd.Timestamp, part: str, excluded_days: set) -> pd.Timestamp | None:
    sub = df[df["part"] == part]
    agg = sub.groupby("date").agg(t=("temp", "mean"), p=("people", "mean"), ex=("excess", "sum"))
    if day not in agg.index:
        return None
    t0, p0 = agg.loc[day, "t"], agg.loc[day, "p"]
    cand = agg[~agg.index.isin(excluded_days)].copy()
    cand = cand[cand.index != day]
    if cand.empty:
        return None
    psd = max(agg["p"].std(), 1.0)
    cand["dist"] = np.abs(cand["t"] - t0) / 1.0 + np.abs(cand["p"] - p0) / psd
    return cand["dist"].idxmin()

def detect_periods(df: pd.DataFrame, info: dict, k_flag: float = 2.0, min_days: int = 3,
                   gap_days: int = 1, spike_sigma: float = 5.0, bridge_sigma: float = 1.0,
                   min_kwh: float = 200.0) -> list[Finding]:
    daily = (df.groupby(["date", "part"])
               .agg(excess=("excess", "sum"), expected=("expected", "sum"), actual=("kwh", "sum"),
                    t=("temp", "mean"), p=("people", "mean"))
               .reset_index())
    findings: list[Finding] = []
    for part in PART_ORDER:
        g = daily[daily["part"] == part].sort_values("date").reset_index(drop=True)
        if g.empty:
            continue
        sigma = info["sigma_daily"].get(part, _robust_sigma_diff(g.set_index("date")["excess"]))
        center = float(g["excess"].median())
        thr = center + k_flag * sigma
        flag = (g["excess"] > thr).to_numpy()
        runs, i = [], 0
        while i < len(g):
            if not flag[i]:
                i += 1; continue
            j, last = i, i
            while j + 1 < len(g):
                nxt = j + 1
                if flag[nxt]:
                    last = nxt; j = nxt; continue
                k = nxt
                while k < len(g) and not flag[k] and (k - last) <= gap_days:
                    k += 1
                bridge_ok = all(g.loc[x, "excess"] > center + bridge_sigma * sigma for x in range(nxt, k))
                if k < len(g) and flag[k] and (k - last - 1) <= gap_days and bridge_ok:
                    j = k; last = k; continue
                break
            runs.append((i, last)); i = last + 1
        excluded_days = set(g.loc[flag, "date"])
        for a, b in runs:
            seg = g.iloc[a:b + 1]
            nflag = int(flag[a:b + 1].sum())
            ex = float(seg["excess"].sum())
            if ex <= 0:
                continue
            is_spike = nflag < min_days
            if is_spike and seg["excess"].max() < center + spike_sigma * sigma:
                continue
            if ex < 3 * sigma * math.sqrt(len(seg)) or ex < min_kwh:
                continue
            t, p = float(seg["t"].mean()), float(seg["p"].mean())
            peak = seg.loc[seg["excess"].idxmax(), "date"]
            twin = _twin_day(df, peak, part, excluded_days)
            fl_idx = [x for x in range(a, b + 1) if flag[x]]
            alert_i = fl_idx[1] if len(fl_idx) >= 2 else fl_idx[0]
            alert_date = g.loc[alert_i, "date"]
            prevent = float(g.iloc[alert_i + 1:b + 1]["excess"].clip(lower=0).sum())
            pct = ex / max(float(seg["expected"].sum()), 1e-9) * 100
            ev = (f"{len(seg)} gün ({nflag} anomal) üzrə faktiki {seg['actual'].sum():,.0f} kVt·saat, "
                  f"modelin gözlədiyi {seg['expected'].sum():,.0f} kVt·saat (+{pct:.1f}%). "
                  f"Orta temp. {t:.1f}°C, orta insan {p:,.0f}. "
                  f"Gündəlik artıq orta {ex/len(seg):,.0f} kVt·saat, səs-küy σ={sigma:,.0f}.")
            if twin is not None:
                a1 = df[(df["date"] == peak) & (df["part"] == part)]
                a2 = df[(df["date"] == twin) & (df["part"] == part)]
                ev += (f" Ən güclü gün {peak:%d.%m} ({a1['kwh'].sum():,.0f} kVt·saat, {a1['temp'].mean():.1f}°C, "
                       f"{a1['people'].mean():,.0f} nəfər) vs oxşar normal gün {twin:%d.%m} "
                       f"({a2['kwh'].sum():,.0f} kVt·saat, {a2['temp'].mean():.1f}°C, {a2['people'].mean():,.0f} nəfər).")
            conf = "yüksək" if (nflag >= min_days and pct >= 10) else ("orta" if nflag >= 2 else "aşağı")
            dates = set(seg["date"])
            rows = df[df["date"].isin(dates) & (df["part"] == part)]
            nrows = df[df["date"].isin(dates) & (df["part"] == "gecə")]
            night_kw = float(nrows["excess"].mean()) if part not in ("gecə", NONWORK) and len(nrows) else 0.0
            cause = _cause(part, t, rows, float(g["p"].median()), night_kw)
            findings.append(Finding(
                start=f"{seg['date'].min():%Y-%m-%d}", end=f"{seg['date'].max():%Y-%m-%d}", part=part,
                excess_kwh=round(ex, 1), expected_kwh=round(float(seg["expected"].sum()), 1),
                actual_kwh=round(float(seg["actual"].sum()), 1), days=len(seg), mean_temp=round(t, 1),
                mean_people=round(p, 0), cause=cause, evidence=ev, kind="dövr",
                confidence=conf, alert_date=f"{alert_date:%Y-%m-%d}", preventable_kwh=round(prevent, 1),
                peak_day=f"{peak:%Y-%m-%d}", twin_day=f"{twin:%Y-%m-%d}" if twin is not None else "",
                extra={"pct": round(pct, 1), "anomal_gün": nflag, "sigma": round(sigma, 1)}))
    return findings

def detect_empty_building(df: pd.DataFrame, min_share_positive: float = 0.7) -> tuple[list[Finding], pd.DataFrame]:
    ref = df[df["is_work"] & df["hour"].isin(PARTS["gecə"])]
    nw = df[~df["is_work"]].copy()
    if ref.empty or nw.empty:
        return [], pd.DataFrame()
    X = _features(ref["temp"].to_numpy(float), np.zeros(len(ref)))[:, :-1]
    y = ref["kwh"].to_numpy(float)
    mask = np.ones(len(ref), bool)
    if np.ptp(y) == 0 or len(ref) < 5:
        nw["empty_ref"] = float(np.median(y))
    else:
        scale = _scale(y)
        for _ in range(4):
            m = HuberRegressor(max_iter=3000, alpha=1e-3).fit(X[mask], y[mask] / scale)
            r = y - m.predict(X) * scale
            s = 1.4826 * np.median(np.abs(r[mask] - np.median(r[mask])))
            keep = np.abs(r - np.median(r[mask])) <= 3 * s
            if s == 0 or keep.sum() < 2:
                break
            mask = keep
        Xn = _features(nw["temp"].to_numpy(float), np.zeros(len(nw)))[:, :-1]
        nw["empty_ref"] = np.maximum(0, m.predict(Xn) * scale)
    df.loc[nw.index, "empty_ref"] = nw["empty_ref"]
    nw["empty_excess"] = nw["kwh"] - nw["empty_ref"]
    d = nw.groupby("date").agg(actual=("kwh", "sum"), ref=("empty_ref", "sum"),
                               excess=("empty_excess", "sum"), t=("temp", "mean"), p=("people", "mean"))
    if d.empty:
        return [], pd.DataFrame()
    share_pos = float((d["excess"] > 0).mean())
    total = float(d["excess"].sum())
    monthly = d.groupby(d.index.month).agg(gün=("excess", "size"), faktiki=("actual", "sum"),
                                           boş_bina_norması=("ref", "sum"), artıq=("excess", "sum")).round(0)
    out: list[Finding] = []
    sigma = _robust_sigma_diff(d["excess"])
    if total > 0 and share_pos >= min_share_positive and total > 3 * sigma * math.sqrt(len(d)):
        per_h = total / len(nw)
        ref_h = float(nw["empty_ref"].mean())
        relative = f" (+{per_h/ref_h*100:.1f}%)" if ref_h > 0 else ""
        ev = (f"{len(d)} qeyri-iş günündə (orta {d['p'].mean():.1f} nəfər) faktiki {d['actual'].sum():,.0f} kVt·saat; "
              f"eyni temperaturda iş günü gecəsinin boş bina yükü ilə {d['ref'].sum():,.0f} kVt·saat olmalı idi. "
              f"Orta artıq {per_h:.1f} kVt{relative}, günlərin {share_pos*100:.0f}%-də müsbət. "
              f"Bu müqayisə seçilmiş qeyri-iş günlərinin cəmlərinə aiddir. Növbətçi heyətin yükü yerində yoxlanmalıdır.")
        out.append(Finding(
            start=f"{d.index.min():%Y-%m-%d}", end=f"{d.index.max():%Y-%m-%d}", part=NONWORK,
            excess_kwh=round(total, 1), expected_kwh=round(float(d["ref"].sum()), 1),
            actual_kwh=round(float(d["actual"].sum()), 1), days=len(d), mean_temp=round(float(d["t"].mean()), 1),
            mean_people=round(float(d["p"].mean()), 1),
            cause=_empty_cause(nw, per_h),
            evidence=ev, kind="təkrarlanan", confidence="orta",
            alert_date="", preventable_kwh=0.0,
            extra={"kvt_saat_saat": round(per_h, 2), "müsbət_gün_payı": round(share_pos, 2)}))
    return out, monthly.reset_index().rename(columns={"date": "ay"})

def _empty_cause(nw: pd.DataFrame, per_h: float) -> str:
    hx = (nw["kwh"] - nw["empty_ref"]).groupby(nw["hour"]).mean()
    day = float(hx[(hx.index >= 8) & (hx.index <= 17)].mean())
    night = float(hx[(hx.index <= 5) | (hx.index >= 22)].mean())
    if day > max(2 * night, night + 3.0):
        return (f"BMS həftəsonu qrafiki: boş binada 08:00–18:00 arası yük +{_kw(day)} kVt artır, gecə isə +{_kw(night)} kVt. "
                "Ventilyasiya və işıq qeyri-iş günlərində də iş günü qrafiki ilə açılır.")
    return (f"Qeyri-iş günlərində avadanlıq söndürülmür: boş binada sutka boyu orta +{per_h:.1f} kVt əlavə yük "
            "(ventilyasiya, isitmə-soyutma və ya server otağı).")

@dataclass
class Result:
    data: pd.DataFrame
    audit: dict
    info: dict
    findings: list
    empty_monthly: pd.DataFrame

def analyze(df: pd.DataFrame, audit: dict, sensitivity: float = 2.0, gap_days: int = 1,
            min_days: int = 3, min_kwh: float | None = None) -> Result:
    if min_kwh is None:
        min_kwh = auto_min_kwh(df)
    model_df, info = build_baseline(df, k_sigma=sensitivity + 0.5)
    info["min_kwh"] = float(min_kwh)
    per = detect_periods(model_df, info, k_flag=sensitivity, min_days=min_days, gap_days=gap_days,
                         min_kwh=min_kwh)
    eligible = pd.Series(True, index=model_df.index)
    for finding in per:
        if finding.part == NONWORK:
            eligible &= ~(~model_df["is_work"] & model_df["date"].between(finding.start, finding.end))
    remaining = model_df.loc[eligible].copy()
    remaining["empty_ref"] = np.nan
    rec, monthly = detect_empty_building(remaining)
    model_df["empty_ref"] = remaining["empty_ref"]
    info["validation"] = temporal_validation(model_df)
    info["signals"] = operational_signals(model_df)
    allf = per + rec
    allf = sorted(allf, key=lambda f: (f.start, part_rank(f.part)))
    return Result(model_df, audit, info, allf, monthly)

def part_rank(part: str) -> int:
    return FINDING_PARTS.index(part) if part in FINDING_PARTS else len(FINDING_PARTS)

def finding_parts(findings: list) -> list[str]:
    return FINDING_PARTS if any(f.part == ALL_DAY for f in findings) else PART_ORDER

def finding_mask(df, finding, pad_days=0) -> pd.Series:
    pad = pd.Timedelta(days=pad_days)
    mask = df["date"].between(pd.Timestamp(finding.start) - pad, pd.Timestamp(finding.end) + pad)
    if finding.part != ALL_DAY and not finding.extra.get("all_parts"):
        mask &= df["part"] == finding.part
    return mask

def proof_rows(df, finding, pad_days=0):
    subset = df.loc[finding_mask(df, finding, pad_days)]
    if finding.kind == "təkrarlanan":
        subset = subset.dropna(subset=["empty_ref"]).assign(expected=lambda rows: rows["empty_ref"])
    return subset

def export_findings(findings):
    largest = sorted(findings, key=lambda f: -f.excess_kwh)[:25]
    return sorted(largest, key=lambda f: (f.start, part_rank(f.part)))

FINDINGS_COLUMNS = ["Başlanğıc tarixi", "Son tarix", "Günün hissəsi", "Artıq istehlak, kVt·saat",
                    "Ehtimal olunan səbəb", "Sübut (qısa)"]

def load_findings_table(src) -> pd.DataFrame:
    raw = _read_raw(src)
    header = next((i for i in range(min(len(raw), 10))
                   if {str(v).strip() for v in raw.iloc[i]} >= set(FINDINGS_COLUMNS)), None)
    if header is None:
        raise ValueError("Tapıntılar cədvəlində lazımi sütunlar yoxdur: " + ", ".join(FINDINGS_COLUMNS))
    table = raw.iloc[header + 1:].copy()
    table.columns = [str(v).strip() for v in raw.iloc[header]]
    table = table[FINDINGS_COLUMNS].dropna(subset=["Başlanğıc tarixi", "Son tarix"])
    if table.empty or len(table) > 25:
        raise ValueError("Tapıntılar cədvəlində 1–25 sətir olmalıdır.")
    bad = set(table["Günün hissəsi"].astype(str).str.strip()) - set(FINDING_PARTS)
    if bad:
        raise ValueError("Naməlum günün hissəsi: " + ", ".join(sorted(bad)))
    return table.reset_index(drop=True)

def table_findings(df: pd.DataFrame, table: pd.DataFrame) -> list[Finding]:
    out: list[Finding] = []
    for _, r in table.iterrows():
        start = pd.Timestamp(r["Başlanğıc tarixi"]); end = pd.Timestamp(r["Son tarix"])
        f = Finding(start=f"{start:%Y-%m-%d}", end=f"{end:%Y-%m-%d}", part=str(r["Günün hissəsi"]).strip(),
                    excess_kwh=round(float(r["Artıq istehlak, kVt·saat"]), 1), expected_kwh=0.0, actual_kwh=0.0,
                    days=0, mean_temp=0.0, mean_people=0.0, cause=str(r["Ehtimal olunan səbəb"]).strip(),
                    evidence=str(r["Sübut (qısa)"]).strip())
        rows = proof_rows(df, f)
        if rows.empty:
            rows = df.loc[df["date"].between(start, end)]
            f.extra["all_parts"] = True
        days = sorted(rows["date"].unique())
        f.actual_kwh = round(float(rows["kwh"].sum()), 1)
        f.expected_kwh = round(f.actual_kwh - f.excess_kwh, 1)
        f.days = len(days)
        f.mean_temp = round(float(rows["temp"].mean()), 1)
        f.mean_people = round(float(rows["people"].mean()), 0)
        f.extra["pct"] = round(f.excess_kwh / max(f.expected_kwh, 1e-9) * 100, 1)
        if len(days) >= 2:
            f.alert_date = f"{pd.Timestamp(days[1]):%Y-%m-%d}"
            f.preventable_kwh = round(f.excess_kwh * (len(days) - 2) / len(days), 1)
        if len(rows):
            f.peak_day = f"{rows.groupby('date')['excess'].sum().idxmax():%Y-%m-%d}"
        out.append(f)
    return sorted(out, key=lambda f: (f.start, part_rank(f.part)))

def temporal_validation(df):
    dates = df["date"].drop_duplicates().sort_values()
    if len(dates) < 30:
        return None
    cutoff = dates.iloc[int(len(dates) * 0.8)]
    errors, median_errors = [], []
    for _, rows in df.groupby(["is_work", "hour"]):
        train = rows["date"] < cutoff
        if train.sum() < 15 or train.all():
            continue
        prediction = _fit_predict(rows, train.to_numpy())[~train.to_numpy()]
        observed = rows.loc[~train, "kwh"].to_numpy()
        errors.extend(abs(observed - prediction))
        median_errors.extend(abs(observed - rows.loc[train, "kwh"].median()))
    if not errors:
        return None
    return {"start": cutoff.strftime("%Y-%m-%d"), "hours": len(errors),
            "mae": round(float(np.mean(errors)), 2),
            "median_mae": round(float(np.mean(median_errors)), 2)}

def operational_signals(df):
    evening = df[df.is_work & df.hour.isin(PARTS["axşam"])].copy()
    by_hour = evening.groupby("hour")["excess"]
    evening["high"] = evening.excess > by_hour.transform("quantile", q=0.9)
    evenings = []
    for date, rows in evening.groupby("date"):
        if len(rows) == len(PARTS["axşam"]):
            streak = int(rows.sort_values("hour")["high"].cumprod().sum())
            if streak >= 2:
                evenings.append({"date": date.strftime("%Y-%m-%d"), "hours": streak})
    night = df[df.hour.isin(PARTS["gecə"])].copy()
    night["night_date"] = night.date - pd.to_timedelta((night.hour != 23).astype(int), unit="D")
    nights = night.groupby("night_date").kwh.agg(["min", "count"])
    weekly = nights.loc[nights["count"] == len(PARTS["gecə"]), "min"].resample("W-SUN").agg(["median", "count"])
    weekly = weekly["median"].where(weekly["count"] == 7)
    rises = weekly.diff()
    rising = weekly[(rises > 0) & (rises.shift() > 0)]
    return {"evenings": evenings, "nights": [
        {"end": date.strftime("%Y-%m-%d"), "increase": round(float(value - weekly.shift(2).loc[date]), 2)}
        for date, value in rising.items()]}

def engineering_metrics(res: Result) -> dict:
    df = res.data
    total = float(df["kwh"].sum())
    waste = float(sum(f.excess_kwh for f in res.findings))
    load_factor = float(df["kwh"].mean()) / max(float(df["kwh"].max()), 1e-9) * 100.0

    night_w = df[df["is_work"] & df["hour"].isin(PARTS["gecə"])]["kwh"]
    day_w = df[df["is_work"] & df["hour"].isin(PARTS["iş saatları"])]["kwh"]
    night_med = float(night_w.median()) if len(night_w) else 0.0
    day_med = float(day_w.median()) if len(day_w) else 1.0
    base_to_peak = night_med / max(day_med, 1e-9) * 100.0

    norm_mask = np.ones(len(df), dtype=bool)
    for f in res.findings:
        if f.kind == "dövr":
            norm_mask &= ~finding_mask(df, f).to_numpy()

    y = df["kwh"].to_numpy(float)
    yh = df["expected"].to_numpy(float)
    yc, yhc = y[norm_mask], yh[norm_mask]
    clean_mae = float(np.mean(np.abs(yc - yhc))) if len(yc) else 0.0
    ss_tot = float(np.sum((yc - np.mean(yc)) ** 2)) if len(yc) else 1.0
    clean_r2 = 1.0 - float(np.sum((yc - yhc) ** 2)) / max(ss_tot, 1e-9)

    clean_w = df[norm_mask & df["is_work"] & df["hour"].between(8, 17)]
    cool = clean_w[clean_w["temp"] >= 22]
    heat = clean_w[clean_w["temp"] <= 15]
    cool_slope = round(float(np.polyfit(cool["temp"], cool["kwh"], 1)[0]), 2) if len(cool) >= 10 and cool["temp"].nunique() >= 2 else None
    heat_slope = round(float(-np.polyfit(heat["temp"], heat["kwh"], 1)[0]), 2) if len(heat) >= 10 and heat["temp"].nunique() >= 2 else None

    return {
        "efficiency_score": round(100.0 * (1.0 - waste / max(total, 1e-9)), 2),
        "load_factor_pct": round(load_factor, 1),
        "base_to_peak_pct": round(base_to_peak, 1),
        "cooling_slope": cool_slope,
        "heating_slope": heat_slope,
        "clean_r2": round(clean_r2, 3),
        "clean_mae": round(clean_mae, 1),
        "clean_hours": int(norm_mask.sum()),
    }

def savings_table(findings: list, tariff: float, shares=(0.5, 0.7, 0.9)) -> pd.DataFrame:
    total = sum(f.excess_kwh for f in findings)
    prev = sum(f.preventable_kwh for f in findings)
    rows = []
    for s in shares:
        imp = energy_impact(total * s)
        rows.append({"ssenari": f"{int(s*100)}% aradan qaldırılır",
                     "qənaət, kVt·saat": round(imp["kwh"], 0),
                     "erkən xəbərdarlıqla, kVt·saat": round(prev * s, 0),
                     "qənaət, AZN": round(imp["kwh"] * tariff, 0),
                     "təbii qaz, m³": round(imp["gas_m3"], 0),
                     "CO2, ton": round(imp["co2_kg"] / 1000, 2)})
    return pd.DataFrame(rows)

def findings_table(findings: list) -> pd.DataFrame:
    rows = []
    for i, f in enumerate(findings, 1):
        rows.append({
            "№": i,
            "Başlanğıc tarixi": f.start,
            "Son tarix": f.end,
            "Günün hissəsi": f.part,
            "Artıq istehlak, kVt·saat": round(f.excess_kwh),
            "Ehtimal olunan səbəb": f.cause,
            "Sübut (qısa)": f.evidence,
        })
    return pd.DataFrame(rows, columns=["№", "Başlanğıc tarixi", "Son tarix", "Günün hissəsi", "Artıq istehlak, kVt·saat", "Ehtimal olunan səbəb", "Sübut (qısa)"])

def problem_headline(f: Finding) -> str:
    if f.kind == "təkrarlanan" or f.part == NONWORK:
        return f"Qeyri-iş günlərində hesablanan əlavə yük ({f.days} gün)"
    s = _season(f.mean_temp)
    pct = f.extra.get("pct", (f.actual_kwh / max(f.expected_kwh, 1e-9) - 1) * 100)
    return f"{s.capitalize()} dövründə ({f.part}) normadan +{pct:.0f}% artıq sərfiyyat"

def matched_equipment(part: str, t: float, eq: pd.DataFrame | None = None) -> str:
    s = _season(t)
    if part == "iş saatları":
        if s == "soyutma":
            keys = ("çiller", "vrf")
        elif s == "isitmə":
            keys = ("qazanxana", "qızdırıcı")
        else:
            keys = ("ahu", "vav")
    elif part == NONWORK:
        keys = ("işıq", "ahu", "qızdırıcı")
    elif part == "gecə":
        keys = ("qazanxana", "ahu", "işıq")
    else:
        keys = ("ahu", "çiller", "qazanxana")

    if eq is None or eq.empty:
        return "Avadanlıq qrupu məlumatla təsdiqlənməyib."
    hits = []
    for _, r in eq.iterrows():
        q = str(r["qrup"])
        ql = q.replace("İ", "i").lower().replace("\u0307", "")
        if any(k in ql for k in keys):
            hits.append(f"{q} ({r['pay_%']:.1f}%)")
    return "; ".join(hits) if hits else "Avadanlıq cədvəlində uyğun qrup yoxdur."

def solution_steps(part: str, t: float, kind: str = "dövr") -> list[str]:
    return [
        f"‘{part}’ hissəsinin faktiki yükünü tapıntıda göstərilən norma və operator qeydləri ilə tutuşdurun.",
        "Eyni saatlar üçün mövcud avadanlıq jurnallarını və iş qrafikini yoxlayın. Səbəbi yalnız uyğun ölçmə ilə təsdiqləyin.",
        "Tədbir görülərsə, tarixini qeyd edin və sonrakı oxşar şəraitdə sayğac göstəricilərini müqayisə edin.",
    ]

def verification_rule(f: Finding) -> str:
    norm_daily = round(f.expected_kwh / max(f.days, 1))
    s_norm = f"{norm_daily:,}".replace(",", " ")
    return f"Tədbirdən sonra oxşar hava və doluluqda '{f.part}' hissəsinin orta sərfiyyatı gündə ~{s_norm} kVt·saat normasına enməlidir."

def action_plan_table(findings: list, tariff: float, eq: pd.DataFrame | None = None) -> pd.DataFrame:
    rows = []
    for i, f in enumerate(findings, 1):
        sav_kwh = round(f.excess_kwh * SAVING_SHARE)
        imp = energy_impact(f.excess_kwh * SAVING_SHARE)
        rows.append({
            "№": i,
            "Dövr": f"{f.start} – {f.end}",
            "Günün hissəsi": f.part,
            "Problem": problem_headline(f),
            "Əlaqəli sistem": matched_equipment(f.part, f.mean_temp, eq),
            "Data sübutu": f.evidence,
            "Təklif olunan həll": " | ".join(solution_steps(f.part, f.mean_temp, f.kind)),
            "Artıq istehlak, kVt·saat": round(f.excess_kwh),
            "Gözlənilən qənaət 70%, kVt·saat": sav_kwh,
            "Gözlənilən qənaət 70%, AZN": round(f.excess_kwh * SAVING_SHARE * tariff),
            "Təbii qaz ekvivalenti, m³": round(imp["gas_m3"]),
            "CO2 azalması, kq": round(imp["co2_kg"]),
        })
    return pd.DataFrame(rows, columns=[
        "№", "Dövr", "Günün hissəsi", "Problem", "Əlaqəli sistem", "Data sübutu",
        "Təklif olunan həll", "Artıq istehlak, kVt·saat",
        "Gözlənilən qənaət 70%, kVt·saat", "Gözlənilən qənaət 70%, AZN",
        "Təbii qaz ekvivalenti, m³", "CO2 azalması, kq",
    ])

def to_excel_bytes(res: Result, tariff: float, eq: pd.DataFrame | None = None) -> bytes:
    import report_export
    return report_export.findings_excel_bytes(res, tariff, eq)
