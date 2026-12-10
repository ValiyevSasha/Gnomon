import argparse
import engine

p = argparse.ArgumentParser(description="Gnomon — israf tapıntıları")
p.add_argument("dataset")
p.add_argument("-o", "--out", default="tapintilar.xlsx")
p.add_argument("--csv", default="tapintilar.csv")
p.add_argument("--sens", type=float, default=2.0)
p.add_argument("--tariff", type=float, default=engine.DEFAULT_TARIFF)
a = p.parse_args()
df, audit = engine.load_dataset(a.dataset)
res = engine.analyze(df, audit, sensitivity=a.sens)
open(a.out, "wb").write(engine.to_excel_bytes(res, a.tariff))
t = engine.findings_table(engine.export_findings(res.findings))
t.to_csv(a.csv, index=False, encoding="utf-8-sig")
print(t[["№", "Başlanğıc tarixi", "Son tarix", "Günün hissəsi", "Artıq istehlak, kVt·saat"]].to_string(index=False))
print(f"\nCəmi artıq: {t['Artıq istehlak, kVt·saat'].sum():,} kVt·saat → {a.out}, {a.csv}")
