# Scoop reference data (v0.1, draft)

Language-neutral nutrition reference data for Scoop: the nutrient catalog, the Dietary Reference
Intake (DRI) tables by sex, life stage and age, and daily-value profiles, each value carrying its
source and a verification status. The Swift app and the Python research package (`../python`)
are meant to read the same files instead of hard-coding numbers.

## Layout

| Path | What it holds | Format |
|---|---|---|
| `nutrients.json` | Nutrient catalog: stable id, name, category, canonical unit, USDA FDC nutrient ids, legacy Swift symbol and legacy NQI role | JSON |
| `life_stages.json` | DRI life-stage groups as half-open age intervals in months, by sex and physiological state, with the legacy Swift `(GenderAndLifeStage, AgeGroup)` pairs that map to each | JSON |
| `sources.json` | Citations (report, year, publisher, DOI) referenced by every value | JSON |
| `dri/nasem_dri_values.csv` | One row per nutrient x life stage x kind (RDA, AI, UL, CDRR) | CSV |
| `dri/nasem_amdr.csv` | Acceptable Macronutrient Distribution Ranges, % of energy | CSV |
| `daily_values/profiles.json` + `*.csv` | Daily-value profiles: FDA 2016 DVs, and the exact legacy Scoop DV profile | JSON + CSV |
| `legacy/swift_required_intakes_v0.csv` | The hand-typed Swift DRI table, extracted mechanically | CSV (generated) |
| `legacy/swift_vs_cited.csv` | Where the Swift table differs from the cited tables | CSV (generated) |
| `../Sources/Scoop/Resources/scoop-reference.json` | Everything above in one file, loaded by the Swift package | JSON (generated) |
| `legacy/swift_source_c450488/` | Frozen copies of the Swift files that held the old hand-typed values | Swift (not compiled) |
| `schema/bundle.schema.json` | JSON Schema for the bundle | JSON Schema |

CSV and JSON are the source of truth. Edit them, then run `python -m scoop_ref validate` and
`python -m scoop_ref bundle` from `../python` (with `PYTHONPATH=src` or after `pip install -e ../python`).
The bundle is written to `Sources/Scoop/Resources/scoop-reference.json`, where the Swift package loads it
(`ReferenceData.shared`, `Intakes.required`, `Profiles.profile`). A test fails if it is out of date.

## Automatic checks against the original sources

`.github/workflows/ci.yml` runs on every push, with no saved copies of the sources:

- `pytest -m live` downloads the National Academies tables from NCBI (RDA/AI for vitamins, elements,
  water and macronutrients; ULs; sodium CDRR) and compares every value and RDA-vs-AI label with
  `dri/nasem_dri_values.csv`. It also downloads USDA FoodData Central records and checks that our
  FDC nutrient ids exist with the unit names we expect.
- The Swift tests check that `Intakes.required` and `Profiles.profile` read the data correctly, and
  `FDCLiveTests` downloads FDC records and checks that Scoop's parser gives the same amounts USDA
  publishes, after unit conversion.

If NCBI or USDA is down, the run fails. The USDA calls use the `FDC_API_KEY` repository secret.

## Value rows (`dri/*_values.csv`)

| Column | Meaning |
|---|---|
| `nutrient_id` | id from `nutrients.json` |
| `life_stage_id` | id from `life_stages.json` |
| `kind` | `RDA`, `AI`, `UL`, `CDRR` (sodium only), `EAR` (reserved, not yet populated) |
| `value` | number in the nutrient's canonical unit, or `ND` when the source says "not determinable" (kept distinct from a missing row) |
| `unit` | must equal the nutrient's canonical unit; source values in other units are converted and the conversion is noted |
| `basis` | which intake the value applies to: `total`, or for ULs `preformed_vitamin_a`, `supplemental_alpha_tocopherol`, `synthetic` (niacin), `synthetic_folic_acid`, `supplemental_only` (magnesium) |
| `source_id` | the report that established the value, from `sources.json` |
| `status` | `checked` (matched against a published table), `from_memory` (typed in, not yet checked), `interpretation` (a judgement call where the source is silent), `legacy`, `guess` |
| `note` | source footnotes and conversions |

The intake target for a group is its RDA if one exists, else its AI. RDA and AI are never both set.

## Status of the numbers

