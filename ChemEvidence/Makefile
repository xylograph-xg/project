VENV ?= $(HOME)/venv/ChemEvidence
PY = "$(VENV)/bin/python"
export PYTHONDONTWRITEBYTECODE = 1
.PHONY: bootstrap doctor test demo ready
bootstrap:
	@test -x "$(VENV)/bin/python" || python3 -m venv "$(VENV)"
	@$(PY) -m pip install -r requirements.txt
doctor:
	@$(PY) -m chemevidence doctor
test:
	@$(PY) -m unittest discover -s tests -v
demo:
	@$(PY) scripts/demo.py
ready: doctor test demo

.PHONY: source-check platform-check
source-check: demo
	@$(PY) scripts/check_sources.py
platform-check: demo
	@$(PY) scripts/check_platforms.py

.PHONY: seed-library
seed-library:
	@$(PY) scripts/demo.py --seed-library
