.PHONY: help install sync clean test test-image test-coverage test-parallel test-unit test-integration test-slow test-config test-data test-models test-training test-utils test-cli test-api test-e2e install-playwright lint format format-check typecheck build build-config build-utils build-data build-models build-training build-cli build-api install-hooks security licenses check ci download-datasets list-datasets db-upgrade db-migrate db-revision db-history db-current db-downgrade db-reset up down up-local down-local certs docker-up docker-down docker-logs docs docs-serve sdk sdk-check sdk-build api-breaking

INSTALL_UV_CMD := bash scripts/install_uv.sh
INSTALL_HOOKS_CMD := bash scripts/install_hooks.sh
COVERAGE_CMD := bash scripts/run_coverage.sh
PRE_COMMIT_CMD := bash scripts/run-pre-commit.sh
CLEAN_CMD := bash scripts/clean.sh
API_DOCKERFILE := apps/api/Dockerfile
# Make evaluates shared prerequisites only once, even for "make test-image check".
ifneq ($(filter check,$(MAKECMDGOALS)),)
override CHECK_ID := $(shell python3 -c 'import uuid; print(uuid.uuid4().hex)')
ifeq ($(CHECK_ID),)
$(error Could not allocate a unique test image)
endif
override TEST_IMAGE := img-classifier-api:test-$(CHECK_ID)
else
TEST_IMAGE := img-classifier-api:test
endif

help: ## Show available targets
	@echo "Image Classifier - Python/UV Monorepo"
	@uv run python scripts/make_help.py $(firstword $(MAKEFILE_LIST))

# Install UV and dependencies
install: ## Install uv, sync dependencies and install Git hooks
	@echo "Checking UV installation..."
	@$(INSTALL_UV_CMD)
	@echo "Syncing UV workspace (including dev deps)..."
	@uv sync --all-groups
	@echo "Installing Git hooks..."
	@$(INSTALL_HOOKS_CMD)

# Sync UV dependencies across workspace
sync: ## Sync all uv dependency groups
	@echo "Syncing workspace dependencies..."
	uv sync --all-groups

# Build everything
build: build-config build-utils build-data build-models build-training build-cli build-rpc build-api ## Build all packages and apps
	@echo "All packages and apps built successfully!"

.PHONY: debian-lock
debian-lock: ## Refresh the API library lock from a recent DEBIAN_SNAPSHOT=YYYYMMDDThhmmssZ
	@set -eu; \
	image=$$(awk '$$1 == "FROM" && $$4 == "libs" {print $$2}' $(API_DOCKERFILE)); \
	target=apps/api/debian.lock; lock=$$(mktemp "$$target.XXXXXX"); \
	trap 'rm -f "$$lock"' EXIT; \
	docker run --rm -i --platform linux/amd64 -e DEBIAN_SNAPSHOT "$$image" \
	    bash -s < scripts/lock-debian.sh > "$$lock"; \
	chmod 644 "$$lock"; \
	mv "$$lock" "$$target"

# Build the image the container tests run. A cold build inside the first container test would use
# up its timeout, so it is built here; the test fixture then reuses the Docker layer cache.
# Finish fallible prerequisites before allocating a tag that only check can release.
ifneq ($(filter check,$(MAKECMDGOALS)),)
test-image: security docs
endif
test-image: ## Build the Docker image the container tests run
	@if docker info >/dev/null 2>&1; then \
		docker build -f $(API_DOCKERFILE) -t $(TEST_IMAGE) .; \
	else \
		echo "Docker not available: the container tests will be skipped"; \
	fi

# Test all packages
test: test-image ## Run the test suite
	@echo "Running tests"
	uv run python -m pytest -c pyproject.toml --rootdir . -v --maxfail=3

# Test with coverage reports/combination helper
test-coverage: test-image ## Run tests with coverage reports
	@$(COVERAGE_CMD)

# Test with specific number of workers
test-parallel: test-image ## Run tests with terminal coverage report
	@echo "Running tests in parallel with custom workers..."
	@uv run python -m pytest -c pyproject.toml --rootdir . -v --maxfail=3 --cov=packages --cov=apps --cov-report=term-missing

# CUDA memory pools let workers return temporary allocations to the device.
.PHONY: test-gpu-stress
test-gpu-stress: ## Exercise training on eight workers sharing a CUDA memory-pool capable GPU
	@export TF_GPU_ALLOCATOR=cuda_malloc_async; \
	uv run python -c 'import sys; import tensorflow as tf; tf.config.list_physical_devices("GPU") or sys.exit("A visible GPU is required")' && \
	uv run pytest -n 8 packages/models/tests/unit/test_models.py tests/integration/test_training_workflow.py

