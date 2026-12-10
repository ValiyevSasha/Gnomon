from fastapi.testclient import TestClient

import server

client = TestClient(server.app)

def test_analyze_and_exports():
    r = client.get("/api/analyze")
    assert r.status_code == 200
    d = r.json()
    assert len(d["hourly"]["kwh"]) == 8760
    assert d["kpi"]["findings"] == len(d["findings"]) <= 25
    assert abs(d["kpi"]["waste"] - sum(f["excess"] for f in d["findings"])) <= len(d["findings"])
    assert str(int(d["kpi"]["waste"])) in d["summary"].replace(",", "")
    assert client.get("/api/export.csv").status_code == 200
    assert client.get("/api/export.xlsx").content[:2] == b"PK"

def test_index_served():
    r = client.get("/")
    assert r.status_code == 200 and "app.js" in r.text

def test_finding_proof_uses_disjoint_hours_and_selected_chat():
    res, _ = server._analyze("sample")
    payload = client.get("/api/analyze").json()
    used = set()
    for finding, view in zip(res.findings, payload["findings"]):
        rows = server.engine.proof_rows(res.data, finding)
        assert used.isdisjoint(rows.index)
        used.update(rows.index)
        window = view["window"]
        delta = sum(a - b for d, a, b in zip(window["date"], window["act"], window["exp"])
                    if finding.start <= d <= finding.end)
        assert abs(delta - finding.excess_kwh) <= 0.051
    idx = next(i for i, f in enumerate(res.findings) if f.kind == "təkrarlanan")
    f = res.findings[idx]
    assert f.preventable_kwh == 0
    answer = client.post("/api/chat", json={"question": f"Tapıntı №{idx+1} ({f.start} – {f.end}) üzrə sübut"}).json()
    assert answer["title"].startswith(f"Tapıntı №{idx+1}:")
    assert payload["validation"]["hours"] > 0

def test_upload_preview_gaps_and_capability_links():
    import pandas as pd
    df, _ = server.engine.load_dataset(server.SAMPLE)
    df = df.loc[df.date < df.date.min() + pd.Timedelta(days=32)].copy()
    df = df.loc[df.date != df.date.min() + pd.Timedelta(days=4)]
    cols = {"date": "Tarix", "hour": "Saat", "kwh": "İstehlak", "daytype_raw": "Gün",
            "temp": "Temperatur", "people": "İnsan"}
    file = ("energy.csv", df[list(cols)].rename(columns=cols).to_csv(index=False).encode())
    owner, visitor = TestClient(server.app), TestClient(server.app)
    audit = owner.post("/api/preview", files={"file": file}).json()
    assert audit["çatışmayan saat"] == 24
    upload = owner.post("/api/upload", files={"file": file})
    assert upload.status_code == 200, upload.text
    params = {"file_id": upload.json()["file_id"]}
    data = owner.get("/api/analyze", params=params).json()
    h = data["hourly"]
    assert max(h["day_index"]) == len(h["dates"]) - 1
    assert visitor.get("/api/analyze", params=params).status_code == 200
    server._cached_analysis.cache_clear()
    assert visitor.get("/api/export.csv", params=params).status_code == 200
    assert visitor.get("/api/analyze", params={"file_id": "x" * 43}).status_code == 404
    assert visitor.get("/api/analyze", params={"file_id": "../server"}).status_code == 404

def test_chat_finding_id_multicondition_and_verification_api():
    res, _ = server._analyze("sample")
    target_idx = max(range(len(res.findings)), key=lambda i: res.findings[i].excess_kwh)
    target_f = res.findings[target_idx]
    rc = client.post("/api/chat", json={
        "question": "Bu problemin həlli nədir? (2025-01-01 ilə qarışmasın)",
        "finding_id": target_idx,
    })
    assert rc.status_code == 200
    jc = rc.json()
    assert jc["status"] == "verified"
    assert jc["title"].startswith(f"Tapıntı №{target_idx + 1}:")
    assert target_f.start in jc["title"]

    rm = client.post("/api/chat", json={"question": "İyulda 30°C-dən isti iş saatları"})
    assert rm.status_code == 200
    jm = rm.json()
    assert jm["status"] == "verified"
    expected_cnt = int(((res.data["month"] == 7) & (res.data["temp"] > 30) & (res.data["part"] == "iş saatları")).sum())
    assert jm["audit"]["rows_matched"] == expected_cnt

    vr = client.get("/api/verification", params={
        "file_id": "sample", "finding_id": target_idx, "intervention": "2025-07-05"
    })
    assert vr.status_code == 200
    vj = vr.json()
    assert "hours" in vj and "available" in vj
    bad_vr = client.get("/api/verification", params={
        "file_id": "sample", "finding_id": target_idx, "intervention": "not-a-date"
    })
    assert bad_vr.status_code == 422
