# Basic commands of the project. Run `make help` to list them.
# Adapted from credit-risk-mlops (commit 78df326), Makefile: only the targets of step 1.1.
# Every command uses the versions pinned in uv.lock (--frozen: never re-resolve silently).

.DEFAULT_GOAL := help
SHELL := /bin/bash
UV := uv run --frozen

.PHONY: help install lint format test check clean audit

help: ## List the available commands
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-10s %s\n", $$1, $$2}'

install: ## Create the environment from uv.lock, install the git hooks and create .env if missing
	uv sync --frozen --all-groups
	$(UV) pre-commit install
	@if [ ! -f .env ]; then cp .env.example .env; echo "Created .env from .env.example (fill in your tokens)"; fi

lint: ## Check style, formatting, types and that uv.lock matches pyproject.toml
	uv lock --check
	$(UV) ruff check .
	$(UV) ruff format --check .
	$(UV) mypy

format: ## Fix what can be fixed automatically (lint fixes and formatting)
	$(UV) ruff check --fix .
	$(UV) ruff format .

test: ## Run the tests with branch coverage
	$(UV) pytest --cov --cov-report=term-missing

check: lint test ## Everything a pull request must pass, in one command

clean: ## Remove caches and build outputs
	rm -rf .mypy_cache .ruff_cache .pytest_cache .coverage .coverage.* coverage.xml htmlcov build dist
	find . -type d -name __pycache__ -prune -exec rm -rf {} +

# PyPI knows torch as 2.15.0, not 2.15.0+cpu (the label of PyTorch's own index): the label is
# removed so torch is audited too; advisories are per version, the same for both (E-008).
audit: ## Check every locked dependency (all groups) against known vulnerabilities
	uv export --frozen --all-groups --no-emit-project --format requirements-txt | sed -E 's/^(torch==[^+ ;]+)\+cpu/\1/' > .audit-requirements.txt
	$(UV) pip-audit --strict --disable-pip --require-hashes -r .audit-requirements.txt; status=$$?; rm -f .audit-requirements.txt; exit $$status
