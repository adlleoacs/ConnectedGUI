# Data Manager

Modular PySide6 desktop application (`Python >=3.11`, `PySide6 >=6.12.0`) for local SQLite and REST API data management.

## Overview

Data Manager is structured around a strict five-layer architecture separating UI presentation, application workflows, domain rules, external data adapters (SQLite + REST API), and cross-cutting infrastructure:

- **Local SQLite Persistence** (`data_access/persistence/sqlite/`): Local structured data storage and schema migrations.
- **REST API Integration** (`data_access/integrations/rest/`): Asynchronous HTTP integration built on native Qt `QNetworkAccessManager`.
- **Native PySide6 UI** (`presentation/`): Qt Model/View data presentation, signals/slots communication, and non-blocking `QThread`/`QThreadPool` workers.
- **Typed Configuration & Logging** (`infrastructure/`): Non-secret JSON configuration (`config/settings.json`), environment variable overrides, rotating-file logging (`logs/datamanager.log`), and centralized `sys.excepthook` error handling.

For detailed layer boundaries, technology choices, and ADRs, see [docs/architecture.md](docs/architecture.md). For phase status and requirements traceability, see [docs/development_tracking.md](docs/development_tracking.md).

## Project Structure

```text
.
├── application/        # DTOs (ApplicationSettingsDto), interfaces, services, workflows
├── data_access/        # SQLite persistence and REST API adapters
├── domain/             # Entities, value objects, rules, domain exceptions
├── docs/               # Architecture documentation and development tracking
├── infrastructure/     # Configuration, logging, error handling, DependencyContainer
├── presentation/       # PySide6 windows, views, widgets, dialogs, models, workers
├── tests/              # Unit, integration, and offscreen PySide6 GUI tests
├── main.py             # Application entry point
├── pyproject.toml      # Project metadata and pytest configuration
├── requirements.txt    # Runtime dependencies (PySide6>=6.12.0)
└── requirements-dev.txt # Development and test dependencies (pytest, pytest-qt)
```

## Setup

Create or activate a Python `>=3.11` virtual environment at `venv/`, then install development dependencies:

```bash
python3 -m venv venv
venv/bin/pip install -r requirements-dev.txt
```

To install only runtime dependencies:

```bash
venv/bin/pip install -r requirements.txt
```

## Run

Start the desktop application:

```bash
venv/bin/python main.py
```

On startup, `ConfigManager` loads defaults, overlays `config/settings.json` if present, applies environment variable overrides, and initializes logging via `DependencyContainer`.

## Test

Run the automated test suite in headless mode using Qt's `offscreen` platform plugin (as configured in `pyproject.toml` with `qt_api = "pyside6"`):

```bash
QT_QPA_PLATFORM=offscreen venv/bin/pytest -v
```

## Environment Variables

`ConfigManager` (`infrastructure/configuration/settings.py`) supports the following environment variables. Override variables take precedence over values in `config/settings.json`, while the REST API token is read strictly from the environment and never written to JSON configuration files.

| Variable | Default / Fallback | Purpose |
| --- | --- | --- |
| `DATAMANAGER_DB_PATH` | `data/datamanager.db` | Overrides the SQLite database file path (`DatabaseConfig.path`). |
| `DATAMANAGER_REST_BASE_URL` | `https://api.example.com/v1` | Overrides the REST API base URL (`RestApiConfig.base_url`). |
| `DATAMANAGER_LOG_LEVEL` | `INFO` | Overrides the application log level (`LoggingConfig.level`, normalized to uppercase). |
| `DATAMANAGER_REST_API_TOKEN` | *(unset)* | Bearer authentication token read at runtime by `ConfigManager.get_rest_token()` (configured via `RestApiConfig.token_env_var`). |
