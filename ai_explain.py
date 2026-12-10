from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request

REPORT_SYSTEM = (
    "Sən inzibati binada enerji israfını analiz edən baş mühəndissən. "
    "Sənə JSON formatında yalnız ölçülmüş datadan hesablanmış faktlar verilir. "
    "QAYDALAR: 1) Yalnız verilən JSON-dakı rəqəmlərdən istifadə et, yeni rəqəm, faiz, "
    "tarif, norma və ya xarici mənbə uydurma. 2) Səbəbləri yerində yoxlanılmalı ehtimal "
    "kimi ifadə et. 3) Azərbaycan dilində aydın başlanğıc, prioritet tapıntılar, sübutlar "
    "və praktik mühəndis addımları yaz."
)

CHAT_SYSTEM = (
    "Sən Gnomon enerji analitikası köməkçisisən. İstifadəçinin sualını YALNIZ "
    "verilmiş JSON kontekstindəki hesablanmış rəqəmlər əsasında Azərbaycan dilində "
    "aydın və qısa izah et. Heç bir yeni rəqəm, faiz və ya xarici məlumat uydurma; "
    "yalnız kontekstdəki rəqəmləri saxla."
)

def remote_configured() -> bool:
    key = (os.getenv("GNOMON_AI_API_KEY") or "").strip()
    base = (os.getenv("GNOMON_AI_BASE_URL") or "").strip()
    model = (os.getenv("GNOMON_AI_MODEL") or "").strip()
    return bool(key and model and base.startswith("https://"))

def call_remote_model(
    system_prompt: str,
    user_prompt: str,
    max_tokens: int = 1400,
    timeout: float = 20.0,
) -> str | None:
    if not remote_configured():
        return None
    key = (os.getenv("GNOMON_AI_API_KEY") or "").strip()
    base = (os.getenv("GNOMON_AI_BASE_URL") or "").strip().rstrip("/")
    model = (os.getenv("GNOMON_AI_MODEL") or "").strip()
    url = f"{base}/models/{model}:generateContent"
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {"temperature": 0.15, "maxOutputTokens": max_tokens},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
        return text or None
    except (urllib.error.URLError, TimeoutError, KeyError, IndexError, TypeError, ValueError):
        return None

def facts_payload(findings, audit, savings_df) -> dict:
    return {
        "data_audit": {k: v for k, v in audit.items() if not k.startswith("_")},
        "cəmi_artıq_kvt_saat": round(sum(f.excess_kwh for f in findings)),
        "cəmi_qarşısı_alına_bilən_kvt_saat": round(sum(f.preventable_kwh for f in findings)),
        "tapıntı_sayı": len(findings),
        "tapıntılar": [
            {"№": i + 1, "başlanğıc": f.start, "son": f.end, "günün_hissəsi": f.part,
             "artıq_kvt_saat": round(f.excess_kwh), "faktiki_kvt_saat": round(f.actual_kwh),
             "gözlənilən_kvt_saat": round(f.expected_kwh), "gün_sayı": f.days,
             "orta_temp_C": f.mean_temp, "orta_insan": f.mean_people, "növ": f.kind,
             "etibarlılıq": f.confidence, "ehtimal_səbəb": f.cause, "sübut": f.evidence,
             "xəbərdarlıq_tarixi": f.alert_date, "qarşısı_alına_bilən_kvt_saat": round(f.preventable_kwh)}
            for i, f in enumerate(findings)
        ],
        "qənaət_ssenariləri": savings_df.to_dict(orient="records"),
    }

_NUM = re.compile(r"\d+(?:[ \u00a0\u202f]\d{3}(?!\d))*(?:[.,]\d+)*")

def _numbers(text: str) -> set[float]:
    out = set()
    for m in _NUM.findall(text):
        s = m.replace(" ", "").replace("\u00a0", "").replace("\u202f", "")
        if s.count(",") and s.count("."):
            s = s.replace(",", "")
        elif s.count(",") == 1 and len(s.split(",")[1]) != 3:
            s = s.replace(",", ".")
        else:
            s = s.replace(",", "")
        try:
            out.add(float(s))
        except ValueError:
            pass
    return out

