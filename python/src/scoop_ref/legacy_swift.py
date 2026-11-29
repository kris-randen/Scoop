"""Extract the hand-typed reference tables from the legacy Swift sources.

This reads ``RequiredIntakes.swift`` (``Intakes.required``) and the ``Profiles.profile`` daily-value
block in ``NutrientProfile.swift`` without compiling Swift, so the legacy numbers can be compared
with the cited tables and reproduced exactly for NQI-legacy.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .data import ReferenceData

KIND_PREFIX = {
    "vitamin": "Nutrient.Micro.Vitamin.",
    "mineral": "Nutrient.Micro.Mineral.",
    "macro": "Nutrient.Macro.",
}
SWIFT_CONSTANTS = {"Constants.DRI.energy": 2000.0}

_LEVEL = re.compile(r"^\s*\.(ai|ui|dv)\s*:\s*GenderIntakes")
_GENDER = re.compile(r"^\s*\.(male|female|pregnant|lactating)\s*:\s*AgeGroupIntakes")
_AGE = re.compile(r"^\s*\.(baby|infant|toddler|child|preteen|teen|adult|middle|old|senior)\s*:\s*NutrientIntakes")
_KIND = re.compile(r"\.(vitamin|mineral|macro)\s*:\s*(?:Vitamin|Mineral|Macro)Intakes")
_PAIR = re.compile(r"\.(\w+)\s*:\s*([0-9]+(?:\.[0-9]+)?|Constants\.DRI\.energy)")


@dataclass(frozen=True)
class LegacyValue:
    level: str  # legacy Level case: "ai" (the only one populated) or "dv"
    gender_and_life_stage: Optional[str]
    age_group: Optional[str]
    kind: str
    swift_case: str
    value: float

    @property
    def swift_symbol(self) -> str:
        return KIND_PREFIX[self.kind] + self.swift_case


def _pairs(text: str):
    for m in _PAIR.finditer(text):
        raw = m.group(2)
        yield m.group(1), SWIFT_CONSTANTS.get(raw, None) if raw in SWIFT_CONSTANTS else float(raw)


def parse_required_intakes(path: Path) -> list[LegacyValue]:
    level = gender = age = kind = None
    out: list[LegacyValue] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("//"):
            continue
        if m := _LEVEL.search(line):
            level = m.group(1)
        if m := _GENDER.search(line):
            gender, age = m.group(1), None
        if m := _AGE.search(line):
            age = m.group(1)
        if m := _KIND.search(line):
            kind = m.group(1)
            line = line[m.end():]
        if kind and age and gender:
            for case, val in _pairs(line):
                if case in ("vitamin", "mineral", "macro"):
                    continue
                out.append(LegacyValue(level or "ai", gender, age, kind, case, val))
    return out


def parse_daily_value_profile(path: Path) -> list[LegacyValue]:
    text = path.read_text(encoding="utf-8")
    start = text.index("public static let profile = NutrientProfile(")
    end = text.index('description: "Daily Value"', start)
    block = text[start:end]
    out: list[LegacyValue] = []
    for m in re.finditer(r"\.(vitamin|mineral|macro)\s*:\s*\w+Intakes\(intakes:\s*\[(.*?)\]\)", block, re.S):
        kind = m.group(1)
        for case, val in _pairs(m.group(2)):
            out.append(LegacyValue("dv", None, None, kind, case, val))
    return out


def symbol_map(ref: ReferenceData) -> dict[str, str]:
    return {n.legacy_swift_symbol: n.id for n in ref.nutrients.values() if n.legacy_swift_symbol}


def compare_required_intakes(ref: ReferenceData, legacy: list[LegacyValue], tol: float = 1e-9):
    """Yield (life_stage_id, nutrient_id, legacy_value, cited_value, cited_kind, finding) rows."""
    sym = symbol_map(ref)
    seen: dict[tuple[str, str], set[float]] = {}
    for lv in legacy:
        nid = sym.get(lv.swift_symbol)
        stage = ref.legacy_life_stage(lv.gender_and_life_stage, lv.age_group).id
        if nid is None:
            yield stage, lv.swift_symbol, lv.value, None, None, "unknown legacy symbol"
            continue
        seen.setdefault((stage, nid), set()).add(lv.value)
    for (stage, nid), vals in sorted(seen.items()):
        t = ref.target(nid, stage)
        for v in sorted(vals):
            if t is None or t.value is None:
                yield stage, nid, v, None, None, "legacy value but no cited RDA/AI"
            elif abs(t.value - v) > tol * max(1.0, abs(v)):
                yield stage, nid, v, t.value, t.kind, "differs"
        if len(vals) > 1:
            yield stage, nid, None, None, None, f"legacy rows for this group disagree: {sorted(vals)}"
    # cited targets with no legacy value
    legacy_keys = set(seen)
    for v in ref.values:
        if v.kind in ("RDA", "AI") and v.value is not None and (v.life_stage_id, v.nutrient_id) not in legacy_keys:
            yield v.life_stage_id, v.nutrient_id, None, v.value, v.kind, "missing in legacy"