# Test unit tests only (fast)
test-unit: ## Run tests marked unit
	@echo "Running unit tests only..."
	@uv run python -m pytest -c pyproject.toml --rootdir . -m unit -v --maxfail=3

# Test integration tests only (slower)
test-integration: test-image ## Run tests marked integration (container tests need Docker)
	@echo "Running integration tests only..."
	@uv run python -m pytest -c pyproject.toml --rootdir . -m integration -v --maxfail=3

# Show slowest tests
test-slow: test-image ## Run tests and list the slowest
	@echo "Running tests and showing slowest..."
	@uv run python -m pytest -c pyproject.toml --rootdir . -v --maxfail=3 --durations=10

# Lint all packages
lint: ## Lint with ruff
	@echo "Linting all packages..."
	uv run ruff check apps packages proto scripts tests

# Format all packages
format: ## Format with ruff
	@echo "Formatting all packages..."
	uv run ruff format apps packages proto scripts tests

format-check: ## Fail if any file needs formatting (the pre-commit hook runs this)
	uv run ruff format --check apps packages proto scripts tests

# Type checking
typecheck: ## Run pyright
	@echo "Running pyright..."
	uv run pyright

# Clean build artifacts
clean: ## Remove build and test artifacts
	@$(CLEAN_CMD)

# Package-specific builds
build-rpc: ## Build the Python classifier bindings from the schema
	bash scripts/build-rpc.sh "$(abspath proto/dist)"

build-config: ## Build the config package
	uv build --directory packages/config

build-utils: ## Build the utils package
	uv build --directory packages/utils

build-data: ## Build the data package
	uv build --directory packages/data

build-models: ## Build the models package
	uv build --directory packages/models

build-training: ## Build the training package
	uv build --directory packages/training

build-cli: ## Build the cli package
	uv build --directory packages/cli

build-api: ## Build the api package
	uv build --directory apps/api

openapi: ## Regenerate the committed OpenAPI spec (apps/api/openapi.json) from the app
	uv run python -m img_classifier_api.openapi_spec

UI_ASSETS := apps/api/img_classifier_api/static/ui

.PHONY: ui-refresh
ui-refresh: ui-assets ## Rebuild locked dashboard assets and refresh their SHA-384 integrity hashes
	python3 scripts/ui/integrity.py "$(UI_ASSETS)" apps/api/img_classifier_api/templates/base.html

.PHONY: ui-assets
ui-assets: ## Rebuild the committed UI scripts, stylesheet, font and licences with locked npm packages
	cd scripts/ui && npm ci --ignore-scripts
	mkdir -p "$(UI_ASSETS)"
	cd scripts/ui && node_modules/.bin/tailwindcss -i input.css -o "$(abspath $(UI_ASSETS))"/bundle.css
	cd scripts/ui && cp node_modules/@fontsource-variable/inter/files/inter-latin-wght-normal.woff2 "$(abspath $(UI_ASSETS))"/
	cd scripts/ui && cp node_modules/@fontsource-variable/inter/LICENSE "$(abspath $(UI_ASSETS))"/Inter-LICENSE
	cd scripts/ui && cp node_modules/daisyui/LICENSE "$(abspath $(UI_ASSETS))"/daisyUI-LICENSE
	cd scripts/ui && cp node_modules/tailwindcss/LICENSE "$(abspath $(UI_ASSETS))"/Tailwind-LICENSE
	cd scripts/ui && cp node_modules/htmx.org/dist/htmx.min.js "$(abspath $(UI_ASSETS))"/htmx.min.js
	cd scripts/ui && cp node_modules/htmx.org/LICENSE "$(abspath $(UI_ASSETS))"/htmx-LICENSE
	cd scripts/ui && cp node_modules/alpinejs/dist/cdn.min.js "$(abspath $(UI_ASSETS))"/alpine.min.js
	cd scripts/ui && cp node_modules/@vue/reactivity/LICENSE "$(abspath $(UI_ASSETS))"/Vue-LICENSE
	cd scripts/ui && cp node_modules/chart.js/dist/chart.umd.js "$(abspath $(UI_ASSETS))"/chart.umd.js
	cd scripts/ui && cp node_modules/chart.js/LICENSE.md "$(abspath $(UI_ASSETS))"/Chart-LICENSE
	cd scripts/ui && cp node_modules/@kurkle/color/LICENSE.md "$(abspath $(UI_ASSETS))"/color-LICENSE
	cp scripts/ui/Alpine-LICENSE "$(UI_ASSETS)"/

