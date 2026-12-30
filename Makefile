# Basic commands of the project. Run `make help` to list them.
# Adapted from credit-risk-mlops (commit 78df326), Makefile: only the targets of step 1.1.
# Every command uses the versions pinned in uv.lock (--frozen: never re-resolve silently).

.DEFAULT_GOAL := help
SHELL := /bin/bash
# The keys of `.env`, if there is one, reach every command; a variable already set in the shell
# wins (E-107).
UV := uv run --frozen $(if $(wildcard .env),--env-file .env)
# D-093: processes that share the tests of `make test`.
TEST_WORKERS ?= 4

# D-049: share of the changed lines that tests must cover (test T-125 pins it).
NEW_CODE_MINIMUM := 90
COMPARE_BRANCH ?= origin/main

APP_IMAGE ?= electricity-battery:latest
TEST_IMAGE ?= electricity-battery:test
# Extra flags for `docker build`, e.g. on a machine behind a TLS-inspecting proxy such as
# the cloud machine of the project (lesson E-008 of credit-risk-mlops):
#   DOCKER_BUILD_FLAGS="--network host --secret id=extra_ca,src=/root/.ccr/ca-bundle.crt"
DOCKER_BUILD_FLAGS ?=

.PHONY: help install lint format test check clean audit build test-image up down test-integration \
	test-network test-site readme-images ingest backfill validate clean-data inputs features exploration raw data-pull data-push \
	results-push results-pull france daily daily-report monitor-report profiles infra-test \
	backtest baselines euros uncertainty promotion compare combine calibrate model-check registry track mlflow-ui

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

# D-093: four processes at once (the CI machine has four cores).
test: ## Run the tests that need no Docker nor the network (unit, repository, hooks), with coverage
	$(UV) pytest -m "not integration and not network" -n $(TEST_WORKERS) --dist worksteal --cov --cov-report=term-missing --cov-report=xml
# The numeric libraries wait without using the processor: their threads would slow the other
# processes down (E-041).
test: export OMP_WAIT_POLICY = passive

# D-049: run after `make test`, which writes coverage.xml.
coverage-new: ## At least 90 % of the lines changed against origin/main are covered (D-049, T-125)
	$(UV) diff-cover coverage.xml --compare-branch=$(COMPARE_BRANCH) --fail-under=$(NEW_CODE_MINIMUM) --format markdown:coverage-new.md

test-network: ## Download one real day from each source and read it (T-55); not run in the CI
	$(UV) pytest -m network -p no:cacheprovider

test-site: ## Check the published website and its API (T-317, T-360); site.yml runs it every day
	$(UV) pytest tests/network/test_live_site.py -m network -p no:cacheprovider

readme-images: ## Draw the pictures of the README again (docs/images; needs Chrome or Chromium)
	$(UV) python docs/images/source/readme_images.py

build: ## Build the application image
	docker build $(DOCKER_BUILD_FLAGS) --target runtime -t $(APP_IMAGE) .

test-image: ## Run the unit tests inside an image with the package installed as in production (T-30)
	docker build $(DOCKER_BUILD_FLAGS) --target test -t $(TEST_IMAGE) .
	docker run --rm $(TEST_IMAGE)

up: build ## Build the image and run the store check through compose (reads .env if present)
	APP_IMAGE=$(APP_IMAGE) docker compose run --rm app check-store

down: ## Stop and remove what compose started; the data volume stays ('docker compose down -v' wipes it)
	docker compose down --remove-orphans

test-integration: build ## Tests that need Docker: the image, the store in a container and compose (T-23 to T-28, T-30)
	APP_IMAGE=$(APP_IMAGE) TEST_IMAGE=$(TEST_IMAGE) DOCKER_BUILD_FLAGS="$(DOCKER_BUILD_FLAGS)" $(UV) pytest -m integration -p no:cacheprovider

# ------------------------------------------------------------------ data (step 2.1)
# The data folder is DATA_DIR (default data/). DATA_COPY is the folder that outlives the
# machine: the project folder in the cloud (D-026).
DATA_COPY ?= /mnt/project-files/datos/landing
# RESULTS_KEEP keeps the results that take long to compute (D-066). Backtests, combinations,
# calibrations and baselines push there on their own (RESULTS_COPY), but only where the
# folder exists: elsewhere (a laptop, CI) RESULTS_COPY is empty and nothing leaves DATA_DIR.
RESULTS_KEEP ?= /mnt/project-files/datos/resultados
RESULTS_COPY ?= $(wildcard $(RESULTS_KEEP))
SOURCE ?=
SOURCE_FLAGS := $(foreach s,$(SOURCE),--source $(s))

