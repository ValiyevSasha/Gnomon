from __future__ import annotations

import math
import re
from typing import Any

import numpy as np
import pandas as pd

import engine

MONTHS_AZ = {
    1: "yanvar", 2: "fevral", 3: "mart", 4: "aprel", 5: "may", 6: "iyun",
    7: "iyul", 8: "avqust", 9: "sentyabr", 10: "oktyabr", 11: "noyabr", 12: "dekabr",
}
MONTH_ALIASES = {
    "yanvar": 1, "yan": 1,
    "fevral": 2, "fev": 2,
    "mart": 3, "mar": 3,
    "aprel": 4, "apr": 4,
    "may": 5,
    "iyun": 6, "iyn": 6,
    "iyul": 7, "iyl": 7,
    "avqust": 8, "avq": 8,
    "sentyabr": 9, "sen": 9,
    "oktyabr": 10, "okt": 10,
    "noyabr": 11, "noy": 11,
    "dekabr": 12, "dek": 12,
}
WEEKDAYS_AZ = [
    "bazar ertəsi", "çərşənbə axşamı", "çərşənbə",
    "cümə axşamı", "cümə", "şənbə", "bazar",
]
COL_ACT = "#1d4ed8"
COL_EXP = "#64748b"
COL_WASTE = "#dc2626"
COL_OK = "#047857"

def _norm(text: str) -> str:
    s = (text or "").replace("İ", "i").replace("I", "i").lower().replace("\u0307", "")
    trans = str.maketrans({
        "ə": "e", "ı": "i", "ö": "o", "ü": "u", "ğ": "g", "ş": "s", "ç": "c",
    })
    return re.sub(r"\s+", " ", s.translate(trans)).strip()

def _fmt(val: float | int | None, dec: int = 0) -> str:
    if val is None or (isinstance(val, float) and (math.isnan(val) or math.isinf(val))):
        return "-"
    num = float(val)
    if dec == 0:
        s = f"{abs(num):,.0f}".replace(",", " ")
    else:
        s = f"{abs(num):,.{dec}f}".replace(",", " ").replace(".", ",")
    return ("-" if num < 0 else "") + s

def _audit(df: pd.DataFrame, matched: int, method: str, sources: list[str]) -> dict[str, Any]:
    total = int(len(df))
    return {
        "rows_scanned": total,
        "rows_matched": int(matched),
        "coverage_pct": 100.0,
        "method": method,
        "sources": sources,
    }

def _resp(
    status: str,
    title: str,
    answer: str,
    df: pd.DataFrame,
    matched: int,
    method: str,
    sources: list[str],
    metrics: list[dict[str, Any]] | None = None,
    table: dict[str, Any] | None = None,
    chart: dict[str, Any] | None = None,
    followups: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "status": status,
        "title": title,
        "answer": answer,
        "metrics": metrics or [],
        "table": table,
        "chart": chart,
        "audit": _audit(df, matched, method, sources),
        "followups": followups or [],
    }

def _available_summary(df: pd.DataFrame, eq: pd.DataFrame | None) -> str:
    d0, d1 = df["date"].min(), df["date"].max()
    base = (
        f"Mövcud dataset ({len(df):,} saatlıq sətir, {d0:%Y-%m-%d} – {d1:%Y-%m-%d}) "
        "yalnız bu ölçüləri saxlayır: tarix, saat, ümumi elektrik sərfiyyatı (kVt·saat), "
        "iş/qeyri-iş günü statusu, xarici temperatur (°C) və binadakı insan sayı."
    ).replace(",", " ")
    if eq is not None and not eq.empty:
        base += f" Əlavə olaraq {len(eq)} avadanlıq qrupu üzrə illik yekun cədvəli mövcuddur."
    return base

_NOT_IN_DATA_RULES: list[tuple[tuple[str, ...], str]] = [
    (
        ("binanin qaz", "qaz saygaci", "qaz serfiyyati", "su serfiyyati", "su saygaci", "buxar", "mazut"),
        "Yüklənmiş dataset yalnız elektrik enerjisi sayğacını (kVt·saat) əhatə edir; binanın öz qaz, su və ya buxar sayğacı ölçmələri mövcud deyil. "
        "Elektrik qənaətinin elektrik stansiyasında təbii qaz və CO2 ekvivalentini isə hesablaya bilərəm.",
    ),
    (
        ("gunes panel", "solar", "kulek", "alternativ enerji", "batareya", "generator"),
        "Datasetdə günəş paneli, külək enerjisi və ya ehtiyat generator istehsalı barədə heç bir sütun və ya ölçmə yoxdur.",
    ),
    (
        ("azerisiq", "tarif necedir", "tarifi necedir", "dovlet tarifi", "elektrik qiymeti", "qiymeti necedir"),
        "Yüklənmiş datasetdə elektrik enerjisi tarifi (AZN/kVt·saat) yoxdur. "
        f"Hesablamalar standart olaraq {str(engine.DEFAULT_TARIFF).replace('.', ',')} AZN/kVt·saat tariflə aparılır; "
        "Qənaət bölməsində müqavilə tarifinizi yazaraq dəyişə bilərsiniz.",
    ),
    (
        ("sabah hava", "sabah nece", "sabahki", "sabah ne qeder", "gelen ay", "gelen il", "proqnoz", "gelecekde"),
        "Sistem yalnız faktiki ölçülmüş tarixi dataset daxilində analiz aparır; gələcək dövrlər üçün proqnoz və ya xarici hava proqnozu verilmir.",
    ),
    (
        ("otaq 1", "otaq 2", "otaqlar uzre saat", "mertebeler uzre saat", "mertebenin saatliq", "hansı otaqda"),
        "Əsas enerji sayğacı binanı bütöv ölçür; saatlıq datasetdə otaq və ya mərtəbə üzrə ayrıca sayğac sütunu yoxdur.",
    ),
]

_OFF_TOPIC_PATTERNS = (
    "paytaxt", "prezident", "futbol", "matc", "qol", "yemek", "resept", "bisir",
    "seir", "hekaye", "zarafat", "anekdot", "film", "kino", "musiqi", "mahni",
    "python", "javascript", "java ", "html ", "sql ", "kod yaz", "alqoritm yaz",
    "muharibe", "planet", "gunes sistemi", "riyaziyyat meselesi",
    "tercume et", "translate", "kimdir", "haradadir", "nece yasin", "salam necesen",
    "hava nece", "hava proqnozu",
)

_DOMAIN_KEYWORDS = (
    "enerji", "elektrik", "istehlak", "serfiyyat", "kvt", "kwh", "mwh",
    "israf", "artiq", "norma", "normal", "gozlenilen", "budce", "tapinti",
    "anomaliya", "xeberdarliq", "kritik", "siqnal", "avadanliq", "ciller",
    "chiller", "vrf", "ahu", "vav", "qazanxana", "nasos", "qizdirici",
    "rozetka", "isiq", "lift", "server", "isitme", "soyutma", "kecid",
    "fesil", "yay", "qis", "yaz", "payiz", "temperatur", "temp", "derece",
    "insan", "isci", "nefer", "doluluq", "is gunu", "qeyri-is", "qeyri is",
    "heftesonu", "gece", "seher", "is saat", "axsam", "bos bina",
    "qenaet", "azn", "maliyye", "tarif", "co2", "karbon", "emissiya", "qaz", "yanacaq", "ekolog", "erken", "model", "huber",
    "sigma", "korrelyasiya", "r2", "mae", "mape", "deqiqlik", "audit",
    "setir", "saat", "sutun", "bina", "sahe", "m2", "intensivlik",
    "pasport", "obyekt", "icmal", "xulas", "umumi", "pik", "maksimum",
    "minimum", "en yuksek", "en az", "en cox", "en isti", "en soyuq",
    "profil", "hefte", "bazar", "cume", "serhed", "dataset", "data",
    "tarix", "gun", "ay", "yuk emsali", "load factor", "effektivlik",
    "bazal nisbet", "meyil", "derece basina", "hessasliq",
    "hell", "tedbir", "tovsiye", "ne etmeli", "qeyd",
    "problem", "itki", "itir", "pul", "xerc", "kilovat", "meqavat", "mvtsaat", "kvtsaat",
    "orta", "ortalama", "cemi", "cem", "statistika", "netice", "izah",
    "melumat", "yoxla", "prioritet", "ilkin", "ilk", "addim", "sebeb", "subut",
    "muqayise", "ferq", "soyud", "qizdir", "istilik", "soyuq", "isti", "adam",
    "heyat", "novbetci", "siyahi", "cedvel", "qrafik", "saygac", "yuk", "rejim",
    "dovr", "anomal", "salam", "komek", "ne ede bilersen", "ne sorusa bilerem",
    "ne bas verib",
) + tuple(MONTH_ALIASES.keys())

_STRONG_DOMAIN = (
    "enerji", "elektrik", "istehlak", "serfiyyat", "kvt", "kwh", "israf", "artiq",
    "tapinti", "anomaliya", "temperatur", "qenaet", "pik yuk", "bina",
)

def _check_scope(qn: str, raw_q: str, df: pd.DataFrame, eq: pd.DataFrame | None) -> dict[str, Any] | None:
    has_date = bool(re.search(r"\b20\d{2}-\d{2}-\d{2}\b|\b\d{1,2}\.\d{1,2}\.\d{2,4}\b", raw_q))
    has_domain = has_date or any(tok in qn for tok in _DOMAIN_KEYWORDS)
    is_explicit_offtopic = any(pat in qn for pat in _OFF_TOPIC_PATTERNS) and not any(
        tok in qn for tok in _STRONG_DOMAIN
    )

    if is_explicit_offtopic:
        return _resp(
            status="out_of_scope",
            title="Sual datasetin əhatə dairəsindən kənardır",
            answer=(
                "Mən yalnız yüklənmiş enerji dataseti üzrə işləyən analitik köməkçiyəm. "
                "Bu sual binanın ölçülmüş elektrik istehlakı, temperatur, insan sayı, tapıntılar, "
                "avadanlıqlar və ya model nəticələri ilə bağlı olmadığı üçün cavab vermirəm.\n\n"
                f"{_available_summary(df, eq)}"
            ),
            df=df,
            matched=0,
            method="Ciddi domen və açar söz filtri (sıfır uydurma)",
            sources=["Sistem sərhəd qaydası"],
            followups=[
                "İllik ümumi icmal və əsas göstəricilər nədir?",
                "İyul ayında cəmi nə qədər elektrik istehlak olunub?",
                "Gecə saatlarında ən çox enerji nə vaxt israf olunub?",
            ],
        )

    max_yr = int(df["date"].dt.year.max()) if not df.empty else 2025
    yr_hits = [int(y) for y in re.findall(r"\b(20\d{2})\b", qn)]
    future_year = any(y > max_yr for y in yr_hits)
    for triggers, reason in _NOT_IN_DATA_RULES:
        if any(t in qn for t in triggers):
            return _resp(
                status="not_in_data",
                title="Bu göstərici datasetdə mövcud deyil",
                answer=f"{reason}\n\n{_available_summary(df, eq)}",
                df=df,
                matched=0,
                method="Sərhəd və sütun yoxlaması (halüsinasiya əleyhinə qoruma)",
                sources=["Dataset sxemi"],
                followups=[
                    "Datasetdə hansı sütunlar və göstəricilər var?",
                    "Ən böyük enerji israfı dövrü hansıdır?",
                    "Avadanlıqlar üzrə illik istehlak bölgüsü necədir?",
                ],
            )
    if future_year:
        return _resp(
            status="not_in_data",
            title="Bu göstərici datasetdə mövcud deyil",
            answer=(
                "Sistem yalnız faktiki ölçülmüş tarixi dataset daxilində analiz aparır; "
                f"gələcək dövrlər üçün proqnoz verilmir.\n\n{_available_summary(df, eq)}"
            ),
            df=df,
            matched=0,
            method="Sərhəd və sütun yoxlaması (halüsinasiya əleyhinə qoruma)",
            sources=["Dataset sxemi"],
            followups=[
                "Datasetdə hansı sütunlar və göstəricilər var?",
                "Ən böyük enerji israfı dövrü hansıdır?",
                "Avadanlıqlar üzrə illik istehlak bölgüsü necədir?",
            ],
        )

    if not has_domain:
        return _resp(
            status="out_of_scope",
            title="Sual datasetin əhatə dairəsindən kənardır",
            answer=(
                "Mən yalnız yüklənmiş enerji dataseti üzrə işləyən analitik köməkçiyəm. "
                "Bu sual binanın ölçülmüş elektrik istehlakı, temperatur, insan sayı, tapıntılar, "
                "avadanlıqlar və ya model nəticələri ilə bağlı olmadığı üçün cavab vermirəm.\n\n"
                f"{_available_summary(df, eq)}"
            ),
            df=df,
            matched=0,
            method="Ciddi domen və açar söz filtri (sıfır uydurma)",
            sources=["Sistem sərhəd qaydası"],
            followups=[
                "İllik ümumi icmal və əsas göstəricilər nədir?",
                "İyul ayında cəmi nə qədər elektrik istehlak olunub?",
                "Gecə saatlarında ən çox enerji nə vaxt israf olunub?",
            ],
        )
    return None

