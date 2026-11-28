# Data Manager — System Architecture

## 1. Overview

**Data Manager** is a modular PySide6 desktop application (`Python >=3.11`, `PySide6 >=6.12.0`) designed for local SQLite data management and REST API integration. The codebase follows a strict five-layer architecture that separates UI concerns, application orchestration, domain rules, external data adapters, and cross-cutting infrastructure.

## 2. Layered Architecture

The repository organizes each architectural layer as a top-level Python package at the project root:

| Layer | Package | Primary Responsibility |
| --- | --- | --- |
| **Presentation** | `presentation/` | PySide6 windows, views, reusable widgets, dialogs, Qt Model/View adapters, and background Qt workers. |
| **Application** | `application/` | Use-case services, multi-step workflows, repository/gateway interfaces, and immutable DTO projections. |
| **Domain** | `domain/` | Core entities, value objects, business rules/invariants, and domain exceptions free of framework or I/O dependencies. |
| **Data Access** | `data_access/` | Concrete adapters for local SQLite persistence (`sqlite3` + migrations) and external REST API integration. |
| **Infrastructure** | `infrastructure/` | Composition root (`DependencyContainer`), typed configuration (`ConfigManager`), rotating-file logging, and global exception handling. |

## 3. Strict Dependency Rules

Dependencies flow strictly inward toward `domain/` and `application/`, with `infrastructure/` acting as the composition root invoked by the application entry point (`main.py`).

### 3.1 Dependency Matrix

| From \ To | `presentation/` | `application/` | `domain/` | `data_access/` | `infrastructure/` |
| --- | :---: | :---: | :---: | :---: | :---: |
| **`presentation/`** | — | Allowed | Allowed | Forbidden | Forbidden |
| **`application/`** | Forbidden | — | Allowed | Forbidden | Forbidden |
| **`domain/`** | Forbidden | Forbidden | — | Forbidden | Forbidden |
| **`data_access/`** | Forbidden | Allowed | Allowed | — | Forbidden |
| **`infrastructure/`** | Forbidden | Allowed | Allowed | Allowed | — |
| **`main.py` (Entry Point)** | Allowed | Allowed | Forbidden (direct) | Forbidden (direct) | Allowed |

Key boundary constraints:
- `domain/` has zero dependencies on any other internal layer or PySide6 UI classes.
- `application/` depends only on `domain/` and the Python standard library; it defines abstract interfaces in `application/interfaces/` rather than importing concrete SQLite or REST implementations.
- `presentation/` interacts with `application/` via services and read-only DTOs (such as `ApplicationSettingsDto`) and never imports `data_access/` or `infrastructure/` directly.
- `data_access/` implements `application/interfaces/` using `domain/` entities and exceptions, without importing `presentation/` or `infrastructure/`.
- `infrastructure/` wires concrete dependencies in `DependencyContainer` and projects sanitized configuration into `ApplicationSettingsDto` for `presentation/`.

### 3.2 Architecture Diagram

```mermaid
flowchart TD
    ENTRY["Entry Point (main.py)"]
    PRES["Presentation Layer (presentation/)"]
    APP["Application Layer (application/)"]
    DOM["Domain Layer (domain/)"]
    DATA["Data Access Layer (data_access/)"]
    INFRA["Infrastructure and Composition Root (infrastructure/)"]

    ENTRY --> PRES
    ENTRY --> INFRA
    ENTRY --> APP

    PRES --> APP
    PRES --> DOM
    APP --> DOM
    DATA --> APP
    DATA --> DOM
    INFRA --> APP
    INFRA --> DOM
    INFRA --> DATA
```

## 4. Module Responsibilities & Phase 1 Implemented Components

### 4.1 Directory Structure

