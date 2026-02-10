.PHONY: install dev test lint init import train daemon

VENV := .venv
PYTHON := $(VENV)/bin/python
PIP := $(VENV)/bin/pip
CLI := $(VENV)/bin/life-predictor

venv:
	/usr/local/bin/python3.12 -m venv $(VENV)

install: venv
	$(PIP) install -e .

dev: venv
	$(PIP) install -e ".[dev]"

test:
	$(VENV)/bin/pytest -v

lint:
	$(VENV)/bin/ruff check src/ tests/

init:
	$(CLI) init

import:
	$(CLI) import imessage

train:
	$(CLI) train

daemon:
	$(CLI) daemon run

create-test-db:
	$(PYTHON) scripts/create_test_db.py
