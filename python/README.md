# scoop-ref

Python loader, lookups and checks for Scoop's shared reference data in `../reference-data`.
Standard library only.

```bash
cd python
pip install -e '.[test]'       # or: export PYTHONPATH=src
python -m scoop_ref validate   # integrity checks
python -m scoop_ref lookup --age-years 34 --sex female
python -m scoop_ref lookup --age-years 28 --sex female --state pregnancy
python -m scoop_ref bundle     # rebuild Sources/Scoop/Resources/scoop-reference.json
python -m scoop_ref legacy     # re-extract the Swift DRI table and diff it
pytest
```

```python
import scoop_ref
ref = scoop_ref.load()
stage = ref.life_stage_for(age_months=34 * 12, sex="female")
ref.target("iron", stage.id)        # RDA 18 mg
ref.upper_limit("iron", stage.id)   # UL 45 mg
ref.daily_value_profile("fda_2016")["iron"]
```

The data directory is found by walking up from the package to `reference-data/`, or from
`$SCOOP_REFERENCE_DATA`.
