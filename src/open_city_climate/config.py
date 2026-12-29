"""Configuration loading and filesystem layout."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

# Repo root = two levels above this file (src/open_city_climate/config.py).
ROOT = Path(__file__).resolve().parents[2]

CONFIG_DIR = ROOT / "config"
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
DOCS_DIR = ROOT / "docs"


@dataclass(frozen=True)
class City:
    id: str
    name: str
    name_zh: str
    country_iso3: str
    latitude: float
    longitude: float
    timezone: str
    is_capital: bool = False
    notes: str = ""


@dataclass(frozen=True)
class Indicator:
    id: str
    name: str
    label: str
    unit: str
    plausible_range: tuple[float, float]
    notes: str = ""


@dataclass(frozen=True)
class Config:
    cities: list[City]
    indicators: list[Indicator]
    year_range: tuple[int, int]
    wb_endpoint: str
    wb_year_range: tuple[int, int]
    raw_dir: Path = field(default=RAW_DIR)
    processed_dir: Path = field(default=PROCESSED_DIR)
    docs_dir: Path = field(default=DOCS_DIR)

    @property
    def countries(self) -> list[str]:
        """Sorted unique ISO3 codes covered by the city list."""
        return sorted({c.country_iso3 for c in self.cities})


def _read_yaml(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def load_config() -> Config:
    cities_doc = _read_yaml(CONFIG_DIR / "cities.yaml")
    ind_doc = _read_yaml(CONFIG_DIR / "indicators.yaml")

    cities = [City(**c) for c in cities_doc["cities"]]

    ids = [c.id for c in cities]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise ValueError(f"duplicate city ids in cities.yaml: {sorted(dupes)}")

    indicators = [
        Indicator(
            id=i["id"],
            name=i["name"],
            label=i["label"],
            unit=i["unit"],
            plausible_range=(float(i["plausible_range"][0]), float(i["plausible_range"][1])),
            notes=i.get("notes", ""),
        )
        for i in ind_doc["indicators"]
    ]

    wb_year = ind_doc.get("year_range", [2015, 2025])

    return Config(
        cities=cities,
        indicators=indicators,
        year_range=(int(cities_doc["meta"]["year_range"][0]), int(cities_doc["meta"]["year_range"][1])),
        wb_endpoint=ind_doc["source"]["endpoint"].rstrip("/"),
        wb_year_range=(int(wb_year[0]), int(wb_year[1])),
    )
