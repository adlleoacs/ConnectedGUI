# Data Manager

Modular PySide6 desktop application (`Python >=3.11`, `PySide6 >=6.12.0`) for local SQLite, REST API data management, and interactive `QtQuick3D` 3D visualization.

## Overview

Data Manager is structured around a strict five-layer architecture separating UI presentation, application services and workflows, domain rules, external data adapters (SQLite + REST API), and cross-cutting infrastructure:

- **Domain & Application Core** (`domain/`, `application/`): `DataRecord` and `RemoteItem` entities, value objects, invariant rules, DTOs (`RecordDto`, `RemoteItemDto`, `SceneSnapshotDto`), `RecordService`, `RemoteItemService`, `SceneProjectionService`, and `DataSyncWorkflow`.
- **Local SQLite Persistence** (`data_access/persistence/sqlite/`): WAL-enabled `SqliteConnectionManager`, idempotent schema migrations (`v001_initial_schema`, `v002_add_search_index`), and `SqliteRecordRepository`.
- **Asynchronous REST API Integration** (`data_access/integrations/rest/`): Event-driven `QtRestClient` built on `QNetworkAccessManager`, pluggable `AuthStrategy` (`NoAuth`, `BearerTokenAuth`, `ApiKeyAuth`, `BasicAuth`), request cancellation, and `RestItemRepository`.
- **Native PySide6 UI, 3D Visualization & Workers** (`presentation/`): `MainWindow`, `NavigationSidebar`, `DashboardView`, `LocalDataView`, `RestApiView`, `Visualization3DView` (`QtQuick3D` + `QQuickWidget`), `SettingsView`, Qt Model/View adapters (`RecordTableModel`, `RemoteItemTableModel`, `RecordFilterProxyModel`, `SceneObjectListModel`, `SceneGroupListModel`), `QDataWidgetMapper` detail panel, and `QThread`/`QThreadPool` workers managed by `BackgroundTaskManager`.
- **Typed Configuration, Logging & Packaging** (`infrastructure/`, `packaging/`): Non-secret JSON configuration (`config/settings.json`), `DATAMANAGER_*` environment overrides, rotating-file logging (`logs/datamanager.log`), global `sys.excepthook`, and wheel/editable/standalone packaging.

For detailed layer boundaries, module inventory, and ADRs, see [docs/architecture.md](docs/architecture.md). For requirements traceability, test verification, and commit history, see [docs/development_tracking.md](docs/development_tracking.md). For code review findings, see [docs/code_review_report.md](docs/code_review_report.md). For Section 14 software metrics, coupling/cohesion analysis, and benchmarks, see [docs/software_quality_report.md](docs/software_quality_report.md).

## 3D Visualization Tab

The **3D Visualization** view (`presentation/views/visualization_3d_view.py` + `presentation/qml/Scene3DView.qml`) embeds a `QtQuick3D` `View3D` viewport driven by `SceneProjectionService`:

- **Projection Modes & Presets**: Switch between **Isometric** (`OrthographicCamera`, default) and **Perspective** (`PerspectiveCamera`) projections, or apply quick toolbar controls (**Reset Camera**, **Top View**, **Zoom In**, **Zoom Out**, and **Grid** toggle).
- **Mouse Navigation & Picking**:
  - **Left-drag**: Orbit camera yaw and pitch (clamped to `[-85°, -5°]`).
  - **Right-drag / Middle-drag / Shift+Left-drag**: Pan the camera pivot across the scene floor.
  - **Mouse wheel**: Zoom proportionally in either projection mode.
  - **Left-click**: Raycast pick (`view3d.pick()`) individual 3D objects (`cube`, `cylinder`, `cone`, `sphere`) with a floating selection halo, or select entire category group base plates (click background to clear).