sdk: ## Regenerate the TypeScript/Angular client (sdk/typescript/src) from the OpenAPI spec; needs Docker
	@bash scripts/generate_sdk.sh

sdk-check: ## Fail if the committed TypeScript client is not what the spec generates; needs Docker
	@bash scripts/generate_sdk.sh --check

sdk-build: ## Install the client's pinned packages and compile the distributable with the Angular compiler; needs Node
	cd sdk/typescript && npm ci --ignore-scripts && npm run build

api-breaking: ## Fail if the OpenAPI spec breaks clients of origin/main's spec (needs Docker, git fetch origin main)
	@bash scripts/api_breaking.sh

# Application commands
up: docker-up ## Start the Docker Compose stack
down: docker-down ## Stop the Docker Compose stack

# Docker Compose stack
certs: ## Generate local TLS certificates
	@bash scripts/generate-certs.sh

# The GPU file is included when Docker can provide a GPU (decided by scripts/compose-files.sh)
COMPOSE_FILES = $(shell bash scripts/compose-files.sh)

cuda-tools: ## Fetch NVIDIA's ptxas so the GPU stack can use XLA (faster training; see docs/GPU.md)
	uv run python scripts/fetch_cuda_tools.py

docker-up: certs ## Build and start the Compose stack (on the GPU when Docker has one)
	docker compose $(COMPOSE_FILES) up --build -d

docker-down: ## Stop the Compose stack
	docker compose down

LOCAL_COMPOSE = docker compose --env-file keycloak/local.env $(COMPOSE_FILES) -f docker-compose.keycloak.yml

up-local: certs ## Start the stack with its own throwaway Keycloak (testing the classifier alone)
	@bash scripts/generate-local-env.sh keycloak/local.env
	$(LOCAL_COMPOSE) up --build -d

down-local: ## Stop the local Keycloak stack and drop its data
	$(LOCAL_COMPOSE) down --volumes

docker-logs: ## Follow Compose logs
	docker compose logs -f

# Git hooks
install-hooks: ## Point Git at .githooks (format check, lint, staged secret scan)
	@echo "Installing Git hooks..."
	@$(INSTALL_HOOKS_CMD)

# Run all pre-commit checks (format check, lint, typecheck, tests)
.PHONY: mutation-ui
mutation-ui: ## Verify integrity refresh against every generated fault
	cd scripts/ui && uv run mutmut run
	cd scripts/ui && uv run mutmut export-cicd-stats
	cd scripts/ui && uv run python ../check_mutation.py mutants/mutmut-cicd-stats.json

# Use the exact inline Alpine methods so tests cannot drift from the served page.
.PHONY: chart-test chart-mutation
chart-test: ## Verify comparison and prediction previews and chart rendering
	@mkdir -p scripts/ui/build
	cp apps/api/img_classifier_api/templates/index.html scripts/ui/build/dashboard.txt
	cd scripts/ui && { echo 'export default {'; sed -n '/^        setFile(file) {/,/^        },/p; /^        clearFile() {/,/^        },/p; /^        renderChart() {/,/^        },/p' "$(abspath apps/api/img_classifier_api/templates/predict.html)"; echo '};'; } > build/chart.mjs
	cd scripts/ui && { echo 'export default {'; sed -n '/^        async init() {/,/^        },/p; /^        async loadModels() {/,/^        },/p; /^        setFile(file) {/,/^        top3(/ { /^        top3(/!p; }' "$(abspath apps/api/img_classifier_api/templates/compare.html)"; echo '};'; } > build/comparison.mjs
	cd scripts/ui && { echo 'export default {'; sed -n '/^    modelPath(name) {/,/^    },/p; /^    async modelInventory() {/,/^    },/p; /^    async datasetInventory() {/,/^    },/p; /^    async inventory(endpoint, key) {/,/^    },/p' "$(abspath apps/api/img_classifier_api/static/js/utils.js)"; echo '};'; } > build/inventory.mjs
	cd scripts/ui && { echo 'export default {'; sed -n '/^        get isTraining() {/,/^        destroy() {/p; /^        destroy() {/,/^        },/ { /^        destroy() {/!p; }' "$(abspath apps/api/img_classifier_api/templates/training.html)"; echo '};'; } > build/training.mjs
	cd scripts/ui && { echo 'export default {'; sed -n '/^        async unloadModel(modelName) {/,/^        },/p' "$(abspath apps/api/img_classifier_api/templates/models.html)"; echo '};'; } > build/models.mjs
	cd scripts/ui && { echo 'export default {'; sed -n '/^        get canChangeFile() {/,/^        },/p; /^        recentLimit:/p; /^        recentPredictions:/p; /^        setPrediction(prediction) {/,/^        },/p;' "$(abspath apps/api/img_classifier_api/static/js/app.js)"; echo '};'; } > build/dashboard.mjs
	cd scripts/ui && { echo 'export default {'; sed -n '/^        activeModel:/p; /^        hasModelSelection:/p; /^        setActiveModel(name) {/,/^    });/ { /^    });/!p; }' "$(abspath apps/api/img_classifier_api/static/js/app.js)"; echo '};'; } > build/selection.mjs
	cd scripts/ui && { echo 'export function loadSelection(fetch, Alpine, window) {'; sed -n "/^    fetch('\/api\/v1\/models')/,/^        \.catch(/ { s/^    fetch(/    return fetch(/; p; }" "$(abspath apps/api/img_classifier_api/static/js/app.js)"; echo '}'; } >> build/selection.mjs
	node --test scripts/ui/chart.test.mjs

