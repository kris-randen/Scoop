"""Load Scoop reference data (the files under ``reference-data/``) into plain Python objects.

The files are the source of truth; this module adds no values of its own. Only the
standard library is used so that the loader runs anywhere.
"""
from __future__ import annotations

import csv
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

ND = None  # "not determinable" in the source tables; kept distinct from "missing" via `determined`.

TARGET_KINDS = ("RDA", "AI")
VALUE_KINDS = ("RDA", "AI", "EAR", "UL", "CDRR")
STATUSES = ("checked", "from_memory", "interpretation", "legacy", "guess")


def default_data_dir() -> Path:
    """Find ``reference-data/``: $SCOOP_REFERENCE_DATA, else the nearest parent directory that has it."""
    env = os.environ.get("SCOOP_REFERENCE_DATA")
    if env:
        return Path(env)
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "reference-data"
        if (candidate / "nutrients.json").exists():
            return candidate
    raise FileNotFoundError("reference-data/ not found; set SCOOP_REFERENCE_DATA")


@dataclass(frozen=True)
class Nutrient:
    id: str
    name: str
    category: str
    unit: str
    fdc_nutrient_ids: tuple[int, ...]
    fdc_unit: Optional[str]  # unit name FDC reports for this nutrient (G, MG, UG, KCAL), per 100 g food
    legacy_swift_symbol: Optional[str]
    legacy_nqi_role: Optional[str]
    notes: str = ""


@dataclass(frozen=True)
class LifeStage:
    id: str
    label: str
    sex: str  # "any" | "male" | "female"
    physiological_state: str  # "none" | "pregnancy" | "lactation"
    age_months_min: int
    age_months_max: Optional[int]
    legacy_swift: tuple[tuple[str, str], ...] = ()

    def contains(self, age_months: float) -> bool:
        if age_months < self.age_months_min:
            return False
        return self.age_months_max is None or age_months < self.age_months_max


@dataclass(frozen=True)
class Source:
    id: str
    citation: str
    year: Optional[int]
    publisher: Optional[str]
    doi: Optional[str]
    notes: str = ""


@dataclass(frozen=True)
class ReferenceValue:
    nutrient_id: str
    life_stage_id: str
    kind: str
    value: Optional[float]  # None when the source says ND
    unit: str
    basis: str
    source_id: str
    status: str
    note: str = ""

    @property
    def determined(self) -> bool:
        return self.value is not None


@dataclass(frozen=True)
class AMDR:
    nutrient_id: str
    life_stage_id: str
    low_pct_energy: float
    high_pct_energy: float
    source_id: str
    status: str
    note: str = ""


@dataclass(frozen=True)
class DailyValue:
    profile_id: str
    nutrient_id: str
    value: float
    unit: str
    source_id: str
    status: str
    note: str = ""


@dataclass(frozen=True)
class DailyValueProfile:
    id: str
    label: str
    energy_basis_kcal: float
    applies_to: str
    source_id: str
    file: str
    notes: str = ""


def _num(s: str) -> Optional[float]:
    s = s.strip()
    if s in ("", "ND"):
        return None
    return float(s)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@dataclass