ingest: ## Load one day from every source: make ingest DATE=2026-12-05 [SOURCE="omie esios mibgas"]
	$(UV) electricity-battery ingest --date $(DATE) $(SOURCE_FLAGS)

backfill: ## Load a range of days (same code as ingest): make backfill FROM=2014-01-01 TO=2026-12-05
	$(UV) electricity-battery backfill --from $(FROM) --to $(TO) $(SOURCE_FLAGS)

validate: ## Check a range of days against the rules (step 2.2): make validate FROM=2014-01-01 TO=2026-12-05
	$(UV) electricity-battery validate --from $(FROM) --to $(TO) $(SOURCE_FLAGS)

clean-data: ## Build the clean table with its knowledge times and data version (step 2.3)
	$(UV) electricity-battery build-clean

inputs: ## What a plan may use, as known at its hour: make inputs DATE=2026-12-07 [PLAN=fallback]
	$(UV) electricity-battery inputs --date $(DATE) --plan $(or $(PLAN),official)

features: ## Feature table of a range of decision days, both plans (step 2.4): make features FROM=2019-01-01 TO=2026-12-06
	$(UV) electricity-battery features --from $(FROM) --to $(TO)

backtest: ## Replay a recipe day by day (step 3.1): make backtest RECIPE=naive_daily PERIOD=validation [PLAN=official]
	RESULTS_COPY=$(RESULTS_COPY) $(UV) electricity-battery backtest --recipe $(RECIPE) --period $(PERIOD) $(if $(PLAN),--plan $(PLAN),)

baselines: ## Euros of the baseline strategies (step 4.2, D-063, D-064): make baselines [PERIOD=validation] [PLAN=official]
	RESULTS_COPY=$(RESULTS_COPY) $(UV) electricity-battery baselines $(if $(PERIOD),--period $(PERIOD),) $(if $(PLAN),--plan $(PLAN),)

euros: ## Every forecast of F3 and every baseline in euros (step 4.3, D-066): make euros [PERIOD=validation] [PLAN=official]
	RESULTS_COPY=$(RESULTS_COPY) $(UV) electricity-battery euros $(if $(PERIOD),--period $(PERIOD),) $(if $(PLAN),--plan $(PLAN),)

uncertainty: ## Plans on the price scenarios against the point plan (step 4.4, D-067): make uncertainty [PERIOD=validation] [PLAN=official] [WINDOW=182]
	RESULTS_COPY=$(RESULTS_COPY) $(UV) electricity-battery uncertainty $(if $(PERIOD),--period $(PERIOD),) $(if $(PLAN),--plan $(PLAN),) $(if $(WINDOW),--window $(WINDOW),)

promotion: ## The first champion by the rules of D-068 and D-069 (step 4.5): make promotion [PLAN=official]
	RESULTS_COPY=$(RESULTS_COPY) $(UV) electricity-battery promotion $(if $(PLAN),--plan $(PLAN),)

france: ## The champion with and without the French group, in euros, judged by D-068 (D-101): make france [PLAN=official]
	RESULTS_COPY=$(RESULTS_COPY) $(UV) electricity-battery france $(if $(PLAN),--plan $(PLAN),)

compare: ## Diebold-Mariano test of a recipe against another (step 3.3): make compare RECIPE=lear_1092 [AGAINST=naive_daily] [LOSS=pinball]
	$(UV) electricity-battery compare --recipe $(RECIPE) $(if $(AGAINST),--against $(AGAINST),) $(if $(PERIOD),--period $(PERIOD),) $(if $(LOSS),--loss $(LOSS),)

combine: ## Mean of the newest runs of some recipes (D-053): make combine NAME=combination_classics MEMBERS="lear_ensemble lightgbm_from_2023" [PLAN=official]
	RESULTS_COPY=$(RESULTS_COPY) $(UV) electricity-battery combine --name $(NAME) --members $(MEMBERS) $(if $(PERIOD),--period $(PERIOD),) $(if $(PLAN),--plan $(PLAN),)