chart-mutation: chart-test ## Mutation-test prediction previews and charts
	cd scripts/ui && npm ci --ignore-scripts && node_modules/.bin/stryker run stryker.chart.json

mutation: ## Mutation-test previews, chart rendering and guarded API and models modules
	$(MAKE) chart-mutation
	$(MAKE) mutation-ui
	# Forked workers cannot safely reuse TensorFlow CUDA contexts from test collection.
	cd apps/api && CUDA_VISIBLE_DEVICES= uv run mutmut run
	cd apps/api && uv run mutmut export-cicd-stats
	uv run python scripts/check_mutation.py || { cd apps/api && uv run mutmut results; exit 1; }  # list the survivors, still failing
	cd packages/models && CUDA_VISIBLE_DEVICES= uv run mutmut run  # CPU: mutant workers crash sharing one GPU
	cd packages/models && uv run mutmut export-cicd-stats
	cd packages/models && uv run python ../../scripts/check_mutation.py mutants/mutmut-cicd-stats.json || { uv run mutmut results; exit 1; }

security: ## Scan for secrets, vulnerable dependencies and insecure code
	@bash scripts/security.sh

licenses: ## Fail if a dependency's licence is not allowed (scripts/check_licences.py)
	@bash scripts/licences.sh

docs: ## Build the documentation site; broken links fail
	uv run mkdocs build --strict

docs-serve: ## Serve the documentation site locally
	uv run mkdocs serve

check: chart-test security docs test-image ## Format, lint, type check, scan, build docs and test
	@if docker info >/dev/null 2>&1; then \
		status=0; \
		CLASSIFIER_CHECK_IMAGE=$(TEST_IMAGE) $(PRE_COMMIT_CMD) || status=$$?; \
		docker image rm $(TEST_IMAGE) && exit $$status; \
	else \
		$(PRE_COMMIT_CMD); \
	fi

# Package-specific tests
test-config: ## Run config tests
	@echo "Running config package tests..."
	@uv run python -m pytest -c pyproject.toml --rootdir . packages/config/tests -v

test-utils: ## Run utils tests
	@echo "Running utils package tests..."
	@uv run python -m pytest -c pyproject.toml --rootdir . packages/utils/tests -v

test-data: ## Run data tests
	@echo "Running data package tests..."
	@uv run python -m pytest -c pyproject.toml --rootdir . packages/data/tests -v

test-models: ## Run models tests
	@echo "Running models package tests..."
	@uv run python -m pytest -c pyproject.toml --rootdir . packages/models/tests -v

test-training: ## Run training tests
	@echo "Running training package tests..."
	@uv run python -m pytest -c pyproject.toml --rootdir . packages/training/tests -v

test-cli: ## Run cli tests
	@echo "Running CLI package tests..."
	@uv run python -m pytest -c pyproject.toml --rootdir . packages/cli/img_classifier_cli/tests -v

test-api: test-image ## Run api tests
	@echo "Running API app tests..."
	@uv run python -m pytest -c pyproject.toml --rootdir . apps/api/tests -v

