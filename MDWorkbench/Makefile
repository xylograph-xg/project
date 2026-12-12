SHELL := /bin/sh
PY := $(HOME)/venv/MDWorkbench/bin/python
DATA := $(HOME)/process/MDWorkbench
export MPLCONFIGDIR := $(DATA)/matplotlib
export PYTHONDONTWRITEBYTECODE := 1
.PHONY: bootstrap doctor test demo ready
bootstrap:
	@sh scripts/bootstrap.sh
doctor:
	@./mdw doctor
test:
	@mkdir -p "$(DATA)/tests"
	@"$(PY)" -m pytest -q tests -p no:cacheprovider --basetemp=$$(mktemp -d "$(DATA)/tests/check-XXXXXXXX")
demo:
	@./mdw demo
ready: doctor test demo