calibrate: ## Conformal recalibration and scenarios of the newest run (step 3.5): make calibrate RECIPE=combination_with_mlp [WINDOW=182] [PLAN=official]
	RESULTS_COPY=$(RESULTS_COPY) $(UV) electricity-battery calibrate --recipe $(RECIPE) $(if $(WINDOW),--window $(WINDOW),) $(if $(PERIOD),--period $(PERIOD),) $(if $(PLAN),--plan $(PLAN),)

model-check: ## Model tests by segment of the calibrated candidate (step 3.6, D-056): make model-check [CANDIDATE=combination_with_mlp] [WINDOW=182] [PLAN=official]
	$(UV) electricity-battery model-check $(if $(CANDIDATE),--candidate $(CANDIDATE),) $(if $(WINDOW),--window $(WINDOW),) $(if $(PLAN),--plan $(PLAN),)

registry: ## The forecasters' registry (step 3.7, D-060, D-061; docs/registry.md): make registry ARGS="status"
	$(UV) electricity-battery registry $(or $(ARGS),status)

track: ## Log every backtest run folder of DATA_DIR in MLflow (D-042); rebuilds a lost store
	$(UV) electricity-battery track

mlflow-ui: ## Browse the backtest runs in MLflow at http://127.0.0.1:5000 (store in DATA_DIR/mlflow)
	$(UV) mlflow ui --backend-store-uri sqlite:///$(abspath $(or $(DATA_DIR),data))/mlflow/mlflow.db --host 127.0.0.1 --port 5000

exploration: ## Run the step 2.5 notebook on the clean table in DATA_DIR; it keeps its outputs
	DATA_DIR=$(or $(DATA_DIR),data) uv run --frozen --group notebooks jupyter nbconvert --to notebook --execute --inplace analysis/f2/exploration.ipynb

raw: ## Rebuild the raw tables from the landing files (seconds)
	$(UV) electricity-battery rebuild-raw

data-pull: ## Take the landing files from DATA_COPY (checked) and rebuild the raw tables
	$(UV) electricity-battery data-pull --from $(DATA_COPY)
	$(UV) electricity-battery rebuild-raw

data-push: ## Add the new landing files to DATA_COPY (never replaces or deletes)
	$(UV) electricity-battery data-push --to $(DATA_COPY)

results-push: ## Add the results (backtests, decision) to RESULTS_KEEP (never deletes; D-066)
	$(UV) electricity-battery results-push --to $(RESULTS_KEEP)

results-pull: ## Take the results kept in RESULTS_KEEP that are not here yet (never replaces)
	$(UV) electricity-battery results-pull --from $(RESULTS_KEEP)

daily: ## Run the slot of the daily flow due now on DATA_DIR (step 5.1): make daily [ARGS="--slot morning --state s3://..."]
	$(UV) electricity-battery daily run $(ARGS)

daily-report: ## The last days of the daily flow (T-256): make daily-report [DAYS=7]
	$(UV) electricity-battery daily report --days $(or $(DAYS),7)

profiles: ## The candidates to the quarter-hour profile, in euros (D-096): make profiles [ARGS="--live"]
	$(UV) electricity-battery profiles $(ARGS)

monitor-report: ## Scores, drift and health of the last days (T-305): make monitor-report [DAYS=7]
	$(UV) electricity-battery monitor report --days $(or $(DAYS),7)

infra-test: ## Check the AWS bootstrap with a mock provider, nothing is created (T-250; needs terraform)
	$(UV) pytest tests/repo/test_infra.py -p no:cacheprovider

check: lint test coverage-new ## Everything a pull request must pass, in one command

clean: ## Remove caches and build outputs
	rm -rf .mypy_cache .ruff_cache .pytest_cache .coverage .coverage.* coverage.xml coverage-new.md htmlcov build dist
	find . -type d -name __pycache__ -prune -exec rm -rf {} +

# PyPI knows torch as 2.15.0, not 2.15.0+cpu (the label of PyTorch's own index): the label is
# removed so torch is audited too; advisories are per version, the same for both (E-008).
# Findings with no fix yet are ignored while their dated exception in .pip-audit-ignore.yaml
# lasts (D-085); an expired one counts again.
audit: ## Check every locked dependency (all groups) against known vulnerabilities
	uv export --frozen --all-groups --no-emit-project --format requirements-txt | sed -E 's/^(torch==[^+ ;]+)\+cpu/\1/' > .audit-requirements.txt
	$(UV) pip-audit --strict --disable-pip --require-hashes -r .audit-requirements.txt $$($(UV) python .github/scripts/audit_ignores.py); status=$$?; rm -f .audit-requirements.txt; exit $$status
