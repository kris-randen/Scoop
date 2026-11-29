"""Live comparison with the original published sources. Needs network; run with `pytest -m live`.

These fetch the sources on every run (no saved copies), so an outage at NCBI or USDA fails the run.
"""
import pytest

from scoop_ref import load
from scoop_ref.sources import FDC_FOODS, fdc_food, nasem_values

pytestmark = pytest.mark.live
REF = load()
UNITS = {n.id: n.unit for n in REF.nutrients.values()}


@pytest.fixture(scope="module")
def nasem():
    vals = nasem_values(UNITS)
    assert len(vals) > 900, f"parsed only {len(vals)} values from the National Academies tables"
    return vals


def test_nasem_tables_match_reference_data(nasem):
    problems = []
    for s in nasem:
        if s.kind in ("RDA", "AI"):
            ours = REF.target(s.nutrient_id, s.life_stage_id)
            if s.value is None:
                if ours is not None:
                    problems.append(f"{s.nutrient_id}/{s.life_stage_id}: source ND, ours {ours.kind} {ours.value}")
                continue
        else:
            ours = REF.get(s.nutrient_id, s.life_stage_id, s.kind)
        if ours is None:
            problems.append(f"{s.nutrient_id}/{s.life_stage_id} {s.kind}: in source ({s.raw!r}) but not in reference-data")
            continue
        if ours.value != s.value and not (ours.value is not None and s.value is not None and abs(ours.value - s.value) < 1e-9):
            problems.append(f"{s.nutrient_id}/{s.life_stage_id} {s.kind}: source {s.value} ({s.raw!r}), ours {ours.value}")
        if s.kind in ("RDA", "AI") and ours.kind != s.kind:
            problems.append(f"{s.nutrient_id}/{s.life_stage_id}: source marks {s.kind} ({s.raw!r}), ours {ours.kind}")
    assert not problems, f"{len(problems)} differences:\n" + "\n".join(problems)


def test_reference_data_is_covered_by_source(nasem):
    """Every RDA/AI/UL/CDRR row we mark as checked must appear in the source tables."""
    seen = {(s.nutrient_id, s.life_stage_id, "TARGET" if s.kind in ("RDA", "AI") else s.kind) for s in nasem}
    missing = [
        f"{v.nutrient_id}/{v.life_stage_id} {v.kind}" for v in REF.values
        if v.status == "checked" and v.value is not None
        and (v.nutrient_id, v.life_stage_id, "TARGET" if v.kind in ("RDA", "AI") else v.kind) not in seen
    ]
    assert not missing, f"{len(missing)} checked values not found in the source:\n" + "\n".join(missing)


@pytest.fixture(scope="module")
def fdc_foods():
    return [fdc_food(d) for d in FDC_FOODS]


def test_fdc_nutrient_ids_and_units(fdc_foods):
    """Our FDC nutrient ids exist in USDA's records, with the unit names we expect."""
    by_id = {}
    for f in fdc_foods:
        for fn in f.get("foodNutrients", []):
            by_id.setdefault(fn["nutrientId"], set()).add((fn.get("nutrientName"), fn.get("unitName")))
    problems, unseen = [], []
    for n in REF.nutrients.values():
        for fid in n.fdc_nutrient_ids:
            if fid not in by_id:
                unseen.append(f"{n.id} ({fid})")
                continue
            units = {u for _, u in by_id[fid]}
            if units != {n.fdc_unit}:
                problems.append(f"{n.id}: FDC {fid} unit {sorted(units)}, expected {n.fdc_unit} (names {sorted(by_id[fid])})")
    print("FDC ids not present in the sampled foods:", ", ".join(unseen) or "none")
    assert not problems, "\n".join(problems)
    assert len(unseen) <= 6, f"too many catalog FDC ids missing from the sample: {unseen}"
