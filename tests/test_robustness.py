import io

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import engine
import server

COLS = {"date": "Tarix", "hour": "Saat", "kwh": "Elektrik enerjisi sərfiyyatı (kVt·saat)",
        "daytype_raw": "İş / qeyri-iş günü", "temp": "Xarici temperatur (°C)",
        "people": "İşçi / istifadəçi sayı (mövcuddursa)"}


@pytest.fixture(scope="module")
def frame():
    df, _ = engine.load_dataset(server.SAMPLE)
    df = df.loc[df.date < df.date.min() + pd.Timedelta(days=60)].copy()
    spike = df.date.between(df.date.min() + pd.Timedelta(days=20), df.date.min() + pd.Timedelta(days=27))
    df.loc[spike & df.is_work & df.hour.between(8, 17), "kwh"] *= 1.35
    out = df[list(COLS)].rename(columns=COLS)
    out["Tarix"] = out["Tarix"].dt.strftime("%Y-%m-%d")
    return out


def _load(frame, **kw):
    buf = io.BytesIO(frame.to_csv(index=False, **kw).encode("utf-8"))
    buf.name = "data.csv"
    return engine.load_dataset(buf)


def _spans(res):
    return [(f.start, f.end, f.part) for f in res.findings]


def test_semicolon_csv_with_decimal_comma_matches_comma_csv(frame):
    a_df, a_audit = _load(frame)
    b_df, b_audit = _load(frame, sep=";", decimal=",")
    assert len(a_df) == len(b_df) == len(frame)
    assert np.allclose(a_df.kwh, b_df.kwh) and np.allclose(a_df.temp, b_df.temp)
    assert _spans(engine.analyze(a_df, a_audit)) == _spans(engine.analyze(b_df, b_audit))


def test_empty_or_missing_people_column_is_supported(frame):
    empty = frame.copy()
    empty[COLS["people"]] = np.nan
    df, audit = _load(empty)
    assert len(df) == len(frame) and (df.people == 0).all()
    assert "insan sayı" in audit
    res = engine.analyze(df, audit)
    assert res.findings

    partial = frame.copy()
    partial.loc[partial.index[::7], COLS["people"]] = np.nan
    df, audit = _load(partial)
    assert len(df) == len(frame) and df.people.notna().all()
    assert any("doldurulub" in k for k in audit)

    df, audit = _load(frame.drop(columns=[COLS["people"]]))
    assert len(df) == len(frame)


@pytest.mark.parametrize("factor", [1 / 30, 3])
def test_findings_do_not_depend_on_building_size(frame, factor):
    base_df, base_audit = _load(frame)
    base = engine.analyze(base_df, base_audit)
    scaled = frame.copy()
    scaled[COLS["kwh"]] = scaled[COLS["kwh"]] * factor
    df, audit = _load(scaled)
    res = engine.analyze(df, audit)
    assert _spans(res) == _spans(base)
    assert res.info["min_kwh"] == pytest.approx(base.info["min_kwh"] * factor, rel=1e-3)
    waste = sum(f.excess_kwh for f in res.findings)
    assert waste == pytest.approx(sum(f.excess_kwh for f in base.findings) * factor, rel=0.01)


def test_hours_numbered_1_to_24_and_missing_daytype(frame):
    shifted = frame.copy()
    shifted["Saat"] = shifted["Saat"] + 1
    df, _ = _load(shifted)
    assert df.hour.min() == 0 and df.hour.max() == 23 and len(df) == len(frame)

    df, audit = _load(frame.drop(columns=[COLS["daytype_raw"]]))
    assert len(df) == len(frame)
    assert (df.is_work == (df.date.dt.day_of_week < 5)).all()
    assert "gün tipi" in audit


def test_daytype_variants_are_recognised():
    work, nonwork = engine._classify_days(pd.Series(["İş günü", "IŞ GÜNÜ", "1", "Workday", "Qeyri-iş günü",
                                                     "Bayram", "istirahət günü", "0", "weekend"]))
    assert work.tolist() == [True, True, True, True, False, False, False, False, False]
    assert nonwork.tolist() == [False, False, False, False, True, True, True, True, True]


def test_history_is_shared_persistent_and_capped(frame, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "HISTORY_LIMIT", 3)
    monkeypatch.setattr(server, "UPLOAD_DIR", tmp_path)
    uploader, visitor = TestClient(server.app), TestClient(server.app)
    small = frame.iloc[: 24 * 35].to_csv(index=False).encode()
    ids = []
    for i in range(4):
        r = uploader.post("/api/upload", files={"file": (f"bina_{i}.csv", small)})
        assert r.status_code == 200, r.text
        assert r.json()["entry"]["hours"] == 24 * 35
        ids.append(r.json()["file_id"])
    items = visitor.get("/api/history").json()["items"]
    assert items[0]["sample"] is True and items[0]["findings"] > 0
    listed = [x["file_id"] for x in items[1:]]
    assert set(listed) == set(ids[1:]) and len(listed) == 3
    server._cached_analysis.cache_clear()
    assert visitor.get("/api/analyze", params={"file_id": ids[-1]}).status_code == 200
    assert visitor.get("/api/analyze", params={"file_id": ids[0]}).status_code == 404
    bad = uploader.post("/api/upload", files={"file": ("pis.csv", b"a,b\n1,2\n")})
    assert bad.status_code == 422
    assert len(visitor.get("/api/history").json()["items"]) == 4


def test_impact_factors_are_consistent():
    imp = engine.energy_impact(1000)
    assert imp["gas_m3"] == pytest.approx(1000 * 232 / 1154)
    assert imp["co2_kg"] == pytest.approx(imp["gas_m3"] * 0.03382 * 56.1)
    sav = engine.savings_table([], engine.DEFAULT_TARIFF)
    assert {"təbii qaz, m³", "CO2, ton"} <= set(sav.columns)
    assert engine.DEFAULT_TARIFF == 0.125


def test_grounding_rejects_wrong_small_numbers_and_accepts_rounding():
    import ai_explain
    facts = {"tapıntı_sayı": 12, "cəmi": 90402, "pct": 7.53, "tarix": "2025-03-10", "temp": 4.7}
    assert ai_explain.grounding_check("12 tapıntı, 90 402 kVt·saat, 7,53%, 10 mart, 4,7 °C", facts) == []
    assert ai_explain.grounding_check("### 3. 2025-03-10\n- Prioritet 2: təxminən 90 400 kVt·saat, 7,5%", facts) == []
    assert ai_explain.grounding_check("7 tapıntı tapılıb", facts) == [7.0]
    assert ai_explain.grounding_check("israf 5,5% təşkil edir", facts) == [5.5]
    assert ai_explain.grounding_check("+18% artım", facts) == [18.0]
    assert ai_explain.grounding_check("artıq 95 000 kVt·saat", facts) == [95000.0]