.PHONY: test-e2e-isolated
test-e2e-isolated: ## Run the browser suite with loopback only on Linux
	unshare --user --map-root-user --net sh -ec 'ip link set lo up; exec $(MAKE) test-e2e'

test-e2e: ## Run Playwright browser tests
	cd scripts/ui && npm ci --ignore-scripts
	@echo "Running browser E2E tests (Playwright)..."
	@LD_LIBRARY_PATH=$(PLAYWRIGHT_LIBS):$$LD_LIBRARY_PATH \
		uv run pytest -c pyproject.toml --rootdir . apps/api/tests/e2e -v \
		-m "e2e" \
		--timeout=120 \
		--tb=short \
		-ra

install-playwright: ## Install the Chromium browser for Playwright
	@echo "Installing Playwright Chromium browser..."
	$(PLAYWRIGHT_BROWSER_CMD)
	@if command -v apt-get >/dev/null 2>&1; then \
		set -e; \
		echo "Downloading Chromium system library dependencies (for minimal envs)..."; \
		mkdir -p $(PLAYWRIGHT_LIBS) $(PLAYWRIGHT_DEB_DIR) $(PLAYWRIGHT_EXTRACT_DIR); \
		cd $(PLAYWRIGHT_DEB_DIR); \
		apt-get download $(PLAYWRIGHT_PACKAGES); \
		for deb in *.deb; do dpkg-deb -x "$$deb" $(PLAYWRIGHT_EXTRACT_DIR); done; \
		cp -r $(PLAYWRIGHT_EXTRACT_DIR)/usr/lib/x86_64-linux-gnu/. $(PLAYWRIGHT_LIBS)/; \
	else \
		echo "apt-get not found: install Chromium's system libraries with your package manager"; \
	fi
	@echo "Playwright install complete. Library path: $(PLAYWRIGHT_LIBS)"

PLAYWRIGHT_BROWSER_CMD ?= uv run playwright install chromium
PLAYWRIGHT_PACKAGES ?= libnspr4 libnss3 libasound2t64
PLAYWRIGHT_DEB_DIR ?= /tmp/pw-debs
PLAYWRIGHT_EXTRACT_DIR ?= /tmp/pw-libs
PLAYWRIGHT_LIBS ?= /tmp/nspr-libs/usr/lib/x86_64-linux-gnu

# CI workflow
ci: lint typecheck test build ## Lint, type check, test and build
	@echo "CI checks passed!"

# Dataset management
download-datasets: ## Download all datasets from GitHub Releases
	@echo "Downloading all datasets from GitHub Releases..."
	uv run python scripts/download_datasets.py

list-datasets: ## List datasets and their status
	@echo "Listing available datasets..."
	uv run python scripts/download_datasets.py

# Database management (Alembic migrations)
db-upgrade: ## Apply database migrations
	@echo "Upgrading database to latest version..."
	cd apps/api && uv run alembic upgrade head

db-migrate: db-upgrade ## Alias for db-upgrade

db-revision: ## Create a migration (msg='description')
	@echo "Creating new database migration..."
	@if [ -z "$(msg)" ]; then \
		echo "Error: Please provide a message with msg='description'"; \
		echo "Example: make db-revision msg='add user table'"; \
		exit 1; \
	fi
	cd apps/api && uv run alembic revision --autogenerate -m "$(msg)"

db-history: ## Show migration history
	@echo "Migration history:"
	cd apps/api && uv run alembic history --verbose

db-current: ## Show the current migration
	@echo "Current database version:"
	cd apps/api && uv run alembic current

db-downgrade: ## Roll back one migration
	@echo "Downgrading database by one version..."
	cd apps/api && uv run alembic downgrade -1

db-reset: ## Delete and recreate the database
	@echo "Resetting database..."
	rm -f apps/api/data/predictions.db
	@echo "Database deleted. Running migrations..."
	cd apps/api && uv run alembic upgrade head
	@echo "Database reset complete!"

.PHONY: grpc grpc-check
grpc: ## Build Python packages and a Java sources JAR in dist/ on Linux amd64
	uv run --isolated --locked --only-group grpc --python 3.13.18 bash scripts/grpc-contract.sh generate

grpc-check: ## Lint the schema and check compatibility and generated bindings
	uv run --isolated --locked --only-group grpc --python 3.13.18 bash scripts/grpc-contract.sh check