- **Checked (1,292 rows):** every vitamin and mineral RDA/AI and UL for all 22 life-stage groups, and
  the sodium CDRR for children and non-pregnant adults, matched against the National Academies summary tables (Appendix J of the 2019
  Sodium and Potassium report, [NCBI NBK545442](https://www.ncbi.nlm.nih.gov/books/NBK545442/)),
  fetched 29 Nov 2026. Health Canada's tables were also read as a second source.
- **From memory, not yet checked (132 rows + 100 AMDR rows + FDA DVs):** water, carbohydrate,
  fiber, fat, linoleic acid, alpha-linolenic acid and protein; the AMDRs; the FDA 2016 Daily Values.
  These are the standard published numbers as I recall them, but nobody has compared them with
  the source yet.
- **Interpretation:** the AMDR table has no pregnancy or lactation rows; the 4-18 y band is applied
  to pregnant and lactating teens (14-18 y). The sodium CDRR table has no pregnancy or lactation rows
  either; the adult 2,300 mg is applied.
- **Legacy:** the Scoop legacy DV profile is copied exactly from Swift so NQI-legacy can be
  reproduced. It is a mix of FDA DVs, adult male DRIs and values with no recorded source (sugar 20 g,
  saturated fat 13 g, trans fat 2 g, EPA 0.5 g, DHA 0.5 g); see the notes column.
- **Sources:** citation text and DOIs in `sources.json` are from memory and should be checked.

## What changed versus the Swift code

| Legacy Swift | Behaviour today | Here | Compatibility |
|---|---|---|---|
| `Intakes.required` (`RequiredIntakes.swift`) | Never read by any code | `dri/nasem_dri_values.csv`, kinds RDA/AI per source | Extracted 1:1 into `legacy/`; 5 values wrong and 6 missing, listed below |
| `Level.ai` | Only level populated, but holds a mix of RDAs and AIs | Each value carries its real kind | Legacy "ai" maps to "target" (RDA if any, else AI) |
| `Level.ui` | Declared, empty (presumably UL) | `UL` rows with `basis`, plus explicit `ND` | New data |
| `Level.dv` | Declared, empty; DVs live in `Profiles.profile` | `daily_values/scoop_legacy_v0.csv` (exact) and `fda_2016.csv` | Legacy DV reproduced exactly (test) |
| `Demography.AgeGroup` (baby ... senior) | 10 bands | 10 bands with the same names mapped in `life_stages.json` | `AgeGroup.calculate` boundaries are one month early at each step (e.g. a 3-year-old becomes `child`); this data uses the source's convention |
| `GenderAndLifeStage` | male/female/pregnant/lactating | `sex` + `physiological_state` | 1:1 mapping |
| Nutrient enums | 14 macros, 17 vitamin cases (incl. IU variants), 15 minerals | 43 nutrients with snake_case ids and FDC ids | `legacy.swift_symbol` on every nutrient |
| `Nutrient.required` / `restricted` | Drives the NQI +1 / -29 weights | `legacy.nqi_role` on each nutrient | `total_fat` is in both lists in Swift; flagged as `required_and_restricted` |
| Water | 3.7 (litres) in the DRI table, 3700 (grams) in the DV, unit declared as grams | Canonical unit L | Legacy DV converted to 3.7 L (test) |
| `aLinoleicAcid`, "Omega-6 a-LA" | ALA labelled omega-6 | `alpha_linolenic_acid`, n-3 | Name fix only |

Errors found in the legacy DRI table (from `legacy/swift_vs_cited.csv`):

| Group | Nutrient | Swift | Cited |
|---|---|---|---|
| Infants 0-6 mo | Iron | 30 mg | 0.27 mg (AI) |
| Infants 7-12 mo | Vitamin C | 40 mg | 50 mg (AI) |
| Infants 7-12 mo | Vitamin E | 4 mg | 5 mg (AI) |
| Infants 7-12 mo | Vitamin K | 2 ug | 2.5 ug (AI) |
| Females >70 y | Vitamin D | 15 ug | 20 ug (RDA) |
| Females >70 y | Water, carbohydrate, fiber, linoleic acid, ALA, protein | missing | 2.7 L, 130 g, 21 g, 11 g, 1.1 g, 46 g |

## Not in v0

- EARs (needed for probability-of-adequacy and for a principled NMR), EER equations, the
  vegetarian iron multiplier, amino acids, and the trace elements without RDAs/AIs (arsenic, boron,
  nickel, silicon, vanadium, sulfate).
- Unit conversion between FDC food units and DRI units (e.g. FDC copper in mg vs DRI ug; folate
  total vs DFE; niacin vs niacin equivalents). The catalog notes these but does not convert yet.
- The live check does not yet cover the AMDR table or the FDA Daily Values (eCFR).
