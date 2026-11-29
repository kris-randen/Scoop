"""Command line: python -m scoop_ref {validate,bundle,legacy,lookup}."""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from . import load, validate
from .bundle import bundle_text
from .legacy_swift import compare_required_intakes, parse_required_intakes, symbol_map


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="scoop-ref")
    p.add_argument("--data-dir", default=None)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate")
    b = sub.add_parser("bundle"); b.add_argument("--out", default=None)
    lg = sub.add_parser("legacy", help="extract the legacy Swift DRI table and compare it with the cited table")
    lg.add_argument("--swift-root", default=None)
    lk = sub.add_parser("lookup"); lk.add_argument("--age-years", type=float, required=True)
    lk.add_argument("--sex", choices=["male", "female"], required=True)
    lk.add_argument("--state", choices=["none", "pregnancy", "lactation"], default="none")
    a = p.parse_args(argv)
    ref = load(a.data_dir)

    if a.cmd == "validate":
        errs = validate(ref)
        for e in errs:
            print(e)
        print(f"{len(ref.values)} values, {len(ref.amdr)} AMDR rows, {len(ref.daily_values)} DVs: "
              f"{'OK' if not errs else str(len(errs)) + ' problems'}")
        return 1 if errs else 0

    if a.cmd == "bundle":
        out = Path(a.out) if a.out else ref.data_dir / "build" / "scoop-reference.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(bundle_text(ref), encoding="utf-8")
        print(f"wrote {out}")
        return 0

    if a.cmd == "legacy":
        root = Path(a.swift_root) if a.swift_root else ref.data_dir.parent / "Sources" / "Scoop" / "Models" / "Nutrients"
        legacy = parse_required_intakes(root / "RequiredIntakes.swift")
        sym = symbol_map(ref)
        out_csv = ref.data_dir / "legacy" / "swift_required_intakes_v0.csv"
        with out_csv.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["legacy_level", "gender_and_life_stage", "age_group", "swift_symbol", "nutrient_id",
                        "life_stage_id", "value", "unit"])
            for lv in legacy:
                nid = sym.get(lv.swift_symbol, "")
                st = ref.legacy_life_stage(lv.gender_and_life_stage, lv.age_group).id
                w.writerow([lv.level, lv.gender_and_life_stage, lv.age_group, lv.swift_symbol, nid, st,
                            "%g" % lv.value, ref.nutrients[nid].unit if nid else ""])
        rows = list(compare_required_intakes(ref, legacy))
        out_csv2 = ref.data_dir / "legacy" / "swift_vs_cited.csv"
        with out_csv2.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["life_stage_id", "nutrient_id", "legacy_value", "cited_value", "cited_kind", "finding"])
            for r in sorted(rows, key=lambda r: (r[5], r[1], r[0])):
                w.writerow(["" if x is None else ("%g" % x if isinstance(x, float) else x) for x in r])
        print(f"{len(legacy)} legacy values; {len(rows)} findings -> {out_csv2}")
        return 0

    if a.cmd == "lookup":
        st = ref.life_stage_for(a.age_years * 12, a.sex, a.state)
        print(f"{st.id} ({st.label})")
        for nid, e in ref.profile_for(st.id).items():
            n = ref.nutrients[nid]
            t, ul, cd = e["target"], e["UL"], e["CDRR"]
            fmt = lambda v: "-" if v is None else ("ND" if v.value is None else f"{v.value:g}")
            print(f"  {n.name:<36} {(t.kind if t else ''):<4}{fmt(t):>8} {n.unit:<4}  UL {fmt(ul):>7}"
                  + (f"  CDRR {fmt(cd)}" if cd else ""))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