def _extract_dates(raw_q: str, qn: str) -> list[pd.Timestamp]:
    found: list[pd.Timestamp] = []
    for m in re.finditer(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", raw_q):
        try:
            found.append(pd.Timestamp(int(m.group(1)), int(m.group(2)), int(m.group(3))))
        except ValueError:
            pass
    for m in re.finditer(r"\b(\d{1,2})\.(\d{1,2})\.(20\d{2})\b", raw_q):
        try:
            found.append(pd.Timestamp(int(m.group(3)), int(m.group(2)), int(m.group(1))))
        except ValueError:
            pass
    for m in re.finditer(r"\b(\d{1,2})\s+([a-z]+)(?:\s+(20\d{2}))?\b", qn):
        day_num = int(m.group(1))
        mon_word = m.group(2)
        yr = int(m.group(3)) if m.group(3) else None
        mon = next((v for k, v in MONTH_ALIASES.items() if mon_word.startswith(k)), None)
        if mon and 1 <= day_num <= 31:
            try:
                found.append(pd.Timestamp(yr or 2025, mon, day_num))
            except ValueError:
                pass
    uniq: list[pd.Timestamp] = []
    for ts in found:
        if ts not in uniq:
            uniq.append(ts)
    return uniq

def _extract_months(qn: str) -> list[int]:
    months: list[int] = []
    tokens = re.findall(r"[a-z]+", qn)
    for tok in tokens:
        for alias, m in MONTH_ALIASES.items():
            if len(alias) >= 4 and tok.startswith(alias):
                if m not in months:
                    months.append(m)
                break
            if len(alias) == 3 and tok == alias:
                if m not in months:
                    months.append(m)
                break
    return months

def _handle_date(ts: pd.Timestamp, res: engine.Result, alerts: list[dict]) -> dict[str, Any]:
    df = res.data
    dmin, dmax = df["date"].min(), df["date"].max()
    if ts.year == 2025 and dmin.year != 2025:
        try:
            ts = ts.replace(year=int(dmin.year))
        except ValueError:
            pass
    sub = df[df["date"] == ts].sort_values("hour")
    if sub.empty:
        return _resp(
            status="not_in_data",
            title=f"{ts:%Y-%m-%d} tarixi datasetdə tapılmadı",
            answer=(
                f"Soruşulan {ts:%Y-%m-%d} tarixi yüklənmiş datasetin aralığına düşmür. "
                f"Mövcud dövr: {dmin:%Y-%m-%d} – {dmax:%Y-%m-%d}."
            ),
            df=df,
            matched=0,
            method="Tarix aralığı yoxlaması",
            sources=["Saatlıq dataset"],
            followups=["Datasetin dövrü nə qədərdir?", "Ən yüksək istehlak olan gün hansıdır?"],
        )
    act = float(sub["kwh"].sum())
    exp = float(sub["expected"].sum())
    ex = act - exp
    pct = ex / max(exp, 1e-9) * 100
    is_work = bool(sub["is_work"].iloc[0])
    dstr = f"{ts:%Y-%m-%d}"
    day_findings = [
        f"№{i+1} ({f.part}, +{ _fmt(f.excess_kwh) } kVt·saat)"
        for i, f in enumerate(res.findings)
        if f.kind == "dövr" and f.start <= dstr <= f.end
    ]
    day_alerts = [a for a in alerts if a["date"] == dstr]
    answer = (
        f"{dstr} ({'iş günü' if is_work else 'qeyri-iş günü'}, {WEEKDAYS_AZ[int(sub['dow'].iloc[0])]}) üzrə bütün {len(sub)} saatlıq ölçmə yoxlanıldı.\n"
        f"Faktiki cəmi istehlak {_fmt(act, 1)} kVt·saat, modelin gözlədiyi normal yük {_fmt(exp, 1)} kVt·saat, "
        f"fərq isə {'+' if ex >= 0 else ''}{_fmt(ex, 1)} kVt·saat ({'+' if pct >= 0 else ''}{_fmt(pct, 1)}%) təşkil edir. "
        f"Temperatur {_fmt(sub['temp'].min(), 1)}°C – {_fmt(sub['temp'].max(), 1)}°C (orta {_fmt(sub['temp'].mean(), 1)}°C), "
        f"insan sayı orta {_fmt(sub['people'].mean())} nəfər (maks. {_fmt(sub['people'].max())}) olub."
    )
    if day_findings:
        answer += f"\nBu tarix aktiv israf dövrünə düşür: {', '.join(day_findings)}."
    if day_alerts:
        answer += f"\nXəbərdarlıq jurnalında {len(day_alerts)} qeyd var ({', '.join(a['part'] + ': ' + a['level'] for a in day_alerts)})."

    rows = [
        [
            f"{int(r['hour']):02d}:00",
            str(r["part"]),
            _fmt(r["temp"], 1),
            _fmt(r["people"], 0),
            _fmt(r["kwh"], 1),
            _fmt(r["expected"], 1),
            ("+" if r["excess"] >= 0 else "") + _fmt(r["excess"], 1),
        ]
        for _, r in sub.iterrows()
    ]
    return _resp(
        status="verified",
        title=f"Günlük analiz: {dstr}",
        answer=answer,
        df=df,
        matched=len(sub),
        method=f"date == '{dstr}' üzrə bütün saatlıq sətirlərin cəmlənməsi",
        sources=["Saatlıq dataset", "Normal yük modeli", "Tapıntılar və xəbərdarlıqlar"],
        metrics=[
            {"label": "Faktiki cəm", "value": _fmt(act, 0), "unit": "kVt·saat", "tone": "act"},
            {"label": "Normal yük", "value": _fmt(exp, 0), "unit": "kVt·saat", "tone": "default"},
            {"label": "Fərq", "value": ("+" if ex >= 0 else "") + _fmt(ex, 0), "unit": "kVt·saat", "tone": "waste" if ex > 0 else "ok"},
            {"label": "Orta temperatur", "value": _fmt(sub["temp"].mean(), 1), "unit": "°C", "tone": "default"},
        ],
        table={"columns": ["Saat", "Hissə", "Temp °C", "İnsan", "Faktiki", "Normal", "Fərq"], "rows": rows},
        chart={
            "type": "line",
            "title": f"{dstr} — saatlıq faktiki və normal yük",
            "x": [f"{int(h):02d}:00" for h in sub["hour"]],
            "series": [
                {"name": "Faktiki (kVt·saat)", "y": [round(float(v), 1) for v in sub["kwh"]], "color": COL_ACT},
                {"name": "Normal yük (model)", "y": [round(float(v), 1) for v in sub["expected"]], "color": COL_EXP, "dash": "dot"},
            ],
            "y_label": "kVt·saat",
        },
        followups=[
            f"{MONTHS_AZ[ts.month].capitalize()} ayının ümumi nəticəsi necədir?",
            "Ən yüksək istehlak olan pik saat hansıdır?",
        ],
    )

def _handle_months(months: list[int], res: engine.Result) -> dict[str, Any]:
    df = res.data
    if len(months) >= 2:
        m1, m2 = months[0], months[1]
        sub = df[df["month"].isin([m1, m2])]
        rows = []
        stats = {}
        for m in (m1, m2):
            g = df[df["month"] == m]
            act = float(g["kwh"].sum())
            exp = float(g["expected"].sum())
            ex = act - exp
            days = int(g["date"].nunique())
            stats[m] = (act, exp, ex, days, float(g["temp"].mean()), float(g["people"].mean()))
            rows.append([
                MONTHS_AZ[m].capitalize(), str(days), _fmt(act, 0), _fmt(exp, 0),
                ("+" if ex >= 0 else "") + _fmt(ex, 0), _fmt(act / max(days, 1), 0), _fmt(g["temp"].mean(), 1),
            ])
        a1, e1, x1, d1, t1, _ = stats[m1]
        a2, e2, x2, d2, t2, _ = stats[m2]
        diff = a2 - a1
        pct = (a2 / max(a1, 1e-9) - 1) * 100
        answer = (
            f"{MONTHS_AZ[m1].capitalize()} və {MONTHS_AZ[m2].capitalize()} ayları bütün saatlıq sətirlər üzrə müqayisə edildi:\n"
            f"- {MONTHS_AZ[m1].capitalize()}: {_fmt(a1, 0)} kVt·saat faktiki, {_fmt(e1, 0)} kVt·saat normal, "
            f"fərq {'+' if x1 >= 0 else ''}{_fmt(x1, 0)} kVt·saat, orta temp {_fmt(t1, 1)}°C.\n"
            f"- {MONTHS_AZ[m2].capitalize()}: {_fmt(a2, 0)} kVt·saat faktiki, {_fmt(e2, 0)} kVt·saat normal, "
            f"fərq {'+' if x2 >= 0 else ''}{_fmt(x2, 0)} kVt·saat, orta temp {_fmt(t2, 1)}°C.\n"
            f"İki ay arasındakı faktiki istehlak fərqi {'+' if diff >= 0 else ''}{_fmt(diff, 0)} kVt·saat "
            f"({'+' if pct >= 0 else ''}{_fmt(pct, 1)}%)."
        )
        return _resp(
            status="verified",
            title=f"{MONTHS_AZ[m1].capitalize()} və {MONTHS_AZ[m2].capitalize()} müqayisəsi",
            answer=answer,
            df=df,
            matched=len(sub),
            method="month IN (m1, m2) üzrə tam aqreqasiya",
            sources=["Saatlıq dataset", "Normal yük modeli"],
            metrics=[
                {"label": MONTHS_AZ[m1].capitalize(), "value": _fmt(a1 / 1000, 1), "unit": "MWh", "tone": "act"},
                {"label": MONTHS_AZ[m2].capitalize(), "value": _fmt(a2 / 1000, 1), "unit": "MWh", "tone": "act"},
                {"label": "Fərq", "value": ("+" if diff >= 0 else "") + _fmt(diff, 0), "unit": "kVt·saat", "tone": "default"},
                {"label": "Nisbi fərq", "value": ("+" if pct >= 0 else "") + _fmt(pct, 1), "unit": "%", "tone": "default"},
            ],
            table={"columns": ["Ay", "Gün", "Faktiki", "Normal", "Fərq", "Günlük orta", "Orta °C"], "rows": rows},
            chart={
                "type": "bar",
                "title": f"{MONTHS_AZ[m1].capitalize()} vs {MONTHS_AZ[m2].capitalize()} (kVt·saat)",
                "x": [MONTHS_AZ[m1].capitalize(), MONTHS_AZ[m2].capitalize()],
                "series": [
                    {"name": "Faktiki", "y": [round(a1, 0), round(a2, 0)], "color": COL_ACT},
                    {"name": "Normal yük", "y": [round(e1, 0), round(e2, 0)], "color": COL_EXP},
                ],
                "y_label": "kVt·saat",
            },
            followups=["Aylar üzrə tam istehlak cədvəlini göstər", "Ən böyük tapıntı hansı dövrə aiddir?"],
        )

    m = months[0]
    g = df[df["month"] == m]
    if g.empty:
        return _resp(
            status="not_in_data",
            title=f"{MONTHS_AZ[m].capitalize()} ayı üzrə data yoxdur",
            answer=f"Yüklənmiş datasetdə {MONTHS_AZ[m]} ayına aid sətir tapılmadı.",
            df=df, matched=0, method="month filtri", sources=["Saatlıq dataset"],
        )
    act = float(g["kwh"].sum())
    exp = float(g["expected"].sum())
    ex = act - exp
    daily = g.groupby("date").agg(kwh=("kwh", "sum"), exp=("expected", "sum"), ex=("excess", "sum"), t=("temp", "mean")).reset_index()
    pk = daily.loc[daily["kwh"].idxmax()]
    ov = [
        f"№{i+1} ({f.start}–{f.end}, {f.part}, +{_fmt(f.excess_kwh)} kVt·saat)"
        for i, f in enumerate(res.findings)
        if f.kind == "dövr" and f.start <= f"{g['date'].max():%Y-%m-%d}" and f.end >= f"{g['date'].min():%Y-%m-%d}"
    ]
    answer = (
        f"{MONTHS_AZ[m].capitalize()} ayı ({int(g['date'].nunique())} gün, {len(g)} saatlıq ölçmə) üzrə tam göstəricilər:\n"
        f"- Faktiki istehlak: {_fmt(act, 0)} kVt·saat ({_fmt(act/1000, 2)} MWh), günlük orta {_fmt(daily['kwh'].mean(), 0)} kVt·saat\n"
        f"- Modelin gözlədiyi normal yük: {_fmt(exp, 0)} kVt·saat; fərq: {'+' if ex >= 0 else ''}{_fmt(ex, 0)} kVt·saat ({'+' if ex >= 0 else ''}{_fmt(ex/max(exp,1e-9)*100, 1)}%)\n"
        f"- Orta temperatur: {_fmt(g['temp'].mean(), 1)}°C (min {_fmt(g['temp'].min(), 1)}°C, maks {_fmt(g['temp'].max(), 1)}°C)\n"
        f"- Ən yüksək günlük istehlak: {pk['date']:%Y-%m-%d} ({_fmt(pk['kwh'], 0)} kVt·saat, orta {_fmt(pk['t'], 1)}°C)"
    )
    if ov:
        answer += f"\nBu aya düşən dövr tapıntıları: {'; '.join(ov)}."

    return _resp(
        status="verified",
        title=f"{MONTHS_AZ[m].capitalize()} ayı üzrə tam analiz",
        answer=answer,
        df=df,
        matched=len(g),
        method=f"month == {m} üzrə bütün {len(g)} saatın cəmi",
        sources=["Saatlıq dataset", "Normal yük modeli", "Tapıntılar"],
        metrics=[
            {"label": "Faktiki", "value": _fmt(act / 1000, 2), "unit": "MWh", "tone": "act"},
            {"label": "Normal yük", "value": _fmt(exp / 1000, 2), "unit": "MWh", "tone": "default"},
            {"label": "Fərq", "value": ("+" if ex >= 0 else "") + _fmt(ex, 0), "unit": "kVt·saat", "tone": "waste" if ex > 0 else "ok"},
            {"label": "Orta temp", "value": _fmt(g["temp"].mean(), 1), "unit": "°C", "tone": "default"},
        ],
        table={
            "columns": ["Tarix", "Faktiki kVt·saat", "Normal kVt·saat", "Fərq", "Temp °C"],
            "rows": [
                [f"{r['date']:%Y-%m-%d}", _fmt(r["kwh"], 0), _fmt(r["exp"], 0), ("+" if r["ex"] >= 0 else "") + _fmt(r["ex"], 0), _fmt(r["t"], 1)]
                for _, r in daily.sort_values("ex", ascending=False).head(8).iterrows()
            ],
        },
        chart={
            "type": "line",
            "title": f"{MONTHS_AZ[m].capitalize()} — günlük faktiki və normal yük",
            "x": [f"{d:%d.%m}" for d in daily["date"]],
            "series": [
                {"name": "Faktiki", "y": [round(float(v), 0) for v in daily["kwh"]], "color": COL_ACT},
                {"name": "Normal yük", "y": [round(float(v), 0) for v in daily["exp"]], "color": COL_EXP, "dash": "dot"},
            ],
            "y_label": "kVt·saat/gün",
        },
        followups=["Yanvar və iyul aylarını müqayisə et", "Hansı tapıntılar yay fəslinə düşür?"],
    )

def _handle_threshold(qn: str, res: engine.Result) -> dict[str, Any] | None:
    df = res.data
    m_hr = re.search(r"\bsaat\s*(\d{1,2})\b|\b(\d{1,2}):00\b", qn)
    has_cmp = any(w in qn for w in (">", "<", "yuxari", "asagi", "cox", "boyuk", "az", "kicik", "altinda", "ustunde", "arasi", "aralig", "isti", "soyuq", "derece", "°c"))
    if m_hr and not has_cmp:
        hr = int(m_hr.group(1) or m_hr.group(2))
        if 0 <= hr <= 23:
            sub = df[df["hour"] == hr]
            w = sub[sub["is_work"]]
            nw = sub[~sub["is_work"]]
            answer = (
                f"Saat {hr:02d}:00 üzrə ilin bütün {len(sub)} günü analiz edildi:\n"
                f"- İş günləri ({len(w)} gün): orta {_fmt(w['kwh'].mean(), 1)} kVt·saat (median {_fmt(w['kwh'].median(), 1)}), "
                f"orta insan {_fmt(w['people'].mean())} nəfər\n"
                f"- Qeyri-iş günləri ({len(nw)} gün): orta {_fmt(nw['kwh'].mean(), 1)} kVt·saat (median {_fmt(nw['kwh'].median(), 1)}), "
                f"orta insan {_fmt(nw['people'].mean())} nəfər\n"
                f"- Bu saatda cəmi illik istehlak: {_fmt(sub['kwh'].sum(), 0)} kVt·saat, normadan artıq cəm: "
                f"{'+' if sub['excess'].sum() >= 0 else ''}{_fmt(sub['excess'].sum(), 0)} kVt·saat."
            )
            return _resp(
                status="verified",
                title=f"Saat {hr:02d}:00 üzrə illik statistika",
                answer=answer,
                df=df,
                matched=len(sub),
                method=f"hour == {hr} üzrə bütün günlərin müqayisəsi",
                sources=["Saatlıq dataset", "Normal yük modeli"],
                metrics=[
                    {"label": "İş günü orta", "value": _fmt(w["kwh"].mean(), 1), "unit": "kVt·saat", "tone": "act"},
                    {"label": "Qeyri-iş orta", "value": _fmt(nw["kwh"].mean(), 1), "unit": "kVt·saat", "tone": "default"},
                    {"label": "İllik cəm", "value": _fmt(sub["kwh"].sum(), 0), "unit": "kVt·saat", "tone": "default"},
                    {"label": "Maksimum", "value": _fmt(sub["kwh"].max(), 1), "unit": "kVt·saat", "tone": "waste"},
                ],
                table={
                    "columns": ["Tarix", "Gün tipi", "Temp °C", "İnsan", "Faktiki", "Normal", "Fərq"],
                    "rows": [
                        [
                            f"{r['date']:%Y-%m-%d}", "iş" if r["is_work"] else "qeyri-iş",
                            _fmt(r["temp"], 1), _fmt(r["people"], 0), _fmt(r["kwh"], 1), _fmt(r["expected"], 1),
                            ("+" if r["excess"] >= 0 else "") + _fmt(r["excess"], 1),
                        ]
                        for _, r in sub.sort_values("excess", ascending=False).head(8).iterrows()
                    ],
                },
                followups=["24 saatlıq günlük profili göstər", "Gecə saatlarında baza yükü nə qədərdir?"],
            )

    col_spec = None
    if any(w in qn for w in ("temperatur", "temp", "derece", "°c")):
        col_spec = ("temp", "Temperatur", "°C")
    elif any(w in qn for w in ("insan", "nefer", "isci", "doluluq")):
        col_spec = ("people", "İnsan sayı", "nəfər")
    elif any(w in qn for w in ("artiq", "israf", "ferq")):
        col_spec = ("excess", "Artıq istehlak", "kVt·saat")
    elif any(w in qn for w in ("istehlak", "serfiyyat", "kvt", "kwh", "yuk")):
        col_spec = ("kwh", "Saatlıq istehlak", "kVt·saat")

    if not col_spec:
        return None

    nums = [float(x.replace(",", ".")) for x in re.findall(r"-?\d+(?:[.,]\d+)?", qn)]
    if not nums:
        return None

    col, label, unit = col_spec
    is_between = len(nums) >= 2 and any(w in qn for w in ("arasi", "aralig", "ile", "ve"))
    is_gt = any(w in qn for w in (">", "yuxari", "cox", "boyuk", "artiq", "yuksek", "ustunde", "isti"))
    is_lt = any(w in qn for w in ("<", "asagi", "az", "kicik", "altinda", "soyuq"))

    if is_between:
        lo, hi = min(nums[0], nums[1]), max(nums[0], nums[1])
        mask = df[col].between(lo, hi)
        cond_txt = f"{_fmt(lo, 1)} – {_fmt(hi, 1)} {unit} aralığında"
    elif is_gt and not is_lt:
        thr = nums[0]
        mask = df[col] > thr
        cond_txt = f"{_fmt(thr, 1)} {unit}-dan yuxarı"
    elif is_lt and not is_gt:
        thr = nums[0]
        mask = df[col] < thr
        cond_txt = f"{_fmt(thr, 1)} {unit}-dan aşağı"
    else:
        return None

    months = _extract_months(qn)
    if months:
        mask &= df["month"].isin(months)
        cond_txt += " · " + ", ".join(MONTHS_AZ[m].capitalize() for m in months)
    for tok, part_name in (
        ("is saat", "iş saatları"),
        ("qeyri-is", engine.NONWORK),
        ("qeyri is", engine.NONWORK),
        ("gece", "gecə"),
        ("seher", "səhər tezdən"),
        ("axsam", "axşam"),
    ):
        if tok in qn:
            mask &= df["part"] == part_name
            cond_txt += f" · {part_name}"
            break
    sub = df[mask]
    share_pct = len(sub) / len(df) * 100
    if sub.empty:
        return _resp(
            status="verified",
            title=f"Filtr: {label} {cond_txt}",
            answer=f"Bütün {len(df)} saatlıq ölçmə yoxlanıldı, lakin {label.lower()} {cond_txt} olan heç bir saat tapılmadı (datasetdə {label.lower()} aralığı: {_fmt(df[col].min(), 1)} – {_fmt(df[col].max(), 1)} {unit}).",
            df=df, matched=0, method=f"Bütün sətirlər üzrə {col} filtri", sources=["Saatlıq dataset"],
        )

    act = float(sub["kwh"].sum())
    ex = float(sub["excess"].sum())
    answer = (
        f"{label} {cond_txt} olan saatlar üzrə bütün {len(df)} sətir yoxlanıldı: "
        f"{_fmt(len(sub))} saat ({_fmt(share_pct, 1)}%) bu şərtə uyğundur.\n"
        f"- Bu saatlarda cəmi istehlak: {_fmt(act, 0)} kVt·saat (orta {_fmt(sub['kwh'].mean(), 1)} kVt·saat/saat)\n"
        f"- Normal modeldən fərq cəmi: {'+' if ex >= 0 else ''}{_fmt(ex, 0)} kVt·saat\n"
        f"- Orta temperatur {_fmt(sub['temp'].mean(), 1)}°C, orta insan sayı {_fmt(sub['people'].mean())} nəfər."
    )
    top = sub.sort_values("kwh", ascending=False).head(10)
    return _resp(
        status="verified",
        title=f"Şərt filtri: {label} {cond_txt}",
        answer=answer,
        df=df,
        matched=len(sub),
        method=f"Tam dataset üzrə şərt filtri ({cond_txt})",
        sources=["Saatlıq dataset", "Normal yük modeli"],
        metrics=[
            {"label": "Uyğun saat", "value": _fmt(len(sub)), "unit": f"/ {_fmt(len(df))}", "tone": "act"},
            {"label": "İlin payı", "value": _fmt(share_pct, 1), "unit": "%", "tone": "default"},
            {"label": "Cəmi istehlak", "value": _fmt(act, 0), "unit": "kVt·saat", "tone": "default"},
            {"label": "Orta saatlıq", "value": _fmt(sub["kwh"].mean(), 1), "unit": "kVt·saat", "tone": "default"},
        ],
        table={
            "columns": ["Tarix", "Saat", "Hissə", "Temp °C", "İnsan", "Faktiki", "Fərq"],
            "rows": [
                [
                    f"{r['date']:%Y-%m-%d}", f"{int(r['hour']):02d}:00", str(r["part"]),
                    _fmt(r["temp"], 1), _fmt(r["people"], 0), _fmt(r["kwh"], 1),
                    ("+" if r["excess"] >= 0 else "") + _fmt(r["excess"], 1),
                ]
                for _, r in top.iterrows()
            ],
        },
        followups=["Temperatur və istehlak arasında korrelyasiya necədir?", "Ən isti və ən soyuq saatlar hansılardır?"],
    )

def _handle_findings(
    qn: str,
    res: engine.Result,
    eq: pd.DataFrame | None = None,
    tariff: float = engine.DEFAULT_TARIFF,
    force_idx: int | None = None,
) -> dict[str, Any]:
    df = res.data
    F = res.findings
    if not F:
        return _resp(
            status="verified",
            title="Tapıntı aşkarlanmayıb",
            answer="Cari həssaslıq parametrləri ilə heç bir statistik əhəmiyyətli artıq istehlak tapıntısı aşkarlanmayıb.",
            df=df, matched=len(df), method="Tapıntılar siyahısı", sources=["Analiz mühərriki"],
        )

    m_idx = _FINDING_REF.search(qn)
    idx = None
    if force_idx is not None and 0 <= force_idx < len(F):
        idx = force_idx
    elif m_idx:
        num = int(m_idx.group(1) or m_idx.group(2))
        if 1 <= num <= len(F):
            idx = num - 1
    elif any(w in qn for w in ("en boyuk", "en cox", "esas tapinti", "birinci", "hell", "tedbir", "ne etmeli")):
        idx = max(range(len(F)), key=lambda i: F[i].excess_kwh)

    if idx is not None and (force_idx is not None or ("butun tapinti" not in qn and "tapintilar" not in qn and "siyahi" not in qn)):
        f = F[idx]
        pct = f.extra.get("pct", (f.actual_kwh / max(f.expected_kwh, 1e-9) - 1) * 100)
        sub = engine.proof_rows(df, f)
        daily = sub.groupby("date").agg(act=("kwh", "sum"), exp=("expected", "sum")).reset_index()
        sols = engine.solution_steps(f.part, f.mean_temp, f.kind)
        sys_name = engine.matched_equipment(f.part, f.mean_temp, eq)
        sav70_kwh = round(f.excess_kwh * engine.SAVING_SHARE)
        sav70_azn = round(f.excess_kwh * engine.SAVING_SHARE * tariff)
        imp70 = engine.energy_impact(f.excess_kwh * engine.SAVING_SHARE)
        answer = (
            f"**Problem (Tapıntı №{idx+1}, {f.start} – {f.end}, {f.part}):** {engine.problem_headline(f)}. "
            f"Əlaqəli sistem: {sys_name}. Ehtimal səbəb: {f.cause}.\n\n"
            f"**Data sübutu:** {f.evidence}\n\n"
            f"**Təklif olunan həll addımları:**\n"
            + "\n".join(f"- {s}" for s in sols)
            + f"\n\n**Doğrulama və qənaət:** {engine.verification_rule(f)} "
            f"70% aradan qaldırılma ilə qənaət: {_fmt(sav70_kwh, 0)} kVt·saat ({_fmt(sav70_azn, 0)} AZN, {_fmt(tariff, 3)} AZN tariflə); "
            f"bu, elektrik stansiyasında {_fmt(imp70['gas_m3'], 0)} m³ təbii qaz və {_fmt(imp70['co2_kg'], 0)} kq CO2 deməkdir."
        )
        if f.kind == "dövr" and f.alert_date:
            answer += f" Erkən xəbərdarlıq (PoC): {f.alert_date} tarixində siqnal verilərdi ({_fmt(f.preventable_kwh, 0)} kVt·saat önlənə bilərdi)."
        return _resp(
            status="verified",
            title=f"Tapıntı №{idx+1}: {f.start} – {f.end}",
            answer=answer,
            df=df,
            matched=len(sub),
            method=f"Tapıntı №{idx+1} üzrə Problem → Sübut → Həll → Qənaət analizi",
            sources=["Tapıntılar jurnalı", "Saatlıq dataset", "Avadanlıq qaydaları"],
            metrics=[
                {"label": "Artıq istehlak", "value": _fmt(f.excess_kwh, 0), "unit": "kVt·saat", "tone": "waste"},
                {"label": "Normadan artım", "value": f"+{_fmt(pct, 1)}", "unit": "%", "tone": "waste"},
                {"label": "Qənaət (70%)", "value": _fmt(sav70_kwh, 0), "unit": "kVt·saat", "tone": "ok"},
                {"label": "Maliyyə (70%)", "value": _fmt(sav70_azn, 0), "unit": "AZN", "tone": "ok"},
            ],
            chart={
                "type": "bar",
                "title": f"Tapıntı №{idx+1} — dövr ərzində günlük faktiki vs normal",
                "x": [f"{d:%d.%m}" for d in daily["date"]],
                "series": [
                    {"name": "Faktiki", "y": [round(float(v), 0) for v in daily["act"]], "color": COL_WASTE},
                    {"name": "Normal yük", "y": [round(float(v), 0) for v in daily["exp"]], "color": COL_EXP},
                ],
                "y_label": "kVt·saat",
            } if len(daily) <= 45 else None,
            followups=[
                "Bütün tapıntıların ümumi siyahısını göstər",
                "Bu tapıntı aradan qaldırılsa nə qədər qənaət olar?",
            ],
        )

    tot = sum(f.excess_kwh for f in F)
    prev = sum(f.preventable_kwh for f in F)
    sorted_f = sorted(enumerate(F, 1), key=lambda x: -x[1].excess_kwh)
    top1 = sorted_f[0]
    answer = (
        f"Bütün {len(df)} saatlıq ölçmə üzərində {len(F)} tapıntı aşkarlanıb; cəmi artıq istehlak {_fmt(tot, 0)} kVt·saatdır "
        f"(dövr üzrə istehlakın {_fmt(tot / float(df['kwh'].sum()) * 100, 2)}%-i). "
        f"Erkən xəbərdarlıqla bunun {_fmt(prev, 0)} kVt·saatının qarşısı alına bilərdi.\n"
        f"Ən böyük tapıntı №{top1[0]}: {top1[1].start} – {top1[1].end} ({top1[1].part}), {_fmt(top1[1].excess_kwh, 0)} kVt·saat artıq."
    )
    rows = [
        [
            str(n), f"{f.start} – {f.end}", f.part, f.kind,
            _fmt(f.excess_kwh, 0), f"+{_fmt(f.extra.get('pct', 0), 1)}%", f.confidence,
        ]
        for n, f in sorted_f[:15]
    ]
    return _resp(
        status="verified",
        title=f"Aşkarlanmış tapıntılar ({len(F)} ədəd)",
        answer=answer,
        df=df,
        matched=len(df),
        method="Tam dataset üzrə iterativ Huber reqressiyası və dövr aşkarlama",
        sources=["Tapıntılar siyahısı", "Normal yük modeli"],
        metrics=[
            {"label": "Tapıntı sayı", "value": str(len(F)), "unit": "ədəd", "tone": "act"},
            {"label": "Cəmi artıq", "value": _fmt(tot, 0), "unit": "kVt·saat", "tone": "waste"},
            {"label": "Önlənə bilən", "value": _fmt(prev, 0), "unit": "kVt·saat", "tone": "ok"},
            {"label": "Ən böyük", "value": _fmt(top1[1].excess_kwh, 0), "unit": "kVt·saat", "tone": "waste"},
        ],
        table={"columns": ["№", "Dövr", "Hissə", "Növ", "Artıq kVt·saat", "Artım", "Etibarlılıq"], "rows": rows},
        followups=[
            f"Tapıntı №{top1[0]} haqqında ətraflı sübutu göstər",
            "Boş bina (qeyri-iş günü) israfı nə qədərdir?",
        ],
    )

def _handle_empty_building(res: engine.Result) -> dict[str, Any]:
    df = res.data
    rec = [f for f in res.findings if f.kind == "təkrarlanan"]
    em = res.empty_monthly
    nw = df[df["empty_ref"].notna()]
    if not rec or em.empty:
        return _resp(
            status="verified",
            title="Boş bina qaydası üzrə təkrarlanan israf tapılmadı",
            answer=f"Qeyri-iş günləri ({nw['date'].nunique()} gün) iş günü gecəsi norması ilə müqayisə edildi, lakin davamlı sabit artıqlıq şərti ödənilmədi.",
            df=df, matched=len(nw), method="Boş bina (qeyri-iş vs iş gecəsi) müqayisəsi", sources=["Saatlıq dataset"],
        )
    f = rec[0]
    per_h = f.extra.get("kvt_saat_saat", f.excess_kwh / max(len(nw), 1))
    pos_share = f.extra.get("müsbət_gün_payı", 0) * 100
    answer = (
        f"Boş bina qaydasına görə {f.days} qeyri-iş günündə ({len(nw)} saat) faktiki istehlak {_fmt(f.actual_kwh, 0)} kVt·saat olub; "
        f"eyni temperaturda iş günü gecəsinin boş bina yükü ilə {_fmt(f.expected_kwh, 0)} kVt·saat olmalı idi.\n"
        f"Nəticə: cəmi {_fmt(f.excess_kwh, 0)} kVt·saat təkrarlanan artıq istehlak "
        f"(saatda orta {_fmt(per_h, 1)} kVt·saat, qeyri-iş günlərinin {_fmt(pos_share, 0)}%-də müsbət).\n"
        f"Ehtimal səbəb: {f.cause}."
    )
    return _resp(
        status="verified",
        title="Boş bina israfı (qeyri-iş günləri)",
        answer=answer,
        df=df,
        matched=len(nw),
        method="Qeyri-iş günü vs iş günü gecəsi (23:00–04:59) temperatur spline müqayisəsi",
        sources=["Saatlıq dataset", "Boş bina modeli"],
        metrics=[
            {"label": "Artıq istehlak", "value": _fmt(f.excess_kwh, 0), "unit": "kVt·saat", "tone": "waste"},
            {"label": "Saatlıq artıq", "value": _fmt(per_h, 1), "unit": "kVt", "tone": "waste"},
            {"label": "Qeyri-iş günü", "value": str(f.days), "unit": "gün", "tone": "default"},
            {"label": "Müsbət gün payı", "value": _fmt(pos_share, 0), "unit": "%", "tone": "default"},
        ],
        table={
            "columns": ["Ay", "Gün", "Faktiki", "Boş bina norması", "Artıq kVt·saat"],
            "rows": [
                [MONTHS_AZ[int(r["ay"])].capitalize(), _fmt(r["gün"]), _fmt(r["faktiki"]), _fmt(r["boş_bina_norması"]), _fmt(r["artıq"])]
                for _, r in em.iterrows()
            ],
        },
        chart={
            "type": "bar",
            "title": "Aylar üzrə qeyri-iş günü faktiki və boş bina norması",
            "x": [MONTHS_AZ[int(r["ay"])].capitalize() for _, r in em.iterrows()],
            "series": [
                {"name": "Faktiki", "y": [round(float(v), 0) for v in em["faktiki"]], "color": COL_WASTE},
                {"name": "Boş bina norması", "y": [round(float(v), 0) for v in em["boş_bina_norması"]], "color": COL_EXP},
            ],
            "y_label": "kVt·saat",
        },
        followups=["İş günü ilə qeyri-iş günü profilini müqayisə et", "İllik qənaət potensialı nə qədərdir?"],
    )

def _handle_equipment(qn: str, res: engine.Result, eq: pd.DataFrame | None) -> dict[str, Any]:
    df = res.data
    if eq is None or eq.empty:
        return _resp(
            status="not_in_data",
            title="Avadanlıq üzrə alt-sayğac faylı yüklənməyib",
            answer="Hazırda analizə avadanlıq faylı əlavə edilməyib. Saatlıq əsas sayğac binanı bütöv ölçdüyü üçün avadanlıq payları verilə bilmir.",
            df=df, matched=0, method="Avadanlıq cədvəli yoxlaması", sources=["Avadanlıq faylı (yoxdur)"],
        )
    matched_row = None
    for _, r in eq.iterrows():
        rn = _norm(r["qrup"])
        if any(tok in qn and len(tok) >= 3 for tok in re.findall(r"[a-z]+", rn)):
            matched_row = r
            break
    tot_eq = float(eq["kvt_saat"].sum())
    if matched_row is not None and "butun" not in qn and "qrup" not in qn and "avadanliqlar" not in qn:
        answer = (
            f"Avadanlıq qrupu: {matched_row['qrup']}.\n"
            f"- Dövr üzrə istehlak: {_fmt(matched_row['kvt_saat'], 2)} kVt·saat ({_fmt(matched_row['kvt_saat']/1000, 1)} MWh)\n"
            f"- Binanın ümumi dövr üzrə istehlakındakı payı: {_fmt(matched_row['pay_%'], 1)}%.\n"
            f"Qeyd: Avadanlıq faylı yalnız illik yekunları saxlayır, saatlıq bölgü bu faylda yoxdur."
        )
    else:
        top = eq.sort_values("kvt_saat", ascending=False).iloc[0]
        answer = (
            f"Avadanlıq üzrə illik faylda {len(eq)} qrup mövcuddur (cəmi {_fmt(tot_eq, 0)} kVt·saat). "
            f"Ən böyük pay '{top['qrup']}' qrupuna aiddir: {_fmt(top['kvt_saat'], 0)} kVt·saat ({_fmt(top['pay_%'], 1)}%).\n"
            "Qeyd: Bu fayl yalnız illik yekunları saxlayır; saatlıq anomaliyalar fəsil və günün hissəsi qaydaları ilə avadanlıqlara bağlanır."
        )
    eq_s = eq.sort_values("kvt_saat", ascending=False)
    return _resp(
        status="verified",
        title="Avadanlıq qrupları üzrə illik istehlak",
        answer=answer,
        df=df,
        matched=len(df),
        method="Avadanlıq alt-sayğac cədvəlinin tam oxunuşu",
        sources=["Avadanlıq faylı"],
        metrics=[
            {"label": "Qrup sayı", "value": str(len(eq)), "unit": "qrup", "tone": "act"},
            {"label": "İllik cəm", "value": _fmt(tot_eq / 1000, 1), "unit": "MWh", "tone": "default"},
            {"label": "Ən böyük pay", "value": _fmt(eq_s.iloc[0]["pay_%"], 1), "unit": "%", "tone": "default"},
        ],
        table={
            "columns": ["Avadanlıq qrupu", "İllik kVt·saat", "MWh", "Pay %"],
            "rows": [
                [r["qrup"], _fmt(r["kvt_saat"], 2), _fmt(r["kvt_saat"] / 1000, 1), f"{_fmt(r['pay_%'], 1)}%"]
                for _, r in eq_s.iterrows()
            ],
        },
        chart={
            "type": "bar",
            "title": "Avadanlıq qrupları üzrə illik istehlak (MWh)",
            "x": [r["qrup"].split(":")[0][:26] for _, r in eq_s.iterrows()],
            "series": [{"name": "İllik (MWh)", "y": [round(float(r["kvt_saat"] / 1000), 1) for _, r in eq_s.iterrows()], "color": COL_ACT}],
            "y_label": "MWh/il",
        },
        followups=["Soyutma fəslində nə qədər artıq istehlak var?", "Boş bina israfı hansı avadanlıqlara işarə edir?"],
    )

def _handle_extremes(qn: str, res: engine.Result) -> dict[str, Any]:
    df = res.data
    if any(w in qn for w in ("isti", "soyuq")):
        hot = df.loc[df["temp"].idxmax()]
        cold = df.loc[df["temp"].idxmin()]
        answer = (
            f"Bütün {len(df)} saatlıq ölçmə üzrə xarici temperatur aralığı {_fmt(df['temp'].min(), 1)}°C – {_fmt(df['temp'].max(), 1)}°C (orta {_fmt(df['temp'].mean(), 1)}°C):\n"
            f"- Ən isti saat: {hot['date']:%Y-%m-%d} {int(hot['hour']):02d}:00 ({_fmt(hot['temp'], 1)}°C, istehlak {_fmt(hot['kwh'], 1)} kVt·saat)\n"
            f"- Ən soyuq saat: {cold['date']:%Y-%m-%d} {int(cold['hour']):02d}:00 ({_fmt(cold['temp'], 1)}°C, istehlak {_fmt(cold['kwh'], 1)} kVt·saat)"
        )
        return _resp(
            status="verified",
            title="Temperatur ekstremumları",
            answer=answer,
            df=df, matched=len(df), method="Bütün 8 760 saat üzrə min/max(temp)", sources=["Saatlıq dataset"],
            metrics=[
                {"label": "Maks. temp", "value": _fmt(hot["temp"], 1), "unit": "°C", "tone": "waste"},
                {"label": "Min. temp", "value": _fmt(cold["temp"], 1), "unit": "°C", "tone": "act"},
                {"label": "Orta temp", "value": _fmt(df["temp"].mean(), 1), "unit": "°C", "tone": "default"},
            ],
        )

    is_min = any(w in qn for w in ("en az", "minimum", "en asagi"))
    is_month = "ay" in qn
    is_day = ("gun" in qn or "tarix" in qn) and "saat" not in qn
    is_waste = any(w in qn for w in ("israf", "artiq", "itki", "itir", "pul"))

    if is_month:
        m = df.groupby("month").agg(kwh=("kwh", "sum"), exp=("expected", "sum"), ex=("excess", "sum"), t=("temp", "mean")).reset_index()
        col = "ex" if is_waste else "kwh"
        best = m.loc[m[col].idxmin() if is_min else m[col].idxmax()]
        answer = (
            f"Aylar üzrə tam müqayisədə {'ən az' if is_min else 'ən çox'} {'artıq istehlak' if is_waste else 'ümumi istehlak'} "
            f"{MONTHS_AZ[int(best['month'])].capitalize()} ayındadır: faktiki {_fmt(best['kwh'], 0)} kVt·saat, "
            f"normal {_fmt(best['exp'], 0)} kVt·saat, fərq {'+' if best['ex'] >= 0 else ''}{_fmt(best['ex'], 0)} kVt·saat (orta {_fmt(best['t'], 1)}°C)."
        )
        return _resp(
            status="verified",
            title="Aylar üzrə ekstremum",
            answer=answer,
            df=df, matched=len(df), method="12 ayın tam cəmlənməsi", sources=["Saatlıq dataset"],
            table={
                "columns": ["Ay", "Faktiki kVt·saat", "Normal", "Fərq", "Orta °C"],
                "rows": [
                    [MONTHS_AZ[int(r["month"])].capitalize(), _fmt(r["kwh"], 0), _fmt(r["exp"], 0), ("+" if r["ex"] >= 0 else "") + _fmt(r["ex"], 0), _fmt(r["t"], 1)]
                    for _, r in m.sort_values(col, ascending=is_min).iterrows()
                ],
            },
        )

    if is_day:
        d = df.groupby("date").agg(kwh=("kwh", "sum"), exp=("expected", "sum"), ex=("excess", "sum"), t=("temp", "mean"), w=("is_work", "first")).reset_index()
        col = "ex" if is_waste else "kwh"
        top5 = d.sort_values(col, ascending=is_min).head(5)
        r0 = top5.iloc[0]
        answer = (
            f"Bütün {len(d)} gün arasında {'ən az' if is_min else 'ən yüksək'} {'artıq istehlaklı' if is_waste else 'istehlaklı'} gün "
            f"{r0['date']:%Y-%m-%d} ({'iş günü' if r0['w'] else 'qeyri-iş günü'}) olub: "
            f"faktiki {_fmt(r0['kwh'], 0)} kVt·saat, normal {_fmt(r0['exp'], 0)} kVt·saat, "
            f"fərq {'+' if r0['ex'] >= 0 else ''}{_fmt(r0['ex'], 0)} kVt·saat, orta temp {_fmt(r0['t'], 1)}°C."
        )
        return _resp(
            status="verified",
            title=f"Günlər üzrə {'minimum' if is_min else 'maksimum'}",
            answer=answer,
            df=df, matched=len(df), method=f"{len(d)} günün tam sıralanması", sources=["Saatlıq dataset"],
            table={
                "columns": ["Tarix", "Gün tipi", "Faktiki", "Normal", "Fərq", "Temp °C"],
                "rows": [
                    [f"{r['date']:%Y-%m-%d}", "iş" if r["w"] else "qeyri-iş", _fmt(r["kwh"], 0), _fmt(r["exp"], 0), ("+" if r["ex"] >= 0 else "") + _fmt(r["ex"], 0), _fmt(r["t"], 1)]
                    for _, r in top5.iterrows()
                ],
            },
        )

    col = "excess" if is_waste else "kwh"
    top5 = df.sort_values(col, ascending=is_min).head(5)
    r0 = top5.iloc[0]
    answer = (
        f"Bütün {len(df)} saatlıq ölçmə üzrə {'ən az' if is_min else 'pik (ən yüksək)'} {'artıq istehlak' if is_waste else 'istehlak'} "
        f"{r0['date']:%Y-%m-%d} saat {int(r0['hour']):02d}:00-da qeydə alınıb: "
        f"faktiki {_fmt(r0['kwh'], 1)} kVt·saat, normal {_fmt(r0['expected'], 1)} kVt·saat, "
        f"fərq {'+' if r0['excess'] >= 0 else ''}{_fmt(r0['excess'], 1)} kVt·saat "
        f"(temp {_fmt(r0['temp'], 1)}°C, {_fmt(r0['people'], 0)} nəfər, {r0['part']})."
    )
    return _resp(
        status="verified",
        title=f"Saatlıq {'minimum' if is_min else 'pik'} göstərici",
        answer=answer,
        df=df, matched=len(df), method=f"Bütün {len(df)} sətir üzrə {'argmin' if is_min else 'argmax'}({col})", sources=["Saatlıq dataset"],
        metrics=[
            {"label": "Saatlıq faktiki", "value": _fmt(r0["kwh"], 1), "unit": "kVt·saat", "tone": "waste" if not is_min else "ok"},
            {"label": "Normal yük", "value": _fmt(r0["expected"], 1), "unit": "kVt·saat", "tone": "default"},
            {"label": "Temp / İnsan", "value": f"{_fmt(r0['temp'], 1)}°C", "unit": f"/ {_fmt(r0['people'])} nəfər", "tone": "default"},
        ],
        table={
            "columns": ["Tarix", "Saat", "Hissə", "Temp °C", "İnsan", "Faktiki", "Fərq"],
            "rows": [
                [f"{r['date']:%Y-%m-%d}", f"{int(r['hour']):02d}:00", str(r["part"]), _fmt(r["temp"], 1), _fmt(r["people"], 0), _fmt(r["kwh"], 1), ("+" if r["excess"] >= 0 else "") + _fmt(r["excess"], 1)]
                for _, r in top5.iterrows()
            ],
        },
        followups=[f"{r0['date']:%Y-%m-%d} tarixini tam analiz et", "Ən böyük israf ayı hansıdır?"],
    )

def _handle_dayparts(qn: str, res: engine.Result) -> dict[str, Any]:
    df = res.data
    part_map = {
        "gece": "gecə",
        "seher": "səhər tezdən",
        "is saat": "iş saatları",
        "axsam": "axşam",
        "qeyri-is": "qeyri-iş günü",
        "qeyri is": "qeyri-iş günü",
    }
    asked = [v for k, v in part_map.items() if k in qn]
    rows = []
    chart_parts = engine.finding_parts(res.findings)
    part_waste = {p: 0.0 for p in engine.FINDING_PARTS}
    part_cnt = {p: 0 for p in engine.FINDING_PARTS}
    for f in res.findings:
        part_waste[f.part] += f.excess_kwh
        part_cnt[f.part] += 1

    for p in engine.PART_ORDER:
        g = df[df["part"] == p]
        rows.append([
            p, str(len(g)), _fmt(g["kwh"].sum(), 0), _fmt(g["kwh"].mean(), 1),
            _fmt(g["kwh"].median(), 1), str(part_cnt[p]), _fmt(part_waste[p], 0),
        ])

    if len(asked) == 1:
        p = asked[0]
        g = df[df["part"] == p]
        answer = (
            f"'{p}' hissəsi ({len(g)} saat) üzrə tam göstəricilər:\n"
            f"- Cəmi istehlak: {_fmt(g['kwh'].sum(), 0)} kVt·saat (saatlıq orta {_fmt(g['kwh'].mean(), 1)}, median {_fmt(g['kwh'].median(), 1)} kVt·saat)\n"
            f"- Tapıntı sayı: {part_cnt[p]}, aşkarlanmış artıq istehlak: {_fmt(part_waste[p], 0)} kVt·saat."
        )
        matched = len(g)
    else:
        top_p = max(chart_parts, key=lambda p: part_waste[p])
        answer = (
            f"Günün 5 hissəsi üzrə bütün {len(df)} saatlıq ölçmə cəmləndi. "
            f"Tapıntılar üzrə ən çox artıq istehlak '{top_p}' hissəsindədir: {_fmt(part_waste[top_p], 0)} kVt·saat ({part_cnt[top_p]} tapıntı)."
        )
        matched = len(df)

    return _resp(
        status="verified",
        title="Günün hissələri üzrə istehlak və artıqlıq",
        answer=answer,
        df=df,
        matched=matched,
        method="part sütunu üzrə qruplaşdırma və tapıntı cəmləri",
        sources=["Saatlıq dataset", "Tapıntılar"],
        table={"columns": ["Hissə", "Saat sayı", "Cəmi kVt·saat", "Orta/saat", "Median/saat", "Tapıntı", "Artıq kVt·saat"], "rows": rows},
        chart={
            "type": "bar",
            "title": "Günün hissələri üzrə tapılmış artıq istehlak (kVt·saat)",
            "x": chart_parts,
            "series": [{"name": "Artıq (kVt·saat)", "y": [round(part_waste[p], 0) for p in chart_parts], "color": COL_WASTE}],
            "y_label": "kVt·saat",
        },
        followups=["24 saatlıq median profili göstər", "Boş bina israfı nə qədərdir?"],
    )

def _handle_work_vs_nonwork(res: engine.Result) -> dict[str, Any]:
    df = res.data
    w = df[df["is_work"]]
    nw = df[~df["is_work"]]
    wd, nwd = int(w["date"].nunique()), int(nw["date"].nunique())
    w_day = float(w["kwh"].sum()) / max(wd, 1)
    nw_day = float(nw["kwh"].sum()) / max(nwd, 1)
    answer = (
        f"İş günləri və qeyri-iş günləri tam {len(df)} saat üzrə müqayisə edildi:\n"
        f"- İş günləri ({wd} gün, {len(w)} saat): cəmi {_fmt(w['kwh'].sum(), 0)} kVt·saat, günlük orta {_fmt(w_day, 0)} kVt·saat, "
        f"saatlıq orta {_fmt(w['kwh'].mean(), 1)} kVt·saat, orta insan {_fmt(w['people'].mean())} nəfər.\n"
        f"- Qeyri-iş günləri ({nwd} gün, {len(nw)} saat): cəmi {_fmt(nw['kwh'].sum(), 0)} kVt·saat, günlük orta {_fmt(nw_day, 0)} kVt·saat, "
        f"saatlıq orta {_fmt(nw['kwh'].mean(), 1)} kVt·saat, orta insan {_fmt(nw['people'].mean(), 1)} nəfər."
    )
    return _resp(
        status="verified",
        title="İş günü vs qeyri-iş günü müqayisəsi",
        answer=answer,
        df=df, matched=len(df), method="is_work bayrağı üzrə tam aqreqasiya", sources=["Saatlıq dataset"],
        metrics=[
            {"label": "İş günü / gün", "value": _fmt(w_day, 0), "unit": "kVt·saat", "tone": "act"},
            {"label": "Qeyri-iş / gün", "value": _fmt(nw_day, 0), "unit": "kVt·saat", "tone": "waste"},
            {"label": "İş günləri", "value": str(wd), "unit": "gün", "tone": "default"},
            {"label": "Qeyri-iş günləri", "value": str(nwd), "unit": "gün", "tone": "default"},
        ],
        table={
            "columns": ["Kateqoriya", "Gün", "Saat", "Cəmi kVt·saat", "Günlük orta", "Saatlıq orta", "Orta insan"],
            "rows": [
                ["İş günü", str(wd), str(len(w)), _fmt(w["kwh"].sum(), 0), _fmt(w_day, 0), _fmt(w["kwh"].mean(), 1), _fmt(w["people"].mean(), 0)],
                ["Qeyri-iş günü", str(nwd), str(len(nw)), _fmt(nw["kwh"].sum(), 0), _fmt(nw_day, 0), _fmt(nw["kwh"].mean(), 1), _fmt(nw["people"].mean(), 1)],
            ],
        },
        followups=["Boş bina qaydası üzrə qeyri-iş günü israfı nə qədərdir?", "Həftənin günləri üzrə orta istehlak necədir?"],
    )

def _handle_weekdays(res: engine.Result) -> dict[str, Any]:
    df = res.data
    daily = df.groupby(["date", "dow"]).agg(kwh=("kwh", "sum"), exp=("expected", "sum"), ex=("excess", "sum")).reset_index()
    g = daily.groupby("dow").agg(days=("kwh", "size"), kwh=("kwh", "mean"), exp=("exp", "mean"), ex=("ex", "mean")).reset_index()
    rows = [[WEEKDAYS_AZ[int(r["dow"])].capitalize(), str(int(r["days"])), _fmt(r["kwh"], 0), _fmt(r["exp"], 0), ("+" if r["ex"] >= 0 else "") + _fmt(r["ex"], 0)] for _, r in g.iterrows()]
    top = g.loc[g["kwh"].idxmax()]
    answer = (
        f"Həftənin 7 günü üzrə bütün {len(daily)} gün analiz edildi. "
        f"Günlük orta istehlakın ən yüksək olduğu gün {WEEKDAYS_AZ[int(top['dow'])]}dir: "
        f"{_fmt(top['kwh'], 0)} kVt·saat/gün (normal yük {_fmt(top['exp'], 0)} kVt·saat/gün)."
    )
    return _resp(
        status="verified",
        title="Həftənin günləri üzrə istehlak",
        answer=answer,
        df=df, matched=len(df), method="dow (0–6) üzrə günlük ortalama", sources=["Saatlıq dataset", "Normal yük modeli"],
        table={"columns": ["Həftənin günü", "Gün sayı", "Orta faktiki", "Orta normal", "Orta fərq"], "rows": rows},
        chart={
            "type": "bar",
            "title": "Həftənin günləri üzrə günlük orta istehlak",
            "x": [WEEKDAYS_AZ[int(r["dow"])].capitalize() for _, r in g.iterrows()],
            "series": [
                {"name": "Faktiki", "y": [round(float(v), 0) for v in g["kwh"]], "color": COL_ACT},
                {"name": "Normal yük", "y": [round(float(v), 0) for v in g["exp"]], "color": COL_EXP},
            ],
            "y_label": "kVt·saat/gün",
        },
    )

def _handle_seasons(res: engine.Result) -> dict[str, Any]:
    df = res.data
    daily = df.groupby("date").agg(t=("temp", "mean"), kwh=("kwh", "sum"), exp=("expected", "sum"), ex=("excess", "sum"), w=("is_work", "first")).reset_index()
    daily["season"] = daily["t"].apply(engine._season)
    rows = []
    chart_x, chart_y = [], []
    for s in ("isitmə", "keçid", "soyutma"):
        g = daily[daily["season"] == s]
        fs = [f for f in res.findings if f.kind == "dövr" and engine._season(f.mean_temp) == s]
        fx = sum(f.excess_kwh for f in fs)
        rows.append([s.capitalize(), str(len(g)), _fmt(g["t"].mean(), 1), _fmt(g["kwh"].mean(), 0), _fmt(g["kwh"].sum() / 1000, 1), str(len(fs)), _fmt(fx, 0)])
        chart_x.append(s.capitalize())
        chart_y.append(round(fx, 0))
    top_s = max(("isitmə", "keçid", "soyutma"), key=lambda s: sum(f.excess_kwh for f in res.findings if f.kind == "dövr" and engine._season(f.mean_temp) == s))
    answer = (
        "Fəsillər təqvimlə deyil, ölçülmüş xarici temperaturla təyin olunur (<=15°C isitmə, 15–22°C keçid, >=22°C soyutma).\n"
        f"Dövr tapıntılarında ən böyük artıq istehlak '{top_s}' fəslində qeydə alınıb."
    )
    return _resp(
        status="verified",
        title="Temperatura görə fəsillər",
        answer=answer,
        df=df, matched=len(df), method="Gündəlik orta temperatur üzrə fəsil təsnifatı", sources=["Saatlıq dataset", "Tapıntılar"],
        table={"columns": ["Fəsil", "Gün", "Orta °C", "Günlük orta kVt·saat", "Cəmi MWh", "Tapıntı", "Artıq kVt·saat"], "rows": rows},
        chart={
            "type": "bar",
            "title": "Fəsillər üzrə dövr tapıntılarının artıq istehlakı",
            "x": chart_x,
            "series": [{"name": "Artıq (kVt·saat)", "y": chart_y, "color": COL_WASTE}],
            "y_label": "kVt·saat",
        },
        followups=["Avadanlıq qrupları üzrə illik istehlak necədir?", "Temperatur və istehlak arasında korrelyasiya necədir?"],
    )

def _handle_savings(res: engine.Result, tariff: float) -> dict[str, Any]:
    df = res.data
    sav = engine.savings_table(res.findings, tariff)
    tot = sum(f.excess_kwh for f in res.findings)
    prev = sum(f.preventable_kwh for f in res.findings)
    r70 = sav[sav["ssenari"].str.startswith("70")].iloc[0]
    answer = (
        f"Tapılmış {len(res.findings)} tapıntı üzrə cəmi artıq istehlak {_fmt(tot, 0)} kVt·saat, "
        f"erkən xəbərdarlıqla önlənə bilən hissə isə {_fmt(prev, 0)} kVt·saatdır.\n"
        f"{_fmt(tariff, 3)} AZN/kVt·saat tariflə 70% aradan qaldırılma ssenarisində:\n"
        f"- Enerji qənaəti: {_fmt(r70['qənaət, kVt·saat'], 0)} kVt·saat\n"
        f"- Maliyyə qənaəti: {_fmt(r70['qənaət, AZN'], 0)} AZN\n"
        f"- Təbii qaz ekvivalenti: {_fmt(r70['təbii qaz, m³'], 0)} m³ (elektrik stansiyasında yandırılmayacaq qaz)\n"
        f"- CO2 azalması: {_fmt(r70['CO2, ton'], 1)} ton.\n"
        "Qeyd: Tarif datasetdə yoxdur, Qənaət bölməsindəki dəyərdən götürülür."
    )
    return _resp(
        status="verified",
        title="Enerji və maliyyə qənaəti ssenariləri",
        answer=answer,
        df=df, matched=len(df), method="Tapıntılar cəmi x aradan qaldırılma payı x istifadəçi tarifi", sources=["Tapıntılar", "İstifadəçi tarifi"],
        metrics=[
            {"label": "Cəmi artıq", "value": _fmt(tot, 0), "unit": "kVt·saat", "tone": "waste"},
            {"label": "70% enerji qənaəti", "value": _fmt(r70["qənaət, kVt·saat"], 0), "unit": "kVt·saat", "tone": "ok"},
            {"label": "70% maliyyə", "value": _fmt(r70["qənaət, AZN"], 0), "unit": "AZN", "tone": "ok"},
            {"label": "70% qaz ekvivalenti", "value": _fmt(r70["təbii qaz, m³"], 0), "unit": "m³", "tone": "ok"},
            {"label": "70% CO2 azalması", "value": _fmt(r70["CO2, ton"], 1), "unit": "ton", "tone": "ok"},
            {"label": "Tarif", "value": _fmt(tariff, 3), "unit": "AZN", "tone": "default"},
        ],
        table={
            "columns": ["Ssenari", "Enerji qənaəti (kVt·saat)", "Erkən xəbərdarlıqla", "Maliyyə qənaəti (AZN)", "Təbii qaz (m³)", "CO2 (ton)"],
            "rows": [
                [r["ssenari"], _fmt(r["qənaət, kVt·saat"], 0), _fmt(r["erkən xəbərdarlıqla, kVt·saat"], 0), _fmt(r["qənaət, AZN"], 0),
                 _fmt(r["təbii qaz, m³"], 0), _fmt(r["CO2, ton"], 2)]
                for _, r in sav.iterrows()
            ],
        },
    )

def _handle_impact(res: engine.Result, tariff: float) -> dict[str, Any]:
    df = res.data
    fac = engine.impact_factors()
    total = float(df["kwh"].sum())
    waste = float(sum(f.excess_kwh for f in res.findings))
    year = engine.energy_impact(total)
    full = engine.energy_impact(waste)
    imp70 = engine.energy_impact(waste * engine.SAVING_SHARE)
    answer = (
        f"Binanın {res.audit.get('dövr', '')} dövründəki elektrik istehlakı {_fmt(total, 0)} kVt·saatdır. "
        f"Azərbaycanda elektrik əsasən təbii qazla işləyən istilik elektrik stansiyalarında istehsal olunduğu üçün "
        f"bu, təxminən {_fmt(year['gas_m3'], 0)} m³ təbii qaz və {_fmt(year['co2_kg'] / 1000, 1)} ton CO2 deməkdir.\n"
        f"- Aşkarlanan artıq istehlak ({_fmt(waste, 0)} kVt·saat): {_fmt(full['gas_m3'], 0)} m³ qaz, {_fmt(full['co2_kg'] / 1000, 1)} ton CO2.\n"
        f"- 70% aradan qaldırılsa: {_fmt(imp70['kwh'], 0)} kVt·saat, {_fmt(imp70['kwh'] * tariff, 0)} AZN, "
        f"{_fmt(imp70['gas_m3'], 0)} m³ qaz, {_fmt(imp70['co2_kg'] / 1000, 1)} ton CO2 qənaət.\n\n"
        f"Əmsallar: 1 kVt·saat = {_fmt(fac['gas_m3_per_kwh'], 3)} m³ təbii qaz = {_fmt(fac['co2_kg_per_kwh'], 3)} kq CO2. "
        f"Mənbə: {fac['source']} Bu əmsallar datasetdən deyil, milli enerji statistikasından götürülüb."
    )
    sav = engine.savings_table(res.findings, tariff)
    return _resp(
        status="verified",
        title="CO2 və təbii qaz ekvivalenti",
        answer=answer,
        df=df, matched=len(df),
        method="kVt·saat × İES-in xüsusi yanacaq sərfi × qazın emissiya əmsalı",
        sources=["Saatlıq dataset", "Tapıntılar", "Azərenerji 2025", "IPCC 2006"],
        metrics=[
            {"label": "70% qənaət, qaz", "value": _fmt(imp70["gas_m3"], 0), "unit": "m³", "tone": "ok"},
            {"label": "70% qənaət, CO2", "value": _fmt(imp70["co2_kg"] / 1000, 1), "unit": "ton", "tone": "ok"},
            {"label": "Artıqlığın CO2 izi", "value": _fmt(full["co2_kg"] / 1000, 1), "unit": "ton", "tone": "waste"},
            {"label": "Dövr üzrə CO2 izi", "value": _fmt(year["co2_kg"] / 1000, 1), "unit": "ton", "tone": "default"},
        ],
        table={
            "columns": ["Ssenari", "Enerji (kVt·saat)", "Maliyyə (AZN)", "Təbii qaz (m³)", "CO2 (ton)"],
            "rows": [[r["ssenari"], _fmt(r["qənaət, kVt·saat"], 0), _fmt(r["qənaət, AZN"], 0),
                      _fmt(r["təbii qaz, m³"], 0), _fmt(r["CO2, ton"], 2)] for _, r in sav.iterrows()],
        },
        followups=["70% aradan qaldırılma ilə qənaət nə qədərdir?", "Ən böyük enerji israfı tapıntısı hansıdır?"],
    )

_IMPACT_PATTERN = re.compile(r"co2|karbon|emissiya|istixana|ekolog|yanacaq|tebii qaz|\bqaz(?:la|in|a|i)?\b|\bm3\b|m³")

def _handle_alerts(res: engine.Result, alerts: list[dict]) -> dict[str, Any]:
    df = res.data
    crit = [a for a in alerts if a["level"] == "kritik"]
    warn = [a for a in alerts if a["level"] != "kritik"]
    top = sorted(alerts, key=lambda a: -(a["excess"] or 0))[:10]
    answer = (
        f"Xəbərdarlıq jurnalında cəmi {len(alerts)} (gün, hissə) qeydi var: "
        f"{len(crit)} kritik və {len(warn)} xəbərdarlıq səviyyəli hadisə. "
        f"Ən böyük gündəlik artıqlıq {top[0]['date']} ({top[0]['part']}): +{_fmt(top[0]['excess'], 0)} kVt·saat (+{_fmt(top[0]['pct'], 1)}%)."
        if alerts else "Cari parametrlərlə xəbərdarlıq jurnalında qeyd yoxdur."
    )
    return _resp(
        status="verified",
        title="Xəbərdarlıq jurnalı icmalı",
        answer=answer,
        df=df, matched=len(df), method="Gündəlik (gün, hissə) hədd yoxlaması", sources=["Xəbərdarlıq jurnalı"],
        metrics=[
            {"label": "Cəmi qeyd", "value": str(len(alerts)), "unit": "hadisə", "tone": "act"},
            {"label": "Kritik", "value": str(len(crit)), "unit": "hadisə", "tone": "waste"},
            {"label": "Xəbərdarlıq", "value": str(len(warn)), "unit": "hadisə", "tone": "default"},
        ],
        table={
            "columns": ["Tarix", "Günün hissəsi", "Səviyyə", "Artıq kVt·saat", "Artım %", "Temp °C"],
            "rows": [[a["date"], a["part"], a["level"], f"+{_fmt(a['excess'], 0)}", f"+{_fmt(a['pct'], 1)}%", _fmt(a["temp"], 1)] for a in top],
        } if top else None,
    )

def _handle_model_and_corr(res: engine.Result) -> dict[str, Any]:
    df = res.data
    y = df["kwh"].to_numpy(float)
    yh = df["expected"].to_numpy(float)
    mae = float(np.mean(np.abs(y - yh)))
    mape = float(np.mean(np.abs(y - yh) / np.maximum(y, 1e-6)) * 100)
    ss_res = float(np.sum((y - yh) ** 2))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    r2_all = 1.0 - ss_res / max(ss_tot, 1e-9)

    norm_mask = np.ones(len(df), dtype=bool)
    for f in res.findings:
        if f.kind == "dövr":
            norm_mask &= ~engine.finding_mask(df, f).to_numpy()
    yc, yhc = y[norm_mask], yh[norm_mask]
    mae_c = float(np.mean(np.abs(yc - yhc)))
    r2_c = 1.0 - float(np.sum((yc - yhc) ** 2)) / max(float(np.sum((yc - np.mean(yc)) ** 2)), 1e-9)

    w = df[df["is_work"] & df["hour"].between(8, 17)]
    r_ppl = float(w["people"].corr(w["kwh"]))
    w_cool = w[w["temp"] >= 22]
    w_heat = w[w["temp"] <= 15]
    r_cool = float(w_cool["temp"].corr(w_cool["kwh"])) if len(w_cool) > 2 else float("nan")
    r_heat = float(w_heat["temp"].corr(w_heat["kwh"])) if len(w_heat) > 2 else float("nan")

    eng = engine.engineering_metrics(res)
    sig_rows = [[p, _fmt(res.info["sigma_daily"].get(p, 0), 1)] for p in engine.PART_ORDER]
    extra_slopes = []
    if eng["cooling_slope"] is not None:
        extra_slopes.append(f"soyutma meyli (+1°C): +{_fmt(eng['cooling_slope'], 2)} kVt·saat")
    if eng["heating_slope"] is not None:
        extra_slopes.append(f"isitmə meyli (-1°C): +{_fmt(eng['heating_slope'], 2)} kVt·saat")
    answer = (
        f"Normal yük modeli robust Huber reqressiyası ilə {res.info['iterations']} iterasiyada qurulub "
        f"({res.info['excluded_day_parts']} anomal gün-hissə təlimdən çıxarılıb).\n"
        f"- Anomal dövrlər istisna olmaqla normal saatlarda ({eng['clean_hours']} saat): R² = {_fmt(r2_c, 3)}, MAE = {_fmt(mae_c, 1)} kVt·saat/saat.\n"
        f"- Bütün {len(df)} saat üzrə (anomal dövrlər daxil): R² = {_fmt(r2_all, 3)}, MAE = {_fmt(mae, 1)} kVt·saat/saat, MAPE = {_fmt(mape, 1)}%.\n"
        f"- Mühəndis göstəriciləri: Yük əmsalı (Load Factor) = {_fmt(eng['load_factor_pct'], 1)}%, "
        f"gecə/gündüz baza nisbəti = {_fmt(eng['base_to_peak_pct'], 1)}%, tapıntıların xaricində qalan enerji payı = {_fmt(eng['efficiency_score'], 2)}%.\n"
        f"- İş saatları korrelyasiyaları: insan sayı ilə r = {_fmt(r_ppl, 2)}; "
        f"soyutma zonasında (>=22°C) temperatur ilə r = {_fmt(r_cool, 2)}; "
        f"isitmə zonasında (<=15°C) temperatur ilə r = {_fmt(r_heat, 2)}"
        + (f" ({'; '.join(extra_slopes)})." if extra_slopes else ".")
    )
    return _resp(
        status="verified",
        title="Model diaqnostikası və mühəndis göstəriciləri",
        answer=answer,
        df=df, matched=len(df), method="Huber spline reqressiya xətası, Pirson korrelyasiyası və yük əmsalı", sources=["Normal yük modeli", "Saatlıq dataset"],
        metrics=[
            {"label": "R² (normal saatlar)", "value": _fmt(r2_c, 3), "unit": "", "tone": "ok"},
            {"label": "Yük əmsalı", "value": _fmt(eng["load_factor_pct"], 1), "unit": "%", "tone": "act"},
            {"label": "Gecə/gündüz nisbəti", "value": _fmt(eng["base_to_peak_pct"], 1), "unit": "%", "tone": "default"},
            {"label": "Artıq kimi hesablanmayan pay", "value": _fmt(eng["efficiency_score"], 2), "unit": "%", "tone": "ok"},
        ],
        table={"columns": ["Günün hissəsi", "Gündəlik səs-küy σ (kVt·saat)"], "rows": sig_rows},
    )

def _handle_building(res: engine.Result) -> dict[str, Any]:
    df = res.data
    meta = res.audit.get("_meta", {})
    total = float(df["kwh"].sum())
    area_raw = str(meta.get("Obyektin sahəsi (m²)", "")).replace(" ", "").replace(",", ".")
    try:
        area = float(area_raw)
    except ValueError:
        area = None
    staff_m = re.search(r"\d+", str(meta.get("İşçi sayı", "")))
    staff = int(staff_m.group(0)) if staff_m else None
    night_med = float(df[df["is_work"] & df["hour"].isin(engine.PARTS["gecə"])]["kwh"].median())

    lines = [f"Obyekt: {meta.get('Obyektin adı', '—')} ({meta.get('Obyektin təyinatı', '—')})."]
    if area:
        lines.append(f"- Ümumi sahə: {_fmt(area, 0)} m²; enerji intensivliyi: {_fmt(total / area, 1)} kVt·saat/m²/il.")
    if staff:
        lines.append(f"- Ştat sayı: {_fmt(staff)} nəfər; işçi başına illik istehlak: {_fmt(total / staff, 0)} kVt·saat.")
    lines.append(f"- İş günü gecə baza yükü (23:00–04:59 median): {_fmt(night_med, 1)} kVt·saat/saat.")

    rows = [[k, v] for k, v in meta.items()]
    return _resp(
        status="verified",
        title="Bina pasportu və enerji intensivliyi",
        answer="\n".join(lines),
        df=df, matched=len(df), method="Dataset başlığı (meta) + illik cəm/sahə nisbəti", sources=["Dataset meta məlumatı", "Saatlıq dataset"],
        metrics=[
            {"label": "Sahə", "value": _fmt(area, 0) if area else "—", "unit": "m²", "tone": "default"},
            {"label": "İntensivlik", "value": _fmt(total / area, 1) if area else "—", "unit": "kVt·saat/m²/il", "tone": "act"},
            {"label": "İşçi başına", "value": _fmt(total / staff, 0) if staff else "—", "unit": "kVt·saat", "tone": "default"},
            {"label": "Gecə bazası", "value": _fmt(night_med, 1), "unit": "kVt", "tone": "default"},
        ],
        table={"columns": ["Pasport göstəricisi", "Dəyər"], "rows": rows} if rows else None,
    )

def _handle_audit(res: engine.Result) -> dict[str, Any]:
    df = res.data
    aud = {k: v for k, v in res.audit.items() if not k.startswith("_")}
    answer = (
        f"Data auditinə görə xam faylda {_fmt(aud['sətir (xam)'])} sətir oxunub, "
        f"{_fmt(aud['analizə daxil sətir'])} sətir analizə daxil edilib "
        f"(boş/yanlış: {aud['boş/yanlış dəyərli sətir']}, təkrar saat: {aud['təkrar saat']}, çatışmayan saat: {aud['çatışmayan saat']}).\n"
        f"Dövr: {aud['dövr']}, iş günü: {aud['iş günü']}, qeyri-iş günü: {aud['qeyri-iş günü']}, temperatur: {aud['temperatur aralığı, °C']}."
    )
    return _resp(
        status="verified",
        title="Data audit və sütun keyfiyyəti",
        answer=answer,
        df=df, matched=len(df), method="Tam fayl oxunuşu və 8 760 saatlıq bütövlük yoxlaması", sources=["Data audit"],
        table={"columns": ["Audit göstəricisi", "Dəyər"], "rows": [[k, str(v)] for k, v in aud.items()]},
    )

def _handle_hourly_profile(res: engine.Result) -> dict[str, Any]:
    df = res.data
    prof = df.groupby(["is_work", "hour"]).agg(k=("kwh", "median"), p=("people", "median")).reset_index()
    w = prof[prof["is_work"]].sort_values("hour")
    nw = prof[~prof["is_work"]].sort_values("hour")
    pk_w = w.loc[w["k"].idxmax()]
    min_w = w.loc[w["k"].idxmin()]
    answer = (
        f"24 saatlıq median profil bütün {len(df)} saat üzrə hesablandı:\n"
        f"- İş günü ən yüksək median saat: {int(pk_w['hour']):02d}:00 ({_fmt(pk_w['k'], 1)} kVt·saat/saat, median {_fmt(pk_w['p'])} nəfər)\n"
        f"- İş günü ən aşağı median saat: {int(min_w['hour']):02d}:00 ({_fmt(min_w['k'], 1)} kVt·saat/saat)"
    )
    return _resp(
        status="verified",
        title="24 saatlıq median istehlak profili",
        answer=answer,
        df=df, matched=len(df), method="Saat (0–23) x gün tipi üzrə median", sources=["Saatlıq dataset"],
        table={
            "columns": ["Saat", "İş günü median", "Qeyri-iş median", "İş günü insan"],
            "rows": [
                [f"{int(rw['hour']):02d}:00", _fmt(rw["k"], 1), _fmt(rnw["k"], 1), _fmt(rw["p"], 0)]
                for (_, rw), (_, rnw) in zip(w.iterrows(), nw.iterrows())
            ],
        },
        chart={
            "type": "line",
            "title": "24 saatlıq median profil: iş günü vs qeyri-iş günü",
            "x": [f"{int(h):02d}:00" for h in w["hour"]],
            "series": [
                {"name": "İş günü", "y": [round(float(v), 1) for v in w["k"]], "color": COL_ACT},
                {"name": "Qeyri-iş günü", "y": [round(float(v), 1) for v in nw["k"]], "color": COL_WASTE},
            ],
            "y_label": "kVt·saat/saat",
        },
    )

def _handle_overview(res: engine.Result, eq: pd.DataFrame | None, tariff: float) -> dict[str, Any]:
    df = res.data
    total = float(df["kwh"].sum())
    waste = float(sum(f.excess_kwh for f in res.findings))
    prev = float(sum(f.preventable_kwh for f in res.findings))
    aud = res.audit
    top_f = max(res.findings, key=lambda f: f.excess_kwh) if res.findings else None
    m = df.groupby("month").agg(act=("kwh", "sum"), exp=("expected", "sum")).reset_index()
    imp70 = engine.energy_impact(waste * engine.SAVING_SHARE)

    answer = (
        f"Bütün {len(df)} saatlıq ölçmə ({aud['dövr']}) analiz edildi:\n"
        f"- İllik cəmi istehlak: {_fmt(total, 0)} kVt·saat ({_fmt(total/1000, 1)} MVt·saat) — {aud['iş günü']} iş günü, {aud['qeyri-iş günü']} qeyri-iş günü.\n"
        f"- Aşkarlanan artıq istehlak ({len(res.findings)} tapıntı): {_fmt(waste, 0)} kVt·saat ({_fmt(waste/total*100, 2)}%).\n"
        f"- Erkən xəbərdarlıqla önlənə bilən: {_fmt(prev, 0)} kVt·saat; 70% aradan qaldırılma ilə qənaət: {_fmt(waste * engine.SAVING_SHARE * tariff, 0)} AZN ({_fmt(tariff, 3)} AZN tariflə).\n"
        f"- 70% qənaətin ekvivalenti: {_fmt(imp70['gas_m3'], 0)} m³ təbii qaz və {_fmt(imp70['co2_kg'] / 1000, 1)} ton CO2."
    )
    if top_f:
        answer += f"\n- Ən böyük tapıntı: {top_f.start} – {top_f.end} ({top_f.part}), {_fmt(top_f.excess_kwh, 0)} kVt·saat."
    if eq is not None and not eq.empty:
        top_e = eq.sort_values("kvt_saat", ascending=False).iloc[0]
        answer += f"\n- Avadanlıqlarda ən böyük pay: {top_e['qrup']} ({_fmt(top_e['pay_%'], 1)}%)."

    return _resp(
        status="verified",
        title="Dataset üzrə tam icmal",
        answer=answer,
        df=df, matched=len(df), method="100% dataset + tapıntılar + qənaət hesablaması", sources=["Saatlıq dataset", "Tapıntılar", "Data audit"],
        metrics=[
            {"label": "Dövr üzrə istehlak", "value": _fmt(total / 1000, 1), "unit": "MVt·saat", "tone": "act"},
            {"label": "Artıq istehlak", "value": _fmt(waste / 1000, 1), "unit": "MVt·saat", "tone": "waste"},
            {"label": "İsraf payı", "value": _fmt(waste / total * 100, 2), "unit": "%", "tone": "waste"},
            {"label": "Tapıntılar", "value": str(len(res.findings)), "unit": "ədəd", "tone": "default"},
        ],
        chart={
            "type": "bar",
            "title": "Aylar üzrə faktiki və normal yük (MVt·saat)",
            "x": [MONTHS_AZ[int(x)].capitalize()[:3] for x in m["month"]],
            "series": [
                {"name": "Faktiki", "y": [round(float(v) / 1000, 1) for v in m["act"]], "color": COL_ACT},
                {"name": "Normal yük", "y": [round(float(v) / 1000, 1) for v in m["exp"]], "color": COL_EXP},
            ],
            "y_label": "MVt·saat",
        },
        followups=[
            "Sabah səhər ilk nəyi yoxlamalıyıq?",
            "15 iyul ilə 17 iyulu müqayisə et",
            "Aylar üzrə tam istehlak cədvəlini göstər",
        ],
    )

def _norm_year(ts: pd.Timestamp, df: pd.DataFrame) -> pd.Timestamp:
    dmin = df["date"].min()
    if ts.year == 2025 and dmin.year != 2025:
        try:
            return ts.replace(year=int(dmin.year))
        except ValueError:
            return ts
    return ts

def _handle_two_dates(d1: pd.Timestamp, d2: pd.Timestamp, res: engine.Result) -> dict[str, Any]:
    df = res.data
    d1, d2 = _norm_year(d1, df), _norm_year(d2, df)
    s1 = df[df["date"] == d1].sort_values("hour")
    s2 = df[df["date"] == d2].sort_values("hour")
    if s1.empty or s2.empty:
        missing = f"{d1:%Y-%m-%d}" if s1.empty else f"{d2:%Y-%m-%d}"
        return _resp(
            status="not_in_data",
            title=f"{missing} tarixi datasetdə tapılmadı",
            answer=f"Müqayisə ediləcək {missing} tarixi yüklənmiş datasetdə yoxdur ({df['date'].min():%Y-%m-%d} – {df['date'].max():%Y-%m-%d}).",
            df=df, matched=0, method="İki tarixin müqayisəsi", sources=["Saatlıq dataset"],
        )
    a1, e1 = float(s1["kwh"].sum()), float(s1["expected"].sum())
    a2, e2 = float(s2["kwh"].sum()), float(s2["expected"].sum())
    w1 = float(s1[s1["hour"].between(8, 17)]["kwh"].sum())
    w2 = float(s2[s2["hour"].between(8, 17)]["kwh"].sum())
    diff = a1 - a2
    pct = (a1 / max(a2, 1e-9) - 1) * 100
    merged = s1[["hour", "kwh", "temp", "people"]].merge(
        s2[["hour", "kwh", "temp", "people"]], on="hour", suffixes=("_1", "_2")
    )
    answer = (
        f"{d1:%Y-%m-%d} və {d2:%Y-%m-%d} tarixləri bütün 24 saat üzrə müqayisə edildi:\n"
        f"- {d1:%Y-%m-%d}: gün cəmi {_fmt(a1, 1)} kVt·saat (iş saatları 08–17: {_fmt(w1, 1)} kVt·saat), "
        f"normal {_fmt(e1, 1)} kVt·saat, orta temp {_fmt(s1['temp'].mean(), 1)}°C, orta insan {_fmt(s1['people'].mean())} nəfər.\n"
        f"- {d2:%Y-%m-%d}: gün cəmi {_fmt(a2, 1)} kVt·saat (iş saatları 08–17: {_fmt(w2, 1)} kVt·saat), "
        f"normal {_fmt(e2, 1)} kVt·saat, orta temp {_fmt(s2['temp'].mean(), 1)}°C, orta insan {_fmt(s2['people'].mean())} nəfər.\n"
        f"- Günlük fərq ({d1:%d.%m} − {d2:%d.%m}): {'+' if diff >= 0 else ''}{_fmt(diff, 1)} kVt·saat ({'+' if pct >= 0 else ''}{_fmt(pct, 1)}%); "
        f"iş saatları fərqi: {'+' if w1 >= w2 else ''}{_fmt(w1 - w2, 1)} kVt·saat."
    )
    return _resp(
        status="verified",
        title=f"Müqayisə: {d1:%Y-%m-%d} və {d2:%Y-%m-%d}",
        answer=answer,
        df=df, matched=len(s1) + len(s2), method="İki günün saatlıq (00:00–23:00) müqayisəsi", sources=["Saatlıq dataset"],
        metrics=[
            {"label": f"{d1:%d.%m} cəmi", "value": _fmt(a1, 0), "unit": "kVt·saat", "tone": "waste" if diff > 0 else "act"},
            {"label": f"{d2:%d.%m} cəmi", "value": _fmt(a2, 0), "unit": "kVt·saat", "tone": "act"},
            {"label": "Günlük fərq", "value": ("+" if diff >= 0 else "") + _fmt(diff, 0), "unit": "kVt·saat", "tone": "waste" if diff > 0 else "ok"},
            {"label": "İş saatı fərqi", "value": ("+" if w1 >= w2 else "") + _fmt(w1 - w2, 0), "unit": "kVt·saat", "tone": "default"},
        ],
        table={
            "columns": ["Saat", f"{d1:%d.%m} kVt·s", f"{d2:%d.%m} kVt·s", "Fərq", f"{d1:%d.%m} °C", f"{d2:%d.%m} °C"],
            "rows": [
                [
                    f"{int(r['hour']):02d}:00", _fmt(r["kwh_1"], 1), _fmt(r["kwh_2"], 1),
                    ("+" if r["kwh_1"] >= r["kwh_2"] else "") + _fmt(r["kwh_1"] - r["kwh_2"], 1),
                    _fmt(r["temp_1"], 1), _fmt(r["temp_2"], 1),
                ]
                for _, r in merged.iterrows()
            ],
        },
        chart={
            "type": "line",
            "title": f"{d1:%d.%m.%Y} vs {d2:%d.%m.%Y} saatlıq istehlak",
            "x": [f"{int(h):02d}:00" for h in merged["hour"]],
            "series": [
                {"name": f"{d1:%d.%m.%Y}", "y": [round(float(v), 1) for v in merged["kwh_1"]], "color": COL_WASTE},
                {"name": f"{d2:%d.%m.%Y}", "y": [round(float(v), 1) for v in merged["kwh_2"]], "color": COL_ACT, "dash": "dot"},
            ],
            "y_label": "kVt·saat",
        },
        followups=["Ən böyük tapıntının sübutunu göstər", "İllik ümumi icmal nədir?"],
    )

def _handle_date_range(d1: pd.Timestamp, d2: pd.Timestamp, res: engine.Result) -> dict[str, Any]:
    df = res.data
    a, b = sorted((_norm_year(d1, df), _norm_year(d2, df)))
    sub = df[df["date"].between(a, b)]
    if sub.empty:
        return _resp(
            status="not_in_data",
            title="Dövr üzrə ölçmə tapılmadı",
            answer=f"{a:%Y-%m-%d} – {b:%Y-%m-%d} aralığında heç bir ölçmə yoxdur.",
            df=df, matched=0, method="Tarix aralığı filtri", sources=["Saatlıq dataset"],
        )
    act, exp = float(sub["kwh"].sum()), float(sub["expected"].sum())
    ex = act - exp
    daily = sub.groupby("date").agg(act=("kwh", "sum"), exp=("expected", "sum"), ex=("excess", "sum"), t=("temp", "mean")).reset_index()
    hits = [
        f"№{i+1} ({f.part}: +{_fmt(f.excess_kwh)} kVt·saat)"
        for i, f in enumerate(res.findings)
        if f.start <= f"{b:%Y-%m-%d}" and f.end >= f"{a:%Y-%m-%d}"
    ]
    answer = (
        f"{a:%Y-%m-%d} – {b:%Y-%m-%d} dövrü ({len(daily)} gün, {len(sub)} saat) üzrə tam göstəricilər:\n"
        f"- Faktiki istehlak: {_fmt(act, 0)} kVt·saat ({_fmt(act / 1000, 2)} MVt·saat)\n"
        f"- Gözlənilən normal yük: {_fmt(exp, 0)} kVt·saat; fərq: {'+' if ex >= 0 else ''}{_fmt(ex, 0)} kVt·saat\n"
        f"- Orta temperatur {_fmt(sub['temp'].mean(), 1)}°C, orta insan sayı {_fmt(sub['people'].mean())} nəfər."
    )
    if hits:
        answer += f"\n- Bu dövrlə kəsişən tapıntılar: {'; '.join(hits)}."
    return _resp(
        status="verified",
        title=f"Dövr analizi: {a:%Y-%m-%d} – {b:%Y-%m-%d}",
        answer=answer,
        df=df, matched=len(sub), method="Tarix aralığı üzrə tam aqreqasiya", sources=["Saatlıq dataset", "Normal yük modeli"],
        metrics=[
            {"label": "Gün / saat", "value": str(len(daily)), "unit": f"gün ({len(sub)} saat)", "tone": "act"},
            {"label": "Faktiki", "value": _fmt(act, 0), "unit": "kVt·saat", "tone": "default"},
            {"label": "Normal yük", "value": _fmt(exp, 0), "unit": "kVt·saat", "tone": "default"},
            {"label": "Fərq", "value": ("+" if ex >= 0 else "") + _fmt(ex, 0), "unit": "kVt·saat", "tone": "waste" if ex > 0 else "ok"},
        ],
        chart={
            "type": "bar",
            "title": f"{a:%d.%m} – {b:%d.%m} günlük faktiki vs normal yük",
            "x": [f"{d:%d.%m}" for d in daily["date"]],
            "series": [
                {"name": "Faktiki", "y": [round(float(v), 0) for v in daily["act"]], "color": COL_ACT},
                {"name": "Normal yük", "y": [round(float(v), 0) for v in daily["exp"]], "color": COL_EXP},
            ],
            "y_label": "kVt·saat",
        } if len(daily) <= 60 else None,
    )

def _handle_all_months(res: engine.Result) -> dict[str, Any]:
    df = res.data
    m = df.groupby("month").agg(act=("kwh", "sum"), exp=("expected", "sum"), ex=("excess", "sum"), t=("temp", "mean")).reset_index().sort_values("month")
    pk = m.loc[m["act"].idxmax()]
    mn = m.loc[m["act"].idxmin()]
    answer = (
        f"Bütün {len(m)} ay üzrə tam istehlak cədvəli hesablandı ({len(df)} saatlıq ölçmə):\n"
        f"- Ən yüksək istehlak: {MONTHS_AZ[int(pk['month'])].capitalize()} ({_fmt(pk['act'] / 1000, 1)} MVt·saat, orta {_fmt(pk['t'], 1)}°C)\n"
        f"- Ən aşağı istehlak: {MONTHS_AZ[int(mn['month'])].capitalize()} ({_fmt(mn['act'] / 1000, 1)} MVt·saat, orta {_fmt(mn['t'], 1)}°C)"
    )
    return _resp(
        status="verified",
        title="Aylar üzrə tam enerji cədvəli",
        answer=answer,
        df=df, matched=len(df), method="12 ayın tam cəmlənməsi", sources=["Saatlıq dataset", "Normal yük modeli"],
        table={
            "columns": ["Ay", "Faktiki (kVt·s)", "Normal (kVt·s)", "Fərq", "Orta °C"],
            "rows": [
                [MONTHS_AZ[int(r["month"])].capitalize(), _fmt(r["act"], 0), _fmt(r["exp"], 0), ("+" if r["ex"] >= 0 else "") + _fmt(r["ex"], 0), _fmt(r["t"], 1)]
                for _, r in m.iterrows()
            ],
        },
        chart={
            "type": "bar",
            "title": "Aylar üzrə faktiki və normal yük (MVt·saat)",
            "x": [MONTHS_AZ[int(x)].capitalize()[:3] for x in m["month"]],
            "series": [
                {"name": "Faktiki", "y": [round(float(v) / 1000, 1) for v in m["act"]], "color": COL_ACT},
                {"name": "Normal yük", "y": [round(float(v) / 1000, 1) for v in m["exp"]], "color": COL_EXP},
            ],
            "y_label": "MVt·saat",
        },
    )

def _handle_temp_stats(res: engine.Result) -> dict[str, Any]:
    df = res.data
    hot = df.loc[df["temp"].idxmax()]
    cold = df.loc[df["temp"].idxmin()]
    m = df.groupby("month").agg(t=("temp", "mean"), k=("kwh", "mean")).reset_index()
    r_all = float(df["temp"].corr(df["kwh"]))
    answer = (
        f"Bütün {len(df)} saatlıq ölçmə üzrə xarici temperatur statistikası:\n"
        f"- Orta temperatur: {_fmt(df['temp'].mean(), 1)}°C (median {_fmt(df['temp'].median(), 1)}°C)\n"
        f"- Minimum: {_fmt(cold['temp'], 1)}°C ({cold['date']:%Y-%m-%d} {int(cold['hour']):02d}:00) · "
        f"Maksimum: {_fmt(hot['temp'], 1)}°C ({hot['date']:%Y-%m-%d} {int(hot['hour']):02d}:00)\n"
        f"- İstehlak ilə xətti korrelyasiya: r = {_fmt(r_all, 2)}."
    )
    return _resp(
        status="verified",
        title="Temperatur statistikası",
        answer=answer,
        df=df, matched=len(df), method="Bütün saatlar üzrə temp statistikası", sources=["Saatlıq dataset"],
        metrics=[
            {"label": "Orta temp", "value": _fmt(df["temp"].mean(), 1), "unit": "°C", "tone": "act"},
            {"label": "Maksimum", "value": _fmt(hot["temp"], 1), "unit": "°C", "tone": "waste"},
            {"label": "Minimum", "value": _fmt(cold["temp"], 1), "unit": "°C", "tone": "default"},
        ],
        table={
            "columns": ["Ay", "Orta °C", "Orta saatlıq kVt·saat"],
            "rows": [[MONTHS_AZ[int(r["month"])].capitalize(), _fmt(r["t"], 1), _fmt(r["k"], 1)] for _, r in m.iterrows()],
        },
    )

def _handle_people_stats(res: engine.Result) -> dict[str, Any]:
    df = res.data
    w = df[df["is_work"] & df["hour"].between(8, 17)]
    nw = df[~df["is_work"]]
    pk = df.loc[df["people"].idxmax()]
    r_ppl = float(w["people"].corr(w["kwh"]))
    answer = (
        f"Bütün {len(df)} saatlıq ölçmə üzrə binadakı insan sayı (doluluq) statistikası:\n"
        f"- İş saatlarında (08:00–17:00) orta doluluq: {_fmt(w['people'].mean())} nəfər (median {_fmt(w['people'].median())} nəfər)\n"
        f"- Qeyri-iş günlərində orta insan sayı: {_fmt(nw['people'].mean(), 1)} nəfər\n"
        f"- Maksimum qeydə alınan insan sayı: {_fmt(pk['people'])} nəfər ({pk['date']:%Y-%m-%d} {int(pk['hour']):02d}:00)\n"
        f"- İş saatlarında insan sayı ilə istehlak korrelyasiyası: r = {_fmt(r_ppl, 2)}."
    )
    return _resp(
        status="verified",
        title="Binanın doluluğu (insan sayı)",
        answer=answer,
        df=df, matched=len(df), method="Bütün saatlar üzrə people statistikası", sources=["Saatlıq dataset"],
        metrics=[
            {"label": "İş saatı orta", "value": _fmt(w["people"].mean()), "unit": "nəfər", "tone": "act"},
            {"label": "Maksimum", "value": _fmt(pk["people"]), "unit": "nəfər", "tone": "default"},
            {"label": "Qeyri-iş orta", "value": _fmt(nw["people"].mean(), 1), "unit": "nəfər", "tone": "default"},
        ],
    )

def _handle_help(res: engine.Result, eq: pd.DataFrame | None) -> dict[str, Any]:
    df = res.data
    return _resp(
        status="verified",
        title="Sİ Söhbət — Dataset üzrə sorğu bələdçisi",
        answer=(
            f"{_available_summary(df, eq)}\n\n"
            "Mənə tarix, iki günün müqayisəsi, ay, temperatur/insan şərti, tapıntılar, qənaət və ya ilk yoxlanılacaq problem barədə istənilən sualı verə bilərsiniz."
        ),
        df=df, matched=len(df), method="Dataset imkanlarının icmalı", sources=["Saatlıq dataset", "Tapıntılar"],
        followups=[
            "Sabah səhər ilk nəyi yoxlamalıyıq?",
            "15 iyul ilə 17 iyulu müqayisə et",
            "Orta temperatur və doluluq nə qədərdir?",
            "Aylar üzrə tam istehlak cədvəlini göstər",
        ],
    )

_FINDING_REF = re.compile(r"(?:tapinti|№|#|\bno\.?)\s*(\d+)|\b(\d+)(?:-?[a-z]+)?(?:\s+nomreli)?\s+tapinti")

def answer_question(
    question: str,
    res: engine.Result,
    eq: pd.DataFrame | None = None,
    alerts: list[dict] | None = None,
    tariff: float = engine.DEFAULT_TARIFF,
    finding_id: int | None = None,
) -> dict[str, Any]:
    raw_q = (question or "").strip()
    qn = _norm(raw_q)
    df = res.data
    alerts = alerts or []

    if not raw_q:
        return _resp(
            status="out_of_scope",
            title="Boş sual",
            answer="Zəhmət olmasa datasetlə bağlı bir sual yazın.",
            df=df, matched=0, method="Giriş yoxlaması", sources=[],
        )

    blocked = _check_scope(qn, raw_q, df, eq)
    if blocked is not None:
        return blocked

    if _IMPACT_PATTERN.search(qn) and not _FINDING_REF.search(qn):
        return _handle_impact(res, tariff)

    if finding_id is not None and 0 <= finding_id < len(res.findings):
        return _handle_findings(qn, res, eq=eq, tariff=tariff, force_idx=finding_id)

    if _FINDING_REF.search(qn):
        return _handle_findings(qn, res, eq=eq, tariff=tariff)

    dates = _extract_dates(raw_q, qn)
    if len(dates) >= 2:
        is_range = any(w in qn for w in ("dovr", "araliq", "qeder")) or ("-" in raw_q or "–" in raw_q)
        if is_range and not any(w in qn for w in ("muqayise", "vs", "ferq")):
            return _handle_date_range(dates[0], dates[1], res)
        return _handle_two_dates(dates[0], dates[1], res)
    if dates:
        return _handle_date(dates[0], res, alerts)

    months = _extract_months(qn)
    if months:
        filtered = _handle_threshold(qn, res)
        if filtered is not None:
            return filtered
        return _handle_months(months, res)

    if any(w in qn for w in ("aylar", "ayliq", "12 ay", "butun ay")):
        return _handle_all_months(res)

    thr = _handle_threshold(qn, res)
    if thr is not None:
        return thr

    if any(w in qn for w in ("tapinti", "anomaliya", "israf dovr", "en boyuk israf", "en cox israf", "sebeb", "subut", "oxsar normal", "hell", "tedbir", "tovsiye", "ne etmeli", "ilk", "ilkin", "prioritet", "problem", "ne bas verib", "yoxlamali")):
        return _handle_findings(qn, res, eq=eq, tariff=tariff)

    if any(w in qn for w in ("bos bina", "heftesonu", "tekrarlanan")):
        return _handle_empty_building(res)

    if any(w in qn for w in ("avadanliq", "ciller", "chiller", "vrf", "ahu", "vav", "qazanxana", "nasos", "qizdirici", "rozetka", "isiq", "lift", "server")):
        return _handle_equipment(qn, res, eq)

    if any(w in qn for w in ("en yuksek", "pik", "maksimum", "en az", "minimum", "en asagi", "en isti", "en soyuq", "en cox")):
        return _handle_extremes(qn, res)

    if ("is gunu" in qn and ("qeyri-is" in qn or "qeyri is" in qn)) or ("is gunleri" in qn and "muqayise" in qn):
        return _handle_work_vs_nonwork(res)

    if any(w in qn for w in ("heftenin gun", "hefte gun", "bazar ertesi", "cersenbe", "cume", "senbe")):
        return _handle_weekdays(res)

    if any(w in qn for w in ("gunun hisse", "gece", "seher", "is saat", "axsam", "qeyri-is", "qeyri is")):
        return _handle_dayparts(qn, res)

    if any(w in qn for w in ("fesil", "isitme", "soyutma", "kecid", "yay", "qis", "yaz", "payiz")):
        return _handle_seasons(res)

    if any(w in qn for w in ("qenaet", "maliyye", "azn", "ssenari", "erken xeberdarliq", "onlene bilen", "xerc", "itki", "itir", "pul")):
        return _handle_savings(res, tariff)

    if any(w in qn for w in ("xeberdarliq", "kritik", "siqnal", "jurnal")):
        return _handle_alerts(res, alerts)

    if any(w in qn for w in ("model", "huber", "deqiqlik", "r2", "mae", "mape", "sigma", "korrelyasiya", "asili", "tesir", "yuk emsali", "load factor", "effektivlik", "bazal nisbet", "meyil", "derece basina", "hessasliq")):
        return _handle_model_and_corr(res)

    if any(w in qn for w in ("temperatur", "temp", "derece", "istilik")):
        return _handle_temp_stats(res)
    if any(w in qn for w in ("insan", "nefer", "doluluq", "adam", "heyat")):
        return _handle_people_stats(res)

    if any(w in qn for w in ("pasport", "sahe", "m2", "intensivlik", "isci basina", "obyekt", "stat")):
        return _handle_building(res)

    if any(w in qn for w in ("audit", "keyfiyyet", "bos", "tekrar", "setir", "sutun", "nece saat", "dovru")):
        return _handle_audit(res)

    if any(w in qn for w in ("profil", "saatliq", "saatlar uzre", "hansi saat")):
        return _handle_hourly_profile(res)

    if any(w in qn for w in ("salam", "komek", "ne ede bilersen", "ne sorusa bilerem")):
        return _handle_help(res, eq)

    return _handle_overview(res, eq, tariff)

def build_suggestions(res: engine.Result, eq: pd.DataFrame | None = None) -> list[dict[str, Any]]:
    df = res.data
    m_tot = df.groupby("month")["kwh"].sum()
    peak_m = int(m_tot.idxmax()) if not m_tot.empty else 7
    peak_day = df.groupby("date")["kwh"].sum().idxmax()

    groups = [
        {
            "category": "İsraf və tapıntılar",
            "items": [
                "Sabah səhər ilk nəyi yoxlamalıyıq?",
                "Ən böyük enerji israfı tapıntısı hansıdır?",
                "Boş bina (qeyri-iş günü) israfı nə qədərdir?",
                "70% aradan qaldırılma ilə qənaət nə qədərdir?",
            ],
        },
        {
            "category": "Tarix və dövr sorğuları",
            "items": [
                f"{MONTHS_AZ[peak_m].capitalize()} ayında cəmi istehlak və artıq yük nə qədərdir?",
                "15 iyul ilə 17 iyulu müqayisə et",
                "Aylar üzrə tam istehlak cədvəlini göstər",
                f"{peak_day:%Y-%m-%d} tarixində saatlıq istehlak necə olub?",
            ],
        },
        {
            "category": "Mühəndis və model analizi",
            "items": [
                "Temperatur 30 dərəcədən yuxarı olan saatlarda istehlak necədir?",
                "Orta temperatur və doluluq nə qədərdir?",
                "Modelin dəqiqliyi (R², MAE) və korrelyasiya necədir?",
                "Avadanlıq qrupları üzrə illik istehlak necədir?" if eq is not None else "Bina pasportu və enerji intensivliyi nə qədərdir?",
            ],
        },
        {
            "category": "CO2 və qaz ekvivalenti",
            "items": [
                "70% qənaət CO2 və təbii qaz baxımından nə qədərdir?",
                "Binanın illik CO2 izi nə qədərdir?",
            ],
        },
        {
            "category": "Sərhəd testi",
            "items": [
                "Binanın su sərfiyyatı nə qədərdir?",
                "Azərbaycanın paytaxtı haradır?",
            ],
        },
    ]
    return groups