_LIST_MARKER = re.compile(r"(?m)^\s*(?:[-*•#]+\s*)?(?:\*\*)?(?:Prioritet\s+|Tapıntı\s+|№\s*)?\d{1,2}[.):](?:\*\*)?\s+")

def _tolerance(k: float) -> float:
    return max(0.05, 0.005 * abs(k))

def grounding_check(answer: str, facts: dict) -> list[float]:
    known = _numbers(json.dumps(facts, ensure_ascii=False))
    unknown = []
    for x in _numbers(_LIST_MARKER.sub("", answer)):
        if any(abs(x - k) <= _tolerance(k) for k in known):
            continue
        unknown.append(x)
    return sorted(unknown)

def template_summary(facts: dict) -> str:
    lines = []
    tf = facts["tapıntılar"]
    total = facts["cəmi_artıq_kvt_saat"]
    lines.append(f"Analiz {facts['data_audit']['analizə daxil sətir']} saatlıq ölçmə əsasında aparılıb; "
                 f"{len(tf)} tapıntı üzrə cəmi {total:,} kVt·saat artıq istehlak aşkarlanıb.")
    for t in sorted(tf, key=lambda r: -r["artıq_kvt_saat"]):
        lines.append(f"- {t['başlanğıc']} – {t['son']} ({t['günün_hissəsi']}): {t['artıq_kvt_saat']:,} kVt·saat artıq "
                     f"(faktiki {t['faktiki_kvt_saat']:,}, gözlənilən {t['gözlənilən_kvt_saat']:,}). "
                     f"Ehtimal səbəb: {t['ehtimal_səbəb']}.")
    return "\n".join(lines)

def _fmt_num(val: int | float) -> str:
    return f"{round(float(val)):,}".replace(",", " ")

def _deterministic_summary(facts: dict) -> str:
    audit = facts["data_audit"]
    tf = facts["tapıntılar"]
    total = facts["cəmi_artıq_kvt_saat"]
    prev_total = facts.get("cəmi_qarşısı_alına_bilən_kvt_saat",
                           round(sum(t["qarşısı_alına_bilən_kvt_saat"] for t in tf)))
    ranked = sorted(tf, key=lambda r: -r["artıq_kvt_saat"])

    lines: list[str] = []
    lines.append("## 1. İcra xülasəsi və data əhatəsi")
    lines.append(
        f"Analiz {audit['dövr']} dövrü üzrə {audit['analizə daxil sətir']} saatlıq ölçmə əsasında icra olunub. "
        f"Ümumilikdə {len(tf)} ədəd normadan artıq istehlak halı müəyyən edilib və cəmi artıqlıq "
        f"{_fmt_num(total)} kVt·saat təşkil edir."
    )
    lines.append(
        f"Tarixi simulyasiyada siqnal günündən sonrakı "
        f"{_fmt_num(prev_total)} kVt·saat artıq sərfiyyat hesablanıb."
    )

    lines.append("")
    lines.append("## 2. Prioritet israf dövrləri və mühəndis təhlili")
    if not ranked:
        lines.append("- Seçilmiş həssaslıq parametrləri ilə normadan kənar dövr tapılmayıb.")
    else:
        for idx, t in enumerate(ranked, 1):
            lines.append(
                f"### {idx}. {t['başlanğıc']} – {t['son']} · {t['günün_hissəsi']} "
                f"({_fmt_num(t['artıq_kvt_saat'])} kVt·saat artıq)"
            )
            lines.append(
                f"- Ölçülmüş göstəricilər: {t['gün_sayı']} gün ərzində faktiki "
                f"{_fmt_num(t['faktiki_kvt_saat'])} kVt·saat, modelin gözlənilən norması "
                f"{_fmt_num(t['gözlənilən_kvt_saat'])} kVt·saat "
                f"(orta temperatur {t['orta_temp_C']}°C, orta insan sayı {t['orta_insan']})."
            )
            lines.append(f"- Ehtimal olunan texniki səbəb: {t['ehtimal_səbəb']}.")
            lines.append(f"- Data sübutu: {t['sübut']}")
            if not t["xəbərdarlıq_tarixi"]:
                continue
            lines.append(
                f"- Erkən xəbərdarlıq: {t['xəbərdarlıq_tarixi']} tarixində siqnal yaranır; "
                f"qarşısı alına bilən hissə {_fmt_num(t['qarşısı_alına_bilən_kvt_saat'])} kVt·saatdır "
                f"(etibarlılıq: {t['etibarlılıq']})."
            )

    lines.append("")
    lines.append("## 3. Qənaət ssenariləri")
    for row in facts.get("qənaət_ssenariləri", []):
        lines.append(
            f"- {row['ssenari']}: dövr üzrə {_fmt_num(row['qənaət, kVt·saat'])} kVt·saat "
            f"(erkən xəbərdarlıqla {_fmt_num(row['erkən xəbərdarlıqla, kVt·saat'])} kVt·saat), "
            f"təqribən {_fmt_num(row['qənaət, AZN'])} AZN."
        )

    lines.append("")
    lines.append("## 4. Tövsiyə olunan icra ardıcıllığı")
    if ranked:
        for i, t in enumerate(ranked[:5], 1):
            lines.append(
                f"- Prioritet {i}: {t['başlanğıc']} – {t['son']} ({t['günün_hissəsi']}) — "
                f"{_fmt_num(t['artıq_kvt_saat'])} kVt·saat; tapıntı №{t['№']} üzrə {t['ehtimal_səbəb']}."
            )

    return "\n".join(lines)