class ReferenceData:
    data_dir: Path
    schema_version: str
    nutrients: dict[str, Nutrient]
    life_stages: dict[str, LifeStage]
    sources: dict[str, Source]
    values: list[ReferenceValue]
    amdr: list[AMDR]
    daily_value_profiles: dict[str, DailyValueProfile]
    daily_values: list[DailyValue]
    _index: dict[tuple[str, str, str], ReferenceValue] = field(default_factory=dict, repr=False)

    # ---------------------------------------------------------------- loading
    @classmethod
    def load(cls, data_dir: Optional[os.PathLike] = None) -> "ReferenceData":
        d = Path(data_dir) if data_dir else default_data_dir()
        nj = json.loads((d / "nutrients.json").read_text(encoding="utf-8"))
        nutrients = {
            n["id"]: Nutrient(
                id=n["id"], name=n["name"], category=n["category"], unit=n["unit"],
                fdc_nutrient_ids=tuple(n.get("fdc_nutrient_ids", [])),
                fdc_unit=n.get("fdc_unit"),
                legacy_swift_symbol=(n.get("legacy") or {}).get("swift_symbol"),
                legacy_nqi_role=(n.get("legacy") or {}).get("nqi_role"),
                notes=n.get("notes", ""),
            )
            for n in nj["nutrients"]
        }
        lj = json.loads((d / "life_stages.json").read_text(encoding="utf-8"))
        stages = {
            s["id"]: LifeStage(
                id=s["id"], label=s["label"], sex=s["sex"], physiological_state=s["physiological_state"],
                age_months_min=s["age_months_min"], age_months_max=s["age_months_max"],
                legacy_swift=tuple((x["gender_and_life_stage"], x["age_group"]) for x in s.get("legacy_swift", [])),
            )
            for s in lj["life_stages"]
        }
        sj = json.loads((d / "sources.json").read_text(encoding="utf-8"))
        sources = {s["id"]: Source(**s) for s in sj["sources"]}

        values: list[ReferenceValue] = []
        for path in sorted((d / "dri").glob("*_values.csv")):
            for r in _read_csv(path):
                values.append(ReferenceValue(
                    nutrient_id=r["nutrient_id"], life_stage_id=r["life_stage_id"], kind=r["kind"],
                    value=_num(r["value"]), unit=r["unit"], basis=r["basis"], source_id=r["source_id"],
                    status=r["status"], note=r.get("note", ""),
                ))
        amdr: list[AMDR] = []
        for path in sorted((d / "dri").glob("*_amdr.csv")):
            for r in _read_csv(path):
                amdr.append(AMDR(
                    nutrient_id=r["nutrient_id"], life_stage_id=r["life_stage_id"],
                    low_pct_energy=float(r["low_pct_energy"]), high_pct_energy=float(r["high_pct_energy"]),
                    source_id=r["source_id"], status=r["status"], note=r.get("note", ""),
                ))
        dj = json.loads((d / "daily_values" / "profiles.json").read_text(encoding="utf-8"))
        profiles = {p["id"]: DailyValueProfile(**p) for p in dj["profiles"]}
        dvs: list[DailyValue] = []
        for p in profiles.values():
            for r in _read_csv(d / "daily_values" / p.file):
                dvs.append(DailyValue(
                    profile_id=p.id, nutrient_id=r["nutrient_id"], value=float(r["value"]), unit=r["unit"],
                    source_id=r["source_id"], status=r["status"], note=r.get("note", ""),
                ))
        rd = cls(d, nj.get("schema_version", "0"), nutrients, stages, sources, values, amdr, profiles, dvs)
        rd._index = {(v.nutrient_id, v.life_stage_id, v.kind): v for v in values}
        return rd

    # ---------------------------------------------------------------- lookups
    def life_stage_for(self, age_months: float, sex: str, physiological_state: str = "none") -> LifeStage:
        """Return the DRI life-stage group for a person.

        ``sex`` is "male" or "female". Infants and children 1-8 y share a group regardless of sex.
        Pregnancy and lactation groups exist only from 14 y (168 months).
        """
        if physiological_state != "none" and sex != "female":
            raise ValueError("pregnancy/lactation groups are defined for sex='female' only")
        matches = [
            s for s in self.life_stages.values()
            if s.physiological_state == physiological_state
            and s.sex in ("any", sex)
            and s.contains(age_months)
        ]
        if len(matches) != 1:
            raise LookupError(f"no unique life stage for age_months={age_months}, sex={sex}, state={physiological_state}: {[m.id for m in matches]}")
        return matches[0]

    def get(self, nutrient_id: str, life_stage_id: str, kind: str) -> Optional[ReferenceValue]:
        return self._index.get((nutrient_id, life_stage_id, kind))

    def target(self, nutrient_id: str, life_stage_id: str) -> Optional[ReferenceValue]:
        """The intake target for a group: the RDA if one exists, else the AI."""
        for k in TARGET_KINDS:
            v = self.get(nutrient_id, life_stage_id, k)
            if v is not None:
                return v
        return None

    def upper_limit(self, nutrient_id: str, life_stage_id: str) -> Optional[ReferenceValue]:
        return self.get(nutrient_id, life_stage_id, "UL")

    def profile_for(self, life_stage_id: str) -> dict[str, dict[str, Optional[ReferenceValue]]]:
        """All reference values for one life stage, keyed by nutrient then by 'target'/'UL'/'CDRR'."""
        out: dict[str, dict[str, Optional[ReferenceValue]]] = {}
        for nid in self.nutrients:
            entry = {
                "target": self.target(nid, life_stage_id),
                "UL": self.upper_limit(nid, life_stage_id),
                "CDRR": self.get(nid, life_stage_id, "CDRR"),
            }
            if any(entry.values()):
                out[nid] = entry
        return out

    def amdr_for(self, life_stage_id: str) -> dict[str, AMDR]:
        return {a.nutrient_id: a for a in self.amdr if a.life_stage_id == life_stage_id}

    def daily_value_profile(self, profile_id: str) -> dict[str, DailyValue]:
        """Daily values of one profile (e.g. 'fda_2016', 'scoop_legacy_v0'), keyed by nutrient id."""
        return {v.nutrient_id: v for v in self.daily_values if v.profile_id == profile_id}

    def legacy_life_stage(self, gender_and_life_stage: str, age_group: str) -> LifeStage:
        """Map a legacy Swift (Demography.GenderAndLifeStage, Demography.AgeGroup) pair to a life stage."""
        for s in self.life_stages.values():
            if (gender_and_life_stage, age_group) in s.legacy_swift:
                return s
        raise LookupError(f"no life stage for legacy ({gender_and_life_stage}, {age_group})")
