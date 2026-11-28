# Data Manager

Modular PySide6 desktop application (`Python >=3.11`, `PySide6 >=6.12.0`) for local SQLite and REST API data management.

## Overview

Data Manager is structured around a strict five-layer architecture separating UI presentation, application services and workflows, domain rules, external data adapters (SQLite + REST API), and cross-cutting infrastructure:

- **Domain & Application Core** (`domain/`, `application/`): `DataRecord` and `RemoteItem` entities, value objects, invariant rules, DTOs, `RecordService`, `RemoteItemService`, and `DataSyncWorkflow`.
- **Local SQLite Persistence** (`data_access/persistence/sqlite/`): WAL-enabled `SqliteConnectionManager`, idempotent schema migrations (`v001_initial_schema`, `v002_add_search_index`), and `SqliteRecordRepository`.
- **Asynchronous REST API Integration** (`data_access/integrations/rest/`): Event-driven `QtRestClient` built on `QNetworkAccessManager`, pluggable `AuthStrategy` (`NoAuth`, `BearerTokenAuth`, `ApiKeyAuth`, `BasicAuth`), request cancellation, and `RestItemRepository`.
- **Native PySide6 UI & Workers** (`presentation/`): `MainWindow`, `NavigationSidebar`, `DashboardView`, `LocalDataView`, `RestApiView`, `SettingsView`, Qt Model/View adapters (`RecordTableModel`, `RemoteItemTableModel`, `RecordFilterProxyModel`), `QDataWidgetMapper` detail panel, and `QThread`/`QThreadPool` workers managed by `BackgroundTaskManager`.
- **Typed Configuration, Logging & Packaging** (`infrastructure/`, `packaging/`): Non-secret JSON configuration (`config/settings.json`), `DATAMANAGER_*` environment overrides, rotating-file logging (`logs/datamanager.log`), global `sys.excepthook`, and wheel/editable/standalone packaging.

For detailed layer boundaries, module inventory, and ADRs, see [docs/architecture.md](docs/architecture.md). For requirements traceability, test verification, and commit history, see [docs/development_tracking.md](docs/development_tracking.md).

## Project Layout

```text
.
├── application/        # DTOs, exceptions, repository/gateway interfaces, services, workflows
├── data_access/        # SQLite persistence (migrations + WAL) and QtRestClient REST adapters
├── docs/               # Architecture specification (architecture.md) and tracking (development_tracking.md)
├── domain/             # Entities (DataRecord, RemoteItem), value objects, rules, exceptions
├── infrastructure/     # Configuration, logging, error handling, DependencyContainer
├── packaging/          # Build helper (build.py) and packaging guide (README.md)
├── presentation/       # PySide6 windows, views, widgets, dialogs, models, background workers
├── tests/              # Unit (unit/), integration (integration/), and offscreen GUI (gui/) suites
├── main.py             # Application entry point (main:main)
├── pyproject.toml      # Project metadata, setuptools build config, data-manager script, pytest options
├── requirements.txt    # Runtime dependencies (PySide6>=6.12.0)
└── requirements-dev.txt # Development and test dependencies (pytest, pytest-qt)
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

Run the full automated test suite (unit, AST boundary verification, integration, and headless `pytest-qt` GUI suites):

```bash
QT_QPA_PLATFORM=offscreen venv/bin/pytest -v
```

## Environment Variables

`ConfigManager` (`infrastructure/configuration/settings.py`) supports the following environment variables. Override variables take precedence over `config/settings.json`, while the REST API token is read strictly from the environment and never written to JSON configuration files.

| Variable | Default / Fallback | Purpose |
| --- | --- | --- |
| `DATAMANAGER_DB_PATH` | `data/datamanager.db` | Overrides the SQLite database file path (`DatabaseConfig.path`). |
| `DATAMANAGER_REST_BASE_URL` | `https://api.example.com/v1` | Overrides the REST API base URL (`RestApiConfig.base_url`). |
| `DATAMANAGER_LOG_LEVEL` | `INFO` | Overrides the application log level (`LoggingConfig.level`, normalized to uppercase). |
| `DATAMANAGER_REST_API_TOKEN` | *(unset)* | Bearer authentication token read at runtime by `ConfigManager.get_rest_token()` (configured via `RestApiConfig.token_env_var`). |