```text
.
├── application/
│   ├── dto/              # Immutable data transfer objects (ApplicationSettingsDto)
│   ├── interfaces/       # Abstract repository and gateway contracts
│   ├── services/         # Application use-case services
│   └── workflows/        # Multi-step orchestration workflows
├── data_access/
│   ├── integrations/
│   │   └── rest/
│   │       └── repositories/  # REST repository implementations (Phases 2-4)
│   └── persistence/
│       └── sqlite/
│           ├── migrations/    # SQLite schema migrations (Phase 3)
│           └── repositories/  # SQLite repository implementations (Phase 3)
├── domain/
│   ├── entities/         # Core domain entities (Phase 2)
│   ├── exceptions/       # Domain-specific exceptions (Phase 2)
│   ├── rules/            # Business rules and invariants (Phase 2)
│   └── value_objects/    # Immutable value objects (Phase 2)
├── infrastructure/
│   ├── configuration/    # Typed config dataclasses and ConfigManager
│   ├── logging/          # Console and rotating-file logging setup
│   ├── dependency_container.py  # Composition root (DependencyContainer)
│   └── error_handling.py # Global sys.excepthook installation
├── presentation/
│   ├── dialogs/          # Modal and non-modal dialogs
│   ├── models/           # Qt Model/View data models and proxy models
│   ├── views/            # Application views
│   ├── widgets/          # Reusable presentation widgets
│   ├── windows/          # Main application windows
│   └── workers/          # Background Qt worker implementations
├── tests/
│   ├── unit/             # Unit and AST boundary verification tests
│   ├── integration/      # Persistence and REST integration tests
│   └── gui/              # PySide6 / pytest-qt GUI tests
├── pyproject.toml
├── requirements.txt
└── requirements-dev.txt
```

### 4.2 Phase 1 Implemented Components

The following modules and symbols are implemented in the Phase 1 foundation:

- **`application/dto/settings_dto.py`**
  - `ApplicationSettingsDto`: Frozen, slotted dataclass (`app_name`, `app_version`, `database_path`, `rest_base_url`, `rest_timeout_ms`, `rest_auth_configured`, `log_level`, `log_file_path`) providing a read-only projection of settings to `presentation/` without exposing credentials.
- **`infrastructure/configuration/settings.py`**
  - Typed configuration dataclasses (`DatabaseConfig`, `RestApiConfig`, `LoggingConfig`, `UiConfig`, `AppConfig`).
  - `ConfigManager`: Loads defaults, overlays JSON from `config/settings.json` (`DEFAULT_CONFIG_PATH`) when present, applies environment variable overrides (`DATAMANAGER_DB_PATH`, `DATAMANAGER_REST_BASE_URL`, `DATAMANAGER_LOG_LEVEL`), persists non-secret configuration via `save()`, resolves the REST token from `os.environ` via `get_rest_token()`, and constructs `ApplicationSettingsDto` via `to_settings_dto()`.
- **`infrastructure/logging/logger.py`**
  - Root logger constants `ROOT_LOGGER_NAME = "datamanager"` and `LOG_FORMAT`.
  - `configure_logging(config: LoggingConfig)`: Idempotently attaches a `StreamHandler(sys.stderr)` and a UTF-8 `RotatingFileHandler` (default `logs/datamanager.log`, `max_bytes=1_048_576`, `backup_count=5`).
  - `get_logger(name: str = "")` and `shutdown_logging()`.
- **`infrastructure/error_handling.py`**
  - `install_exception_hook(logger, on_error=None)`: Installs a global `sys.excepthook` that preserves `KeyboardInterrupt` handling, logs uncaught exceptions, and optionally invokes an `ErrorCallback` (`Callable[[str, str], None]`) for UI error reporting.
- **`infrastructure/dependency_container.py`**
  - `DependencyContainer`: Composition root managing `initialize()`, `shutdown()`, `get_settings_dto()`, and validated access to `config`, `logger`, and `is_initialized`.

## 5. Native PySide6 Technology Strategy

To minimize external runtime dependencies (`PySide6>=6.12.0` is the sole entry in `requirements.txt`), the presentation and async execution layers rely on native Qt primitives:

