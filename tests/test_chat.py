import pathlib
import re

from fastapi.testclient import TestClient

import engine
import server

client = TestClient(server.app)
DATA = pathlib.Path(__file__).parent.parent / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"

def test_zero_emojis_in_project():
    root = pathlib.Path(__file__).parent.parent
    emoji_re = re.compile(
        r"[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F02F\U0001F0A0-\U0001F0FF\uFE0F]"
    )
    hits = []
    for p in root.rglob("*"):
        if ".agents" in p.parts or ".pytest_cache" in p.parts or "vendor" in p.parts:
            continue
        if (
            p.is_file()
            and p.suffix in (".py", ".js", ".html", ".css")
            and "plotly" not in p.name
            and "three" not in p.name
        ):
            txt = p.read_text(encoding="utf-8", errors="ignore")
            for i, line in enumerate(txt.splitlines(), 1):
                found = emoji_re.findall(line)
                if found:
                    hits.append(f"{p.name}:{i}: {found}")
    assert hits == [], f"Layihədə emoji tapıldı: {hits}"

def test_chat_full_dataset_exactness():
    df, audit = engine.load_dataset(DATA)
    res = engine.analyze(df, audit)

    r = client.post("/api/chat", json={"question": "İyul ayında cəmi istehlak nə qədərdir?"})
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "verified"
    assert j["audit"]["rows_scanned"] == 8760
    assert j["audit"]["rows_matched"] == 744
    assert j["audit"]["coverage_pct"] == 100.0
    july_mwh = f"{res.data[res.data['month'] == 7]['kwh'].sum() / 1000:.2f}".replace(".", ",")
    assert any(july_mwh in m["value"] for m in j["metrics"])

    r = client.post("/api/chat", json={"question": "2025-07-15 tarixində istehlak necə olub?"})
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "verified"
    assert j["audit"]["rows_matched"] == 24
    assert j["chart"] is not None and len(j["chart"]["x"]) == 24

    r = client.post("/api/chat", json={"question": "Ən yüksək pik saat hansıdır?"})
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "verified"
    pk = res.data.loc[res.data["kwh"].idxmax()]
    assert f"{pk['date']:%Y-%m-%d}" in j["answer"]

    r = client.post("/api/chat", json={"question": "Temperatur 30 dərəcədən yuxarı olan saatlar"})
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "verified"
    assert j["audit"]["rows_matched"] == int((res.data["temp"] > 30).sum())

    r = client.post("/api/chat", json={"question": "Çiller və VRF soyutma illik istehlakı nə qədərdir?"})
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "verified"
    assert "390" in j["answer"]

    r = client.post("/api/chat", json={"question": "Boş bina israfı nə qədərdir?"})
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "verified"
    assert j["audit"]["rows_matched"] == int(res.data["empty_ref"].notna().sum())

    r = client.post("/api/chat", json={"question": "Modelin dəqiqliyi R2 və korrelyasiya necədir?"})
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "verified"
    assert "Huber" in j["answer"] and len(j["metrics"]) == 4

def test_chat_strict_scope_and_not_in_data():
    for q in [
        "Azərbaycanın paytaxtı haradır?",
        "Sabah hava necə olacaq?",
        "Python kodu yaz",
    ]:
        r = client.post("/api/chat", json={"question": q})
        assert r.status_code == 200
        j = r.json()
        assert j["status"] == "out_of_scope", f"Kənar sual rədd edilmədi: {q}"
        assert j["audit"]["rows_matched"] == 0

    for q in ["CO2 emissiyası nə qədərdir?", "70% qənaət təbii qaz ilə nə qədər olardı?"]:
        j = client.post("/api/chat", json={"question": q}).json()
        assert j["status"] == "verified" and j["title"] == "CO2 və təbii qaz ekvivalenti", q
        assert "m³" in j["answer"] and "CO2" in j["answer"]

    for q in [
        "Su sərfiyyatı nə qədərdir?",
        "Azərişıq tarifi neçədir?",
        "Qaz sərfiyyatı nə qədərdir?",
    ]:
        r = client.post("/api/chat", json={"question": q})
        assert r.status_code == 200
        j = r.json()
        assert j["status"] == "not_in_data", f"Datasetdə olmayan sual tanınmadı: {q}"
        assert j["audit"]["rows_matched"] == 0