- **Object & Group Hierarchy Inspector**: Synchronizes 3D picking with the `QTreeWidget` **Scene Hierarchy**, group focus filter dropdown, and the **Selected Object** inspector (`code`, `title`, `group`, `status`, `priority`, `geometry`, `coordinates`, `visual_state`, `tags`, `description`, `source`).
- **Color Schemes & Appearance Overrides**: Color-code objects by **Status**, **Priority**, or **Category**, or apply per-object custom colors (**Pick Color...**) and visual states (`normal`, `highlighted`, `warning`, `muted`) with one-click reset (**Reset Appearance**).
- **Dynamic SQLite Synchronization**: Projects live records from the local SQLite database (`Sync Scene` / `F5`, or asynchronously via `refresh_async()` on `QThreadPool`), and automatically falls back to a 16-object, 4-group modular demo layout when the database is empty.

## Project Layout

```text
.
├── .github/
│   └── workflows/
│       └── ci.yml      # GitHub Actions QA & wheel verification gate ([self-hosted, Linux, X64])
├── application/        # DTOs (incl. scene_dto.py), exceptions, protocols, services (incl. scene_projection_service.py), workflows
├── data_access/        # SQLite persistence (migrations + WAL) and QtRestClient REST adapters
├── docs/               # architecture.md, development_tracking.md, code_review_report.md, software_quality_report.md, metrics/
├── benchmarks/         # pytest-benchmark suites (SQLite, REST, 3D projection, GUI responsiveness)
├── tools/quality/      # Static metrics collector, markdown reporter, SQLite query plans, soak & render scripts
├── domain/             # Entities (DataRecord, RemoteItem), value objects, rules, exceptions
├── infrastructure/     # Configuration, logging, error handling, DependencyContainer
├── packaging/          # Build helper (build.py) and packaging guide (README.md)
├── presentation/       # PySide6 windows, views, widgets, dialogs, models, qml/Scene3DView.qml, workers
│   ├── qml/            # QtQuick3D scene definitions (Scene3DView.qml)
│   └── views/          # BaseView, DashboardView, LocalDataView, RestApiView, visualization_3d_view.py, SettingsView
├── tests/              # Unit (unit/), integration (integration/), and offscreen GUI (gui/) suites
├── .pre-commit-config.yaml # Local pre-commit hooks (ruff, mypy, AST architecture boundaries)
├── main.py             # Application entry point (main:main)
├── pyproject.toml      # Project metadata, setuptools, ruff, mypy, coverage, pytest options
├── requirements.txt    # Runtime dependencies (PySide6>=6.12.0)
└── requirements-dev.txt # Development, QA, and test dependencies (pytest, pytest-qt, ruff, mypy, coverage, pre-commit)
```

## Setup

Create a Python `>=3.11` virtual environment at `venv/` and install development dependencies:

```bash
python3 -m venv venv
venv/bin/pip install -r requirements-dev.txt
```

To install only runtime dependencies:

```bash
venv/bin/pip install -r requirements.txt
```

## Run

### Run from Source

```bash
venv/bin/python main.py
```

### Run via Installed Console Script

After installing in editable or wheel mode (`pyproject.toml` defines `data-manager = "main:main"`):

```bash
venv/bin/data-manager
```

On startup from any working directory, `DependencyContainer` loads defaults, overlays `config/settings.json` if present, applies environment variable overrides, initializes rotating-file logging (`logs/datamanager.log`), and applies SQLite schema migrations (`data/datamanager.db`).

## Packaging

Use `packaging/build.py` to install in editable mode, build a distributable wheel, or invoke `pyside6-deploy` (see [packaging/README.md](packaging/README.md) for full details):

```bash
# Editable install (registers venv/bin/data-manager)
venv/bin/python packaging/build.py --mode editable

# Build wheel artifact into dist/ (e.g., dist/data_manager-0.1.0-py3-none-any.whl)
venv/bin/python packaging/build.py --mode wheel --output-dir dist

# Build standalone executable with Qt's pyside6-deploy
venv/bin/python packaging/build.py --mode pyside6-deploy
```

