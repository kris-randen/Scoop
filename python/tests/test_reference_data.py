import json
from pathlib import Path

import pytest

from scoop_ref import load, validate
from scoop_ref.bundle import bundle_text
from scoop_ref.legacy_swift import (compare_required_intakes, parse_daily_value_profile,
                                    parse_required_intakes, symbol_map)

REF = load()
SWIFT = REF.data_dir.parent / "Sources" / "Scoop" / "Models" / "Nutrients"


def test_data_is_valid():
    assert validate(REF) == []


@pytest.mark.parametrize("months,sex,state,expected", [
    (0, "female", "none", "infant_0_6m"),
    (5.9, "male", "none", "infant_0_6m"),
    (6, "male", "none", "infant_7_12m"),
    (47.9, "male", "none", "child_1_3y"),
    (48, "female", "none", "child_4_8y"),
    (14 * 12, "female", "none", "female_14_18y"),
    (70 * 12 + 11, "male", "none", "male_51_70y"),
    (71 * 12, "male", "none", "male_gt70y"),
    (100 * 12, "female", "none", "female_gt70y"),
    (16 * 12, "female", "pregnancy", "pregnancy_14_18y"),
    (35 * 12, "female", "lactation", "lactation_31_50y"),
])
def test_life_stage_for(months, sex, state, expected):
    assert REF.life_stage_for(months, sex, state).id == expected


def test_life_stage_errors():
    with pytest.raises(ValueError):
        REF.life_stage_for(300, "male", "pregnancy")
    with pytest.raises(LookupError):
        REF.life_stage_for(12 * 12, "female", "pregnancy")  # no group below 14 y
    with pytest.raises(LookupError):
        REF.life_stage_for(55 * 12, "female", "pregnancy")  # no group above 50 y


def test_known_values():
    t = REF.target("iron", "female_19_30y")
    assert (t.kind, t.value, t.unit) == ("RDA", 18, "mg")
    assert REF.target("vitamin_k", "male_19_30y").kind == "AI"
    assert REF.target("iron", "infant_0_6m").value == 0.27
    mg = REF.upper_limit("magnesium", "male_31_50y")
    assert (mg.value, mg.basis) == (350, "supplemental_only")
    assert REF.upper_limit("vitamin_k", "male_31_50y").determined is False
    assert REF.upper_limit("phosphorus", "pregnancy_19_30y").value == 3500
    assert REF.get("sodium", "female_31_50y", "CDRR").value == 2300
    assert REF.amdr_for("child_1_3y")["total_fat"].low_pct_energy == 30


def test_every_group_has_a_full_micronutrient_profile():
    micros = [n.id for n in REF.nutrients.values() if n.category in ("vitamin", "mineral")]
    for sid in REF.life_stages:
        for nid in micros:
            assert REF.target(nid, sid) is not None, (nid, sid)
            assert REF.upper_limit(nid, sid) is not None, (nid, sid)


def test_bundle_is_in_sync():
    built = REF.data_dir / "build" / "scoop-reference.json"
    assert built.read_text(encoding="utf-8") == bundle_text(REF), "run: python -m scoop_ref bundle"


def test_bundle_matches_schema():
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((REF.data_dir / "schema" / "bundle.schema.json").read_text())
    jsonschema.validate(json.loads(bundle_text(REF)), schema)


def test_legacy_required_intakes_extract_and_diff_are_stable():
    legacy = parse_required_intakes(SWIFT / "RequiredIntakes.swift")
    assert len(legacy) == 904
    sym = symbol_map(REF)
    assert all(lv.swift_symbol in sym for lv in legacy)
    findings = {(s, n, f) for s, n, _, _, _, f in compare_required_intakes(REF, legacy)}
    assert findings == {
        ("infant_0_6m", "iron", "differs"),
        ("infant_7_12m", "vitamin_c", "differs"),
        ("infant_7_12m", "vitamin_e", "differs"),
        ("infant_7_12m", "vitamin_k", "differs"),
        ("female_gt70y", "vitamin_d", "differs"),
        *{("female_gt70y", n, "missing in legacy") for n in
          ["water", "carbohydrate", "fiber", "linoleic_acid", "alpha_linolenic_acid", "protein"]},
    }


def test_legacy_daily_values_reproduce_swift_exactly():
    swift = parse_daily_value_profile(SWIFT / "NutrientProfile.swift")
    sym = symbol_map(REF)
    dv = REF.daily_value_profile("scoop_legacy_v0")
    assert len(swift) == len(dv)
    for lv in swift:
        nid = sym[lv.swift_symbol]
        expected = lv.value / 1000 if nid == "water" else lv.value  # legacy stored water in grams
        assert dv[nid].value == pytest.approx(expected), nid
