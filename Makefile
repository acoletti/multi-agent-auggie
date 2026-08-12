PYTHON ?= python3
RUFF ?= ruff

.PHONY: test test-hooks test-contracts lint lint-fix install

test: test-hooks test-contracts

test-hooks:
	@$(PYTHON) scripts/hooks/test_failure_tracker_contract.py
	@$(PYTHON) scripts/hooks/test_session_shepherd_contract.py

# Markdown-wiring contract tests — not the cr_eval_*/smoke_test_target eval
# fixtures (those are seeded-defect trial targets for /code-review-augment's
# own eval harness, not project-health checks; run those separately if you're
# scoring a trial run).
test-contracts:
	@$(PYTHON) -m unittest tests.test_standards_gate_contract -v

# §-enforcement via Ruff (see pyproject.toml for the rule -> § mapping).
# Skips with a notice rather than failing when ruff is not installed, so
# `make test` stays runnable on a machine without the dev group.
lint:
	@if command -v $(RUFF) >/dev/null 2>&1; then \
		$(RUFF) check .; \
	else \
		echo "ruff not installed — skipping lint (pip install ruff)"; \
	fi

lint-fix:
	@$(RUFF) check --fix .; $(RUFF) format .

install: test
	@./scripts/install.sh
