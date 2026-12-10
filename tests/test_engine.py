from pathlib import Path
import engine, ai_explain

DATA = Path(__file__).parent.parent / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"

def test_pipeline_runs_and_is_grounded():
    df, audit = engine.load_dataset(DATA)
    assert audit["analizə daxil sətir"] == 8760 and audit["çatışmayan saat"] == 0
    res = engine.analyze(df, audit)
    assert 0 < len(res.findings) <= 25
    t = engine.findings_table(res.findings)
    assert list(t.columns) == ["№", "Başlanğıc tarixi", "Son tarix", "Günün hissəsi",
                               "Artıq istehlak, kVt·saat", "Ehtimal olunan səbəb", "Sübut (qısa)"]
    assert set(t["Günün hissəsi"]) <= set(engine.PART_ORDER)
    assert any(f.part == "iş saatları" and f.start <= "2025-07-10" <= f.end for f in res.findings)
    assert all(0 < f.excess_kwh < f.actual_kwh and f.evidence for f in res.findings)
    facts = ai_explain.facts_payload(res.findings, audit, engine.savings_table(res.findings, engine.DEFAULT_TARIFF))
    assert ai_explain.grounding_check(ai_explain.template_summary(facts), facts) == []
    assert ai_explain.grounding_check("Artıq 987654 kVt·saat", facts) == [987654.0]
