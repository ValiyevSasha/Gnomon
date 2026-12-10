import json

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

import building
import server

client = TestClient(server.app)

def test_default_model_matches_norm():
    m = building.default_model(12, 55, 18600, 3.6)
    assert m["stats"]["floors"] == 12
    assert m["stats"]["rooms_per_floor"] == [55] * 12
    assert abs(m["stats"]["footprint_m2"] - 1550) < 1
    ids = [r["id"] for f in m["floors"] for r in f["rooms"]]
    assert len(set(ids)) == 660
    w, d = m["size"]["w"], m["size"]["d"]
    assert all(0 <= x <= w + 1e-6 and 0 <= y <= d + 1e-6 for f in m["floors"] for r in f["rooms"] for x, y in r["poly"])

def test_dxf_round_trip():
    m = building.model_from_dxf(building.sample_dxf(), "numune.dxf", floors=4)
    assert m["stats"]["floors"] == 4
    assert m["stats"]["rooms_per_floor"][0] == 25
    assert (m["size"]["w"], m["size"]["d"]) == (48.0, 36.0)
    names = {r["name"] for r in m["floors"][0]["rooms"]}
    assert "Konfrans zalı" in names

def test_dwg_is_explained():
    r = client.post("/api/building/plan", files={"file": ("plan.dwg", b"AC1032....")})
    assert r.status_code == 422 and "DXF" in r.json()["detail"]

def test_telemetry_flags_only_night_outlier():
    m = building.default_model(2, 6, 300, 3.5)
    rows = []
    rng = np.random.default_rng(0)
    for f in m["floors"]:
        for j, r in enumerate(f["rooms"]):
            for day in pd.date_range("2025-03-03", periods=7):
                for h in range(24):
                    k = (1.0 if 8 <= h < 18 and day.day_of_week < 5 else 0.1) + rng.normal(0, 0.02)
                    if r["id"] == "02-03" and not (8 <= h < 18):
                        k += 0.6
                    rows.append((f["index"], j + 1, day.strftime("%Y-%m-%d"), h, k))
    csv = pd.DataFrame(rows, columns=["mərtəbə", "otaq", "tarix", "saat", "kvt_saat"]).to_csv(index=False).encode()
    t = building.analyze_telemetry(csv, "t.csv", m)
    assert t["rooms_matched"] == 12
    assert [rid for rid, r in t["rooms"].items() if r["flag"]] == ["02-03"]

def test_building_api():
    d = client.get("/api/building/default").json()
    assert d["stats"]["rooms"] == 660 and d["source"]["type"] == "norma"
    dxf = client.get("/api/building/sample.dxf").content
    r = client.post("/api/building/plan", files={"file": ("numune.dxf", dxf)}, data={"floors": "3", "floor_height": "3.3"})
    assert r.status_code == 200 and r.json()["stats"]["floors"] == 3
    j = client.post("/api/building/plan", files={"file": ("m.json", json.dumps(r.json()).encode())})
    assert j.status_code == 200 and j.json()["stats"]["rooms"] == r.json()["stats"]["rooms"]
