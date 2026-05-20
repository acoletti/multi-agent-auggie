PYTHON ?= python3

.PHONY: test test-hooks install

test: test-hooks

test-hooks:
	@$(PYTHON) scripts/hooks/test_failure_tracker_contract.py
	@$(PYTHON) scripts/hooks/test_session_shepherd_contract.py

install: test-hooks
	@./scripts/install.sh