Append `--dry-run` to preview any packaging command before executing it.

## Test

Run the full automated test suite (**192 passed** across unit, integration, and headless `pytest-qt` GUI suites):

```bash
QT_QPA_PLATFORM=offscreen venv/bin/pytest -v
```

## Code Quality & Automated QA

Linting (`ruff`), static type checking (`mypy`), statement/branch test coverage (`coverage`), and pre-commit hooks are configured in `pyproject.toml` and `.pre-commit-config.yaml`:

```bash
# Lint & formatting checks
venv/bin/ruff check .
venv/bin/ruff format --check .

# Static type checking (Python 3.11 target)
venv/bin/mypy domain application data_access presentation infrastructure main.py packaging tools

# Architecture contracts & Radon/Xenon complexity gate
venv/bin/lint-imports
venv/bin/xenon --max-absolute C --max-modules B --max-average A domain application data_access presentation infrastructure main.py

# Full test suite with branch coverage (91.43% line / 87.99% combined; >=90% domain+application)
QT_QPA_PLATFORM=offscreen venv/bin/coverage run -m pytest -v
venv/bin/coverage report
venv/bin/coverage report --include="domain/*,application/*" --fail-under=90

# Collect Section 14 software quality metrics & run performance benchmarks
QT_QPA_PLATFORM=offscreen venv/bin/pytest benchmarks --benchmark-json=docs/metrics/benchmarks_latest.json -q
venv/bin/python -m tools.quality.collect_metrics --root . --label snapshot --output /tmp/metrics.json
venv/bin/python -m tools.quality.report render-markdown /tmp/metrics.json
venv/bin/python -m tools.quality.sqlite_query_plans
venv/bin/memray run -o /tmp/soak.bin -m tools.quality.soak && venv/bin/memray stats /tmp/soak.bin
venv/bin/python -m tools.quality.render_benchmark --output /tmp/render.json

# Install and run pre-commit hooks locally
venv/bin/pre-commit install
venv/bin/pre-commit run --all-files
```

## Branching & CI Workflow

The repository follows a rebase-only Git workflow with two long-lived branches and enforced CI verification:

- **`develop`**: Active integration branch receiving completed topic branches.
- **`release`**: Release-ready branch protected by `.github/workflows/ci.yml` (`push` on `release`, `pull_request` targeting `release` or `develop`) running on `[self-hosted, Linux, X64]`, executing `ruff check`, `ruff format --check`, `mypy`, `coverage run -m pytest -v`, and wheel QML asset verification (`presentation/qml/Scene3DView.qml`).
- **Topic Branches (`feat/*`, `refactor/*`, `fix/*`, `docs/*`)**: Branch from `develop`, rebase onto `develop` (`git rebase develop`) before integration, and fast-forward merge (`git merge --ff-only`) to preserve a clean linear history with zero merge commits.

## Environment Variables

`ConfigManager` (`infrastructure/configuration/settings.py`) supports the following environment variables. Override variables take precedence over `config/settings.json`, while the REST API token is read strictly from the environment and never written to JSON configuration files.

| Variable | Default / Fallback | Purpose |
| --- | --- | --- |
| `DATAMANAGER_DB_PATH` | `data/datamanager.db` | Overrides the SQLite database file path (`DatabaseConfig.path`). |
| `DATAMANAGER_REST_BASE_URL` | `https://api.example.com/v1` | Overrides the REST API base URL (`RestApiConfig.base_url`). |
| `DATAMANAGER_LOG_LEVEL` | `INFO` | Overrides the application log level (`LoggingConfig.level`, normalized to uppercase). |
| `DATAMANAGER_REST_API_TOKEN` | *(unset)* | Bearer authentication token read at runtime by `ConfigManager.get_rest_token()` (configured via `RestApiConfig.token_env_var`). |
