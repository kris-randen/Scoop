"""scoop_ref: Scoop's shared nutrition reference data (nutrients, DRI tables, daily values) for Python."""
from .data import AMDR, DailyValue, LifeStage, Nutrient, ReferenceData, ReferenceValue, Source, default_data_dir
from .validate import validate

__all__ = ["AMDR", "DailyValue", "LifeStage", "Nutrient", "ReferenceData", "ReferenceValue", "Source",
           "default_data_dir", "validate", "load"]
__version__ = "0.1.0"


def load(data_dir=None) -> ReferenceData:
    return ReferenceData.load(data_dir)
