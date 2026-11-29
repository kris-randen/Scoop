"""Build a single JSON bundle of the reference data for consumers that prefer one file (e.g. Swift Codable)."""
from __future__ import annotations

import json
from dataclasses import asdict

from .data import ReferenceData

BUNDLE_FORMAT = "scoop-reference-bundle/0.1"


def build_bundle(ref: ReferenceData) -> dict:
    def clean(obj):
        d = asdict(obj)
        for k, v in list(d.items()):
            if isinstance(v, tuple):
                d[k] = list(v)
        return d

    return {
        "format": BUNDLE_FORMAT,
        "schema_version": ref.schema_version,
        "nutrients": [clean(n) for n in ref.nutrients.values()],
        "life_stages": [
            {**clean(s), "legacy_swift": [{"gender_and_life_stage": g, "age_group": a} for g, a in s.legacy_swift]}
            for s in ref.life_stages.values()
        ],
        "sources": [clean(s) for s in ref.sources.values()],
        "reference_values": [clean(v) for v in ref.values],
        "amdr": [clean(a) for a in ref.amdr],
        "daily_value_profiles": [clean(p) for p in ref.daily_value_profiles.values()],
        "daily_values": [clean(v) for v in ref.daily_values],
    }


def bundle_path(ref: ReferenceData):
    """Where the bundle lives: inside the Swift target so SwiftPM ships it as a resource."""
    return ref.data_dir.parent / "Sources" / "Scoop" / "Resources" / "scoop-reference.json"


def bundle_text(ref: ReferenceData) -> str:
    return json.dumps(build_bundle(ref), indent=1, ensure_ascii=False, sort_keys=False) + "\n"
