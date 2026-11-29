"""Integrity checks for reference-data. Returns a list of problems; empty means valid."""
from __future__ import annotations

from collections import Counter, defaultdict

from .data import STATUSES, VALUE_KINDS, ReferenceData

UNITS = {"g", "mg", "ug", "L", "kcal"}
BASES = {"total", "preformed_vitamin_a", "supplemental_alpha_tocopherol", "synthetic",
         "synthetic_folic_acid", "supplemental_only"}


def validate(ref: ReferenceData) -> list[str]:
    errs: list[str] = []
    N, S, SRC = ref.nutrients, ref.life_stages, ref.sources

    for n in N.values():
        if n.unit not in UNITS:
            errs.append(f"nutrient {n.id}: unknown unit {n.unit}")

    # life stages: no overlap and no gap within each (sex, state) partition from its first stage
    parts = defaultdict(list)
    for s in S.values():
        if s.sex not in ("any", "male", "female"):
            errs.append(f"life stage {s.id}: bad sex {s.sex}")
        parts[s.physiological_state].append(s)
    for sex in ("male", "female"):
        for state, stages in parts.items():
            if state != "none" and sex == "male":
                continue
            seq = sorted((s for s in stages if s.sex in ("any", sex)), key=lambda s: s.age_months_min)
            for a, b in zip(seq, seq[1:]):
                if a.age_months_max != b.age_months_min:
                    errs.append(f"life stages {a.id} -> {b.id}: gap or overlap for sex={sex}, state={state}")
            if seq and seq[-1].age_months_max is not None and state == "none":
                errs.append(f"life stages for sex={sex}: last group {seq[-1].id} has an upper bound")

    seen = Counter()
    for v in ref.values:
        key = (v.nutrient_id, v.life_stage_id, v.kind)
        seen[key] += 1
        if v.nutrient_id not in N:
            errs.append(f"value {key}: unknown nutrient"); continue
        if v.life_stage_id not in S:
            errs.append(f"value {key}: unknown life stage")
        if v.source_id not in SRC:
            errs.append(f"value {key}: unknown source {v.source_id}")
        if v.kind not in VALUE_KINDS:
            errs.append(f"value {key}: unknown kind")
        if v.status not in STATUSES:
            errs.append(f"value {key}: unknown status {v.status}")
        if v.basis not in BASES:
            errs.append(f"value {key}: unknown basis {v.basis}")
        if v.unit != N[v.nutrient_id].unit:
            errs.append(f"value {key}: unit {v.unit} != nutrient unit {N[v.nutrient_id].unit}")
        if v.value is not None and v.value < 0:
            errs.append(f"value {key}: negative")
    errs += [f"duplicate value {k}" for k, c in seen.items() if c > 1]

    for nid in N:
        for sid in S:
            if ref.get(nid, sid, "RDA") and ref.get(nid, sid, "AI"):
                errs.append(f"{nid}/{sid}: both RDA and AI")
            t, ul = ref.target(nid, sid), ref.upper_limit(nid, sid)
            # A UL on total intake below the target would be a transcription error. ULs on a
            # subset of intake (supplements, preformed forms) can legitimately be lower.
            if t and ul and t.value is not None and ul.value is not None and ul.basis == "total" and ul.value < t.value:
                errs.append(f"{nid}/{sid}: UL {ul.value} < target {t.value}")

    for a in ref.amdr:
        if a.nutrient_id not in N or a.life_stage_id not in S:
            errs.append(f"AMDR {a.nutrient_id}/{a.life_stage_id}: unknown id")
        if not 0 <= a.low_pct_energy < a.high_pct_energy <= 100:
            errs.append(f"AMDR {a.nutrient_id}/{a.life_stage_id}: bad range")

    for p in ref.daily_value_profiles.values():
        if p.source_id not in SRC:
            errs.append(f"DV profile {p.id}: unknown source")
    for dv in ref.daily_values:
        if dv.nutrient_id not in N:
            errs.append(f"DV {dv.profile_id}/{dv.nutrient_id}: unknown nutrient"); continue
        if dv.unit != N[dv.nutrient_id].unit:
            errs.append(f"DV {dv.profile_id}/{dv.nutrient_id}: unit {dv.unit} != {N[dv.nutrient_id].unit}")
        if dv.status not in STATUSES:
            errs.append(f"DV {dv.profile_id}/{dv.nutrient_id}: unknown status")
    return errs
