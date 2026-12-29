PY ?= python
PYTHONPATH_ENV = PYTHONPATH=src

.PHONY: help install build test lint clean check

help:
	@echo "open-city-climate"
	@echo ""
	@echo "  make install   install runtime + dev dependencies"
	@echo "  make build     fetch, clean, merge, validate and write outputs"
	@echo "  make test      run the offline unit test suite"
	@echo "  make check     build then test"
	@echo "  make clean     remove generated data and reports"

install:
	$(PY) -m pip install -r requirements.txt

build:
	$(PYTHONPATH_ENV) $(PY) -m open_city_climate.cli

test:
	$(PYTHONPATH_ENV) $(PY) -m pytest

check: build test

clean:
	rm -rf data/raw/open_meteo data/raw/world_bank data/raw/world_bank_meta
	rm -f data/processed/*.csv
	rm -f docs/DATA_DICTIONARY.md docs/QUALITY_REPORT.md
	@echo "removed generated data and reports (manifest.json kept)"