- **Model/View Architecture (`presentation/models/`, `presentation/views/`)**: Tabular and hierarchical datasets use `QAbstractTableModel` and `QSortFilterProxyModel` paired with `QTableView` so sorting, filtering, and large-dataset rendering stay decoupled from business logic.
- **Signals & Slots**: Widgets, windows, and background workers communicate exclusively through typed Qt `Signal` / `Slot` connections, avoiding tight coupling or direct thread-unsafe widget manipulation.
- **Background Concurrency (`QThread` / `QThreadPool` in `presentation/workers/`)**: Blocking SQLite operations and multi-step synchronization workflows run off the GUI thread using `QThreadPool` (`QRunnable`) or dedicated `QThread` workers, emitting progress, completion, and error signals back to the main event loop.
- **Asynchronous Networking (`QNetworkAccessManager`)**: REST API communication under `data_access/integrations/rest/` is designed around Qt's event-driven `QNetworkAccessManager` and `QNetworkReply`, integrating natively with Qt's event loop, timeouts (`RestApiConfig.timeout_ms`), and TLS stack without requiring third-party HTTP packages.

## 6. Architectural Decision Records (ADRs)

### ADR-001: Top-Level Layer Packages at Repository Root
- **Status**: Accepted
- **Context**: A desktop application needs clear package boundaries and straightforward test imports without complex packaging overhead during early incremental phases.
- **Decision**: Place the five architectural layers (`presentation/`, `application/`, `domain/`, `data_access/`, `infrastructure/`) directly at the repository root and configure `[tool.pytest.ini_options] pythonpath = ["."]` in `pyproject.toml`.
- **Consequences**: Imports are concise and uniform across application code and tests (`from application.dto.settings_dto import ApplicationSettingsDto`), and static boundary checks can inspect top-level directories directly.

### ADR-002: Generic Reusable Domain (`DataRecord` / `RemoteItem`) for Phases 2–5
- **Status**: Accepted
- **Context**: Early phases require end-to-end persistence, REST integration, synchronization workflows, and UI Model/View wiring before committing to narrow domain-specific schemas.
- **Decision**: Model the initial core domain around generic, well-typed entities—`DataRecord` for local persistent records and `RemoteItem` for external REST resources—alongside shared validation rules and mapping contracts across Phases 2–5.
- **Consequences**: Allows SQLite repositories, REST gateways, sync workflows, and Qt table models to be built and verified incrementally while keeping domain-specific specialization additive in later phases.

### ADR-003: AST-Based Automated Layer Dependency Boundary Verification
- **Status**: Accepted
- **Context**: Manual code review alone cannot reliably prevent accidental cross-layer imports (for example, `presentation/` importing `data_access/` or `domain/` importing `PySide6`) as features grow.
- **Decision**: Implement automated unit tests using Python's built-in `ast` module under `tests/unit/` to parse import statements across every layer package and fail CI/pytest runs whenever a forbidden dependency edge is introduced.
- **Consequences**: Architectural boundaries are continuously and deterministically verified on every test run with zero external static-analysis dependencies.

### ADR-004: Non-Secret JSON Configuration with Environment-Variable Credential Lookup
- **Status**: Accepted
- **Context**: Desktop users need persistent local preferences (database path, REST base URL, logging level, window geometry) without risking plaintext API secrets being committed to version control or written into user config files.
- **Decision**: Store only non-secret configuration in `config/settings.json` via `ConfigManager.save()`, read the REST authentication token exclusively from the environment variable named by `RestApiConfig.token_env_var` (default: `DATAMANAGER_REST_API_TOKEN`) via `ConfigManager.get_rest_token()`, and pass only `ApplicationSettingsDto` (with `rest_auth_configured: bool`) to the Presentation layer.
- **Consequences**: Secret tokens never touch JSON configuration files or UI state objects, while Presentation can still display whether authentication is configured.
