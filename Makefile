# Every target is implemented in scripts/tasks.py; this file only forwards.
# Without make, run the same thing as: python scripts/tasks.py <target>

ifeq ($(OS),Windows_NT)
PYTHON ?= python
else
PYTHON ?= python3
endif

TARGETS := quick setup fmt lint type test cov audit docs docs-site sync-spec build smoke check benchmark

.PHONY: $(TARGETS)
.DEFAULT_GOAL := quick

$(TARGETS):
	$(PYTHON) scripts/tasks.py $@