def test_chat_suggestions_and_ui_routes():
    r = client.get("/api/chat/suggestions")
    assert r.status_code == 200
    j = r.json()
    assert j["scope"]["rows"] == 8760
    assert len(j["suggestions"]) >= 3

    idx = client.get("/")
    assert idx.status_code == 200
    assert "Gnomon" in idx.text
    assert 'data-page="sohbet"' in idx.text
    assert "Sİ Söhbət" in idx.text
    assert idx.headers.get("x-content-type-options") == "nosniff"
    assert idx.headers.get("x-frame-options") == "DENY"

def test_chat_flexible_natural_questions():
    for q in (
        "Sabah səhər ilk nəyi yoxlamalıyıq?",
        "15 iyul ilə 17 iyulu müqayisə et",
        "Orta temperatur neçədir?",
        "Binada maksimum neçə nəfər olub?",
        "Saat 14-də orta istehlak nə qədərdir?",
        "Aylar üzrə istehlak cədvəlini göstər",
    ):
        r = client.post("/api/chat", json={"question": q})
        assert r.status_code == 200
        j = r.json()
        assert j["status"] == "verified", f"Sualla cavab alınmadı: {q} -> {j['status']} / {j['title']}"
        assert j["audit"]["rows_matched"] > 0

    cmp_j = client.post("/api/chat", json={"question": "15 iyul ilə 17 iyulu müqayisə et"}).json()
    assert cmp_j["audit"]["rows_matched"] == 48
    assert cmp_j["chart"] is not None

    hr_j = client.post("/api/chat", json={"question": "Saat 14-də orta istehlak nə qədərdir?"}).json()
    assert hr_j["audit"]["rows_matched"] == 365

    mo_j = client.post("/api/chat", json={"question": "Aylar üzrə istehlak cədvəlini göstər"}).json()
    assert mo_j["table"] is not None and len(mo_j["table"]["rows"]) == 12

def test_engineering_metrics_and_security_guards():
    r = client.get("/api/analyze")
    assert r.status_code == 200
    assert r.headers.get("x-content-type-options") == "nosniff"
    d = r.json()
    eng = d["engineering"]

    df, audit = engine.load_dataset(DATA)
    res = engine.analyze(df, audit)
    expected_lf = round(float(res.data["kwh"].mean()) / float(res.data["kwh"].max()) * 100.0, 1)
    assert eng["load_factor_pct"] == expected_lf
    assert 0 < eng["efficiency_score"] <= 100
    assert 0 < eng["base_to_peak_pct"] < 100
    assert eng["cooling_slope"] is not None and eng["cooling_slope"] > 0
    assert eng["heating_slope"] is not None and eng["heating_slope"] > 0
    assert eng["clean_r2"] > 0.8

    rc = client.post("/api/chat", json={"question": "Yük əmsalı (Load Factor) və səmərəlilik neçədir?"})
    assert rc.status_code == 200
    jc = rc.json()
    assert jc["status"] == "verified"
    assert str(expected_lf).replace(".", ",") in jc["answer"]

    bad = client.post("/api/chat", json={"question": "a" * 1001})
    assert bad.status_code == 422

def test_problem_proof_solution_savings_and_no_status_dot():
    import io
    import openpyxl

    html = (pathlib.Path(__file__).parent.parent / "static" / "index.html").read_text(encoding="utf-8")
    css = (pathlib.Path(__file__).parent.parent / "static" / "app.css").read_text(encoding="utf-8")
    assert 'class="dot"' not in html
    assert ".status .dot" not in css

    r = client.get("/api/analyze")
    assert r.status_code == 200
    findings = r.json()["findings"]
    assert len(findings) > 0
    for f in findings:
        assert f["headline"]
        assert f["system"]
        assert isinstance(f["solutions"], list) and len(f["solutions"]) >= 2
        assert f["verification"]
        assert f["daily_excess"] >= 0
        assert f["waste_share_pct"] >= 0

    xr = client.get("/api/export.xlsx")
    assert xr.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(xr.content), read_only=True)
    assert "Tədbirlər planı" in wb.sheetnames

    rc = client.post("/api/chat", json={"question": "Ən böyük tapıntının həlli və tədbiri nədir?"})
    assert rc.status_code == 200
    jc = rc.json()
    assert jc["status"] == "verified"
    assert "Təklif olunan həll" in jc["answer"] and "qənaət" in jc["answer"].lower()