def hybrid_metadata() -> dict:
    active = remote_configured()
    return {
        "architecture": "hybrid",
        "mode": "ml_plus_remote_ai" if active else "ml_plus_grounded_ai",
        "ml_model": "İterativ Huber parça-xətti spline təxminetmə modeli (gün tipi × saat × temperatur + insan sayı)",
        "ai_layer": "Fakt-təsdiqli Sİ şərh və Sİ Söhbət qatı (avtomatik halüsinasiya yoxlaması)",
        "remote_ai_active": active,
        "grounding_policy": "Sİ mətnindəki hər rəqəm hesablanmış faktlarla yoxlanır; uyğunsuz rəqəm olarsa, mətn atılır və deterministik cavab göstərilir. CO2 və qaz əmsalları mənbəli sabitlərdir.",
    }

def ai_summary(facts: dict) -> tuple[str, list[float]]:
    if remote_configured():
        reply = call_remote_model(
            REPORT_SYSTEM,
            "Faktlar (JSON):\n" + json.dumps(facts, ensure_ascii=False),
            max_tokens=2000,
            timeout=25.0,
        )
        if reply:
            bad = grounding_check(reply, facts)
            if not bad:
                return reply, []

    text = _deterministic_summary(facts)
    return text, grounding_check(text, facts)

def enhance_chat_response(question: str, resp: dict, facts: dict) -> dict:
    if resp.get("status") != "verified" or not remote_configured():
        return resp
    ctx = {
        "sual": question,
        "hesablanmış_cavab": resp.get("answer", ""),
        "göstəricilər": resp.get("metrics", []),
        "cədvəl": (resp.get("table") or {}).get("rows", [])[:15],
        "dataset_faktları": facts,
    }
    reply = call_remote_model(
        CHAT_SYSTEM,
        json.dumps(ctx, ensure_ascii=False),
        max_tokens=900,
        timeout=18.0,
    )
    if not reply or grounding_check(reply, ctx):
        return resp

    out = dict(resp)
    out["answer"] = reply
    audit = dict(resp.get("audit") or {})
    method = audit.get("method", "")
    audit["method"] = f"{method} + Sİ dil modeli (rəqəmlər 100% təsdiqlənib)" if method else "Sİ dil modeli (rəqəmlər 100% təsdiqlənib)"
    out["audit"] = audit
    return out