def test_styled_findings_and_full_overview_exports():
    import io
    import openpyxl

    xr = client.get("/api/export.xlsx")
    assert xr.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(xr.content))
    assert wb.sheetnames == ["Tapıntılar", "Tədbirlər planı"]
    ws = wb["Tapıntılar"]
    assert ws.freeze_panes == "A2"
    assert ws["A1"].fill.start_color.rgb.endswith("0F172A")
    last_row = ws.max_row
    assert ws[f"A{last_row}"].value == "CƏMİ"
    assert str(ws[f"E{last_row}"].value).startswith("=SUM(")

    hr = client.get("/api/export/icmal.pdf")
    assert hr.status_code == 200
    assert hr.headers["content-type"] == "application/pdf"
    assert hr.content[:5] == b"%PDF-" and len(hr.content) > 50_000
    assert b"gnomon_umumi_icmal.pdf" in hr.headers["content-disposition"].encode()

    ixr = client.get("/api/export/icmal.xlsx")
    assert ixr.status_code == 200
    assert ixr.content[:2] == b"PK"
    iwb = openpyxl.load_workbook(io.BytesIO(ixr.content))
    assert "İcmal və Xəritələr" in iwb.sheetnames
    assert "Tapıntılar" in iwb.sheetnames and "Tədbirlər planı" in iwb.sheetnames

def test_no_external_ai_or_agent_names_and_explain_works():
    root = pathlib.Path(__file__).parent.parent
    forbidden = re.compile(
        r"\b(claude|anthropic|openai|chatgpt|gemini|antigravity|opus|sonnet|haiku|copilot|deepseek)\b"
        r"|anthropic_api_key|anthropic_auth_token|ant auth|cursor\s+(ai|ide)",
        re.I,
    )
    hits = []
    for p in root.rglob("*"):
        if any(part in p.parts for part in (".agents", ".pytest_cache", "vendor", "fonts", "__pycache__")):
            continue
        if (
            p.is_file()
            and p.suffix in (".py", ".js", ".html", ".css", ".md", ".txt")
            and "plotly" not in p.name
            and "three" not in p.name
            and p.name != "test_chat.py"
        ):
            txt = p.read_text(encoding="utf-8", errors="ignore")
            for i, line in enumerate(txt.splitlines(), 1):
                if forbidden.search(line):
                    hits.append(f"{p.name}:{i}: {line.strip()}")
    assert hits == [], f"Xarici agent/provayder adı tapıldı: {hits}"

    er = client.post("/api/explain", json={"file_id": "sample", "tariff": 0.125})
    assert er.status_code == 200
    ej = er.json()
    assert ej["ungrounded"] == []
    assert len(ej["text"]) > 200

def test_remote_model_grounding_and_hallucination_fallback(monkeypatch):
    import ai_explain

    monkeypatch.setenv("GNOMON_AI_API_KEY", "test-key")
    monkeypatch.setenv("GNOMON_AI_BASE_URL", "https://example.invalid/v1beta")
    monkeypatch.setenv("GNOMON_AI_MODEL", "test-model")
    assert ai_explain.remote_configured() is True

    monkeypatch.setattr(
        ai_explain,
        "call_remote_model",
        lambda *args, **kwargs: "23 iyun – 16 iyul dövründə 22 368 kVt·saat artıq istehlak qeydə alınıb.",
    )
    er = client.post("/api/explain", json={"file_id": "sample", "tariff": 0.125})
    assert er.status_code == 200
    ej = er.json()
    assert ej["ungrounded"] == []
    assert "22 368" in ej["text"]

    cr = client.post("/api/chat", json={"question": "Ən böyük tapıntı hansıdır?"})
    assert cr.status_code == 200
    cj = cr.json()
    assert cj["status"] == "verified"
    assert "22 368" in cj["answer"]
    assert "təsdiqlənib" in cj["audit"]["method"]

    monkeypatch.setattr(
        ai_explain,
        "call_remote_model",
        lambda *args, **kwargs: "İstehlak 987654 kVt·saat olub.",
    )
    hr = client.post("/api/chat", json={"question": "Ən böyük tapıntı hansıdır?"})
    assert hr.status_code == 200
    hj = hr.json()
    assert hj["status"] == "verified"
    assert "987654" not in hj["answer"]
    assert "Tapıntı №4" in hj["answer"]
    assert "təsdiqlənib" not in hj["audit"]["method"]


def test_chat_routes_every_finding_reference_form():
    res, _ = server._analyze("sample")
    biggest = max(range(len(res.findings)), key=lambda i: res.findings[i].excess_kwh) + 1
    cases = {"1 nömrəli tapıntını izah et": 1, "3-cü tapıntı": 3, "Tapıntı №2 haqqında": 2,
             "#4 tapıntı": 4, "Ən böyük israf hansıdır?": biggest}
    for question, number in cases.items():
        j = client.post("/api/chat", json={"question": question}).json()
        assert j["title"].startswith(f"Tapıntı №{number}:"), (question, j["title"])
