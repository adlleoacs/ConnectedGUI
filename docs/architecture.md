# Data Manager — System Architecture

## 1. Overview

**Data Manager** is a modular PySide6 desktop application (`Python >=3.11`, `PySide6 >=6.12.0`) designed for local SQLite data management, asynchronous REST API integration, and interactive 3D scene visualization. The codebase implements a strict five-layer architecture separating UI presentation, application orchestration, domain rules, external data adapters, and cross-cutting infrastructure across Phases 1–9.

## 2. Layered Architecture

Each architectural layer is organized as a top-level Python package at the repository root:

| Layer | Package | Primary Responsibility |
| --- | --- | --- |
| **Presentation** | `presentation/` | PySide6 windows, navigation widgets, views (including the `QtQuick3D` 3D viewport), QML scenes, dialogs, `QDataWidgetMapper` detail panels, Qt Model/View adapters, and `QThread`/`QThreadPool` workers. |
| **Application** | `application/` | Use-case services (`RecordService`, `RemoteItemService`, `SceneProjectionService`), multi-step workflows (`DataSyncWorkflow`), repository/gateway protocols, exceptions, and immutable DTOs. |
| **Domain** | `domain/` | Core entities (`DataRecord`, `RemoteItem`), value objects (`RecordStatus`, `RecordPriority`, `TagSet`), business rules, and domain exceptions free of framework or I/O dependencies. |
| **Data Access** | `data_access/` | Concrete adapters for local SQLite persistence (`sqlite3`, WAL mode, schema migrations) and asynchronous REST API integration (`QNetworkAccessManager`). |
| **Infrastructure** | `infrastructure/` | Composition root (`DependencyContainer`), typed configuration (`ConfigManager`), rotating-file logging, and global exception handling. |

Supporting root modules and packages:
- `main.py`: Application entry point (`create_application()`, `main()`), invoked directly or via the `data-manager` console script defined in `pyproject.toml`.
- `packaging/`: Distribution helper (`build.py`) and packaging guide (`README.md`) for editable installs, wheels, and `pyside6-deploy` bundles.
- `tests/`: Automated `unit/`, `integration/`, and `gui/` test suites.

## 3. Strict Dependency Rules

Dependencies flow strictly inward toward `domain/` and `application/`, with `infrastructure/` acting as the composition root invoked by `main.py`. Compliance is enforced automatically via AST import inspection in `tests/unit/test_architecture_boundaries.py` (covering module prefixes such as `sqlite3` and `PySide6.QtNetwork`) and contract enforcement via `import-linter` (`pyproject.toml`).

### 3.1 Permitted Dependency Matrix & Layer Rings

Formal layer rings (`RING`) and permitted targets (`ALLOWED`) used by `tools/quality/analysis.py` to compute BCVI, SCVI, and Layer Dependency Compliance (`100.0%` compliant, `0` violations, `0` cycles):

| Layer (`RING`) | Permitted Internal Targets (`ALLOWED`) | Forbidden Targets |
| --- | --- | --- |
| **`domain/` (`0`)** | *(none)* | `application`, `data_access`, `presentation`, `infrastructure`, `PySide6`, `sqlite3` |
| **`application/` (`1`)** | `domain` | `data_access`, `presentation`, `infrastructure`, `PySide6`, `sqlite3` |
| **`presentation/` (`2`)** | `application` *(transitive `-> domain` via `application` permitted in `import-linter` via `allow_indirect_imports = true`)* | `data_access`, `infrastructure`, direct `domain`, `sqlite3`, `PySide6.QtNetwork` |
| **`data_access/` (`2`)** | `application`, `domain` | `presentation`, `infrastructure` |
| **`infrastructure/` (`3`)** | `application`, `domain`, `data_access` | `presentation` |
| **`main.py` (`4`)** | `infrastructure`, `presentation` | direct `domain`, direct `application`, direct `data_access` |

| From \ To | `presentation/` | `application/` | `domain/` | `data_access/` | `infrastructure/` |
| --- | :---: | :---: | :---: | :---: | :---: |
| **`presentation/`** | — | Allowed | Forbidden (direct) | Forbidden | Forbidden |
| **`application/`** | Forbidden | — | Allowed | Forbidden | Forbidden |
| **`domain/`** | Forbidden | Forbidden | — | Forbidden | Forbidden |
| **`data_access/`** | Forbidden | Allowed | Allowed | — | Forbidden |
| **`infrastructure/`** | Forbidden | Allowed | Allowed | Allowed | — |
| **`main.py` (Entry Point)** | Allowed | Forbidden (direct) | Forbidden (direct) | Forbidden (direct) | Allowed |

Key boundary constraints:
- `domain/` has zero dependencies on any other internal layer or PySide6 UI classes.
- `application/` depends only on `domain/` and the Python standard library; it defines protocol interfaces in `application/interfaces/` rather than importing concrete SQLite or REST implementations.
- `presentation/` interacts with `application/` via services, workflows, and DTOs (such as `ApplicationSettingsDto`, `RecordDto`, and `RemoteItemDto`) and never imports `data_access/` or `infrastructure/` directly.
- `data_access/` implements `application/interfaces/` using `domain/` entities and exceptions, without importing `presentation/` or `infrastructure/`.
- `infrastructure/` wires concrete SQLite and REST implementations in `DependencyContainer` and projects sanitized configuration into `ApplicationSettingsDto` for `presentation/`.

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

## 4. Module Inventory & Implementation Status (Phases 1–9)

### 4.1 Directory Structure

```text
.
├── application/
│   ├── dto/              # Immutable DTOs (RecordDto, RemoteItemDto, ApplicationSettingsDto, Scene*Dto)
│   ├── interfaces/       # RecordRepository, RemoteItemGateway, RequestHandle protocols
│   ├── services/         # RecordService, RemoteItemService, SceneProjectionService
│   ├── workflows/        # DataSyncWorkflow
│   └── exceptions.py     # ApplicationError hierarchy and domain error translation
├── data_access/
│   ├── integrations/
│   │   └── rest/         # QtRestClient, AuthStrategy implementations, mappers, RestItemRepository
│   └── persistence/
│       └── sqlite/       # SqliteConnectionManager, migrations (v001, v002), mappers, SqliteRecordRepository
├── domain/
│   ├── entities/         # DataRecord, RemoteItem
│   ├── exceptions/       # DomainError hierarchy
│   ├── rules/            # record_rules (normalization and invariant validation)
│   └── value_objects/    # RecordStatus, RecordPriority, TagSet
├── infrastructure/
│   ├── configuration/    # Typed config dataclasses and ConfigManager
│   ├── logging/          # Console and rotating-file logging setup
│   ├── dependency_container.py  # Composition root (DependencyContainer)
│   └── error_handling.py # Global sys.excepthook installation
├── packaging/
│   ├── build.py          # Wheel, editable, and pyside6-deploy helper
│   └── README.md         # Distribution and deployment guide
├── presentation/
│   ├── dialogs/          # RecordFormDialog, RecordDetailPanel, RemoteItemFormDialog
│   ├── models/           # RecordTableModel, RemoteItemTableModel, RecordFilterProxyModel, SceneObjectListModel, SceneGroupListModel, Scene3DBridge
│   ├── qml/              # QtQuick3D scene definitions (Scene3DView.qml)
│   ├── views/            # BaseView, DashboardView, LocalDataView, RestApiView, Visualization3DView, SettingsView
│   ├── widgets/          # NavigationSidebar, StatusIndicatorWidget
│   ├── windows/          # MainWindow
│   └── workers/          # LongRunningWorker, WorkerThreadController, FunctionRunnable, BackgroundTaskManager
├── tests/
│   ├── unit/             # Domain, application, infrastructure, scene projection, and AST boundary tests
│   ├── integration/      # SQLite WAL/migrations, REST client, and scale/reliability tests
│   └── gui/              # Offscreen pytest-qt view, window, 3D QtQuick3D, model, and worker tests
├── main.py               # Entry point and Composition Root bootstrap
├── pyproject.toml        # Build metadata, console script entry point, QML package-data, pytest config
├── requirements.txt
└── requirements-dev.txt
```

### 4.2 Implemented Components by Layer

All five application layers plus packaging are implemented and verified:

- **`domain/` (Implemented)**
  - `domain/entities/data_record.py`: `DataRecord` entity for local persistent records.
  - `domain/entities/remote_item.py`: `RemoteItem` entity for REST API resources.
  - `domain/value_objects/record_status.py`: `RecordStatus`, `RecordPriority`, and `TagSet` value objects.
  - `domain/rules/record_rules.py`: `normalize_code`, `normalize_tags`, `validate_data_record`, and `validate_remote_item` invariant enforcement.
  - `domain/exceptions/domain_errors.py`: `DomainError`, `DomainValidationError`, `EntityNotFoundError`, `DuplicateEntityError`, and `BusinessRuleViolationError`.

- **`application/` (Implemented)**
  - `application/dto/record_dto.py`: `RecordDto`, `CreateRecordRequest`, `UpdateRecordRequest`, `RecordQuery`, `PagedResult`, `RemoteItemDto`, `CreateRemoteItemRequest`, `UpdateRemoteItemRequest`, `PatchRemoteItemRequest`, and `OperationResult`.
  - `application/dto/scene_dto.py`: `SceneGroupDto`, `SceneObjectDto`, and `SceneSnapshotDto` immutable 3D spatial layout projections.
  - `application/dto/settings_dto.py`: `ApplicationSettingsDto` read-only settings projection (`app_name`, `app_version`, `database_path`, `rest_base_url`, `rest_timeout_ms`, `rest_auth_configured`, `log_level`, `log_file_path`).
  - `application/exceptions.py`: `ApplicationError`, `ValidationError`, `NotFoundError`, `ConflictError`, `DatabaseError`, `NetworkError`, and `translate_domain_error()`.
  - `application/interfaces/record_repository.py`: `RecordRepository` protocol.
  - `application/interfaces/remote_gateway.py`: `RequestHandle` and `RemoteItemGateway` protocols.
  - `application/services/record_service.py`: `RecordService` (CRUD, pagination, search/filtering, bulk operations).
  - `application/services/remote_item_service.py`: `RemoteItemService` (async REST operations, dynamic endpoint/base URL reconfiguration, request cancellation).
  - `application/services/scene_projection_service.py`: `SceneProjectionService` grouping records by category into non-overlapping group platforms and priority-scaled 3D coordinates, with `status`/`priority`/`category` color schemes, custom color/state overrides, and a 16-item built-in demo layout fallback (`_default_demo_records()`).
  - `application/workflows/data_sync_workflow.py`: `DataSyncWorkflow` (chunked sample data generation and JSON export workflows with progress and cancellation support).

- **`data_access/` (Implemented)**
  - **SQLite Persistence (`data_access/persistence/sqlite/`)**:
    - `connection.py`: `SqliteConnectionManager` (WAL journal mode, transaction context management, file and `:memory:` support).
    - `migrations/migrator.py`, `v001_initial_schema.py`, `v002_add_search_index.py`: `Migration` and `SqliteMigrator` applying schema v1 (`data_records` table + core indexes) and schema v2 (`idx_data_records_title` search index) idempotently with rollback on failure.
    - `repositories/sqlite_record_repository.py`: `SqliteRecordRepository` implementing `RecordRepository`.
    - `mappers.py`: `row_to_data_record` and `data_record_to_params`.
  - **REST Integration (`data_access/integrations/rest/`)**:
    - `client.py`: `QtRestClient` built on `QNetworkAccessManager` with timeouts and `CancellableRequestHandle`.
    - `authentication.py`: `AuthStrategy` protocol with `NoAuth`, `BearerTokenAuth`, `ApiKeyAuth`, `BasicAuth`, and `create_auth_strategy()`.
    - `repositories/rest_item_repository.py`: `RestItemRepository` implementing `RemoteItemGateway`.
    - `mappers.py`: `dict_to_remote_item` and `remote_item_to_dict`.

- **`presentation/` (Implemented)**
  - `windows/main_window.py`: `MainWindow` coordinating navigation (including the `visualization_3d` route), busy/status indicator state, non-modal error reporting, and clean worker shutdown.
  - `widgets/navigation_sidebar.py` & `widgets/status_indicator.py`: `NavigationSidebar` and `StatusIndicatorWidget`.
  - `views/`: `BaseView`, `DashboardView`, `LocalDataView`, `RestApiView`, `Visualization3DView` (with `_ensure_qtquick_graphics_api()` for `offscreen`/`minimal` Software fallback, toolbar camera/color/group controls, `QTreeWidget` hierarchy, inspector, and appearance overrides), and `SettingsView`.
  - `models/`: `RecordTableModel` (with incremental `fetchMore` pagination and granular updates), `RemoteItemTableModel`, `RecordFilterProxyModel`, and 3D QML models/bridge (`SceneObjectListModel`, `SceneGroupListModel`, `Scene3DBridge`).
  - `qml/Scene3DView.qml`: `QtQuick3D` `View3D` scene with dual `OrthographicCamera` (isometric) & `PerspectiveCamera`, orbit/pan/zoom input handling, `view3d.pick()` raycast mouse picking, group base plates, object geometries (`cube`, `cylinder`, `sphere`, `cone`), floating selection halo, technical HUD, and loading overlay.
  - `dialogs/`: `RecordFormDialog`, `RecordDetailPanel` (using `QDataWidgetMapper`), and `RemoteItemFormDialog`.
  - `workers/`: `CancellationToken`, `LongRunningWorker`, `WorkerThreadController`, `RunnableSignals`, `FunctionRunnable`, and `BackgroundTaskManager` for lifecycle-managed `QThread` and `QThreadPool` execution.

- **`infrastructure/` (Implemented)**
  - `configuration/settings.py`: `DatabaseConfig`, `RestApiConfig`, `LoggingConfig`, `UiConfig`, `AppConfig`, and `ConfigManager` (JSON config + `DATAMANAGER_*` env overrides + `get_rest_token()` + `to_settings_dto()`).
  - `logging/logger.py`: `ROOT_LOGGER_NAME = "datamanager"`, `LOG_FORMAT`, `configure_logging()` (console + UTF-8 `RotatingFileHandler`), `get_logger()`, and `shutdown_logging()`.
  - `error_handling.py`: `install_exception_hook()` for centralized uncaught exception logging and UI forwarding.
  - `dependency_container.py`: `DependencyContainer` wiring configuration, logging, SQLite migrations (`v001`–`v002`), `RecordService`, `DataSyncWorkflow`, `scene_projection_service` (`SceneProjectionService`), and lazy `RemoteItemService`, with clean resource shutdown.

- **`packaging/` & Entry Point (Implemented)**
  - `main.py`: `create_application()` (configuring `QQuick3D.idealSurfaceFormat(4)` on desktop platforms) and `main()`.
  - `pyproject.toml`: `setuptools` build backend, package discovery (`domain*`, `application*`, `data_access*`, `presentation*`, `infrastructure*`), `[tool.setuptools.package-data] presentation = ["qml/*.qml"]`, `main` module, and `[project.scripts]` entry point `data-manager = "main:main"`.
  - `packaging/build.py` & `packaging/README.md`: Automation and documentation for `--mode editable`, `--mode wheel`, and `--mode pyside6-deploy`.

## 5. Native PySide6 Technology Strategy

To keep `PySide6>=6.12.0` as the sole runtime dependency in `pyproject.toml` and `requirements.txt`, the UI, 3D visualization, and concurrency layers rely strictly on native Qt mechanisms:

- **Model/View Architecture (`presentation/models/`, `presentation/views/`)**: `RecordTableModel`, `RemoteItemTableModel`, `RecordFilterProxyModel`, `SceneObjectListModel`, and `SceneGroupListModel` pair with `QTableView`, `QDataWidgetMapper` (`RecordDetailPanel`), and `QtQuick3D` `Repeater3D` delegates for incremental updates without unnecessary model resets.
- **Signals & Slots**: Views, `MainWindow`, `QtRestClient`, `Scene3DBridge`, and background workers communicate exclusively via typed Qt `Signal` / `Slot` connections.
- **3D Rendering (`PySide6.QtQuick3D` + `QQuickWidget`)**: `Visualization3DView` embeds `presentation/qml/Scene3DView.qml` inside a `QQuickWidget`, binding `SceneObjectListModel`, `SceneGroupListModel`, and `Scene3DBridge` as QML context properties for hardware-accelerated desktop 3D rendering and `Software` rasterization under headless QPA platforms.
- **Background Concurrency (`QThread` / `QThreadPool` in `presentation/workers/`)**: `LongRunningWorker` / `WorkerThreadController` (`QThread`) and `FunctionRunnable` (`QThreadPool`), coordinated by `BackgroundTaskManager`, offload sample generation, JSON export, async queries, and 3D scene projection (`refresh_async()`) off the GUI thread with cooperative `CancellationToken` support.
- **Asynchronous Networking (`QNetworkAccessManager`)**: `QtRestClient` executes non-blocking HTTP CRUD requests (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`) on Qt's event loop with configurable timeouts (`RestApiConfig.timeout_ms`) and per-request cancellation via `CancellableRequestHandle`.

## 6. Architectural Decision Records (ADRs)

### ADR-001: Top-Level Layer Packages at Repository Root
- **Status**: Accepted
- **Context**: A desktop application needs clear package boundaries and straightforward test imports without complex packaging overhead during early incremental phases.
- **Decision**: Place the five architectural layers (`presentation/`, `application/`, `domain/`, `data_access/`, `infrastructure/`) directly at the repository root and configure `[tool.pytest.ini_options] pythonpath = ["."]` in `pyproject.toml`.
- **Consequences**: Imports are concise and uniform across application code, packaging (`setuptools`), and tests, and AST boundary checks inspect top-level directories directly.

### ADR-002: Generic Reusable Domain (`DataRecord` / `RemoteItem`) for Phases 2–5
- **Status**: Accepted
- **Context**: Early phases require end-to-end persistence, REST integration, synchronization workflows, and UI Model/View wiring before committing to narrow domain-specific schemas.
- **Decision**: Model the core domain around generic, well-typed entities—`DataRecord` for local persistent records and `RemoteItem` for external REST resources—alongside shared validation rules (`record_rules`) and value objects (`RecordStatus`, `RecordPriority`, `TagSet`).
- **Consequences**: Enabled SQLite repositories, REST gateways, sync workflows, and Qt table models to be implemented and verified cleanly across Phases 2–6.

### ADR-003: AST-Based Automated Layer Dependency Boundary Verification
- **Status**: Accepted
- **Context**: Manual code review alone cannot reliably prevent accidental cross-layer imports as features grow.
- **Decision**: Enforce the layer dependency matrix in `tests/unit/test_architecture_boundaries.py` using Python's built-in `ast` module to parse all package imports and fail tests on any forbidden cross-layer dependency.
- **Consequences**: Architectural boundaries remain continuously and deterministically verified on every test run with zero external static-analysis dependencies.

### ADR-004: Non-Secret JSON Configuration with Environment-Variable Credential Lookup
- **Status**: Accepted
- **Context**: Desktop users need persistent local preferences (database path, REST base URL, logging level, window geometry) without risking plaintext API secrets being committed to version control or written into user config files.
- **Decision**: Store only non-secret configuration in `config/settings.json` via `ConfigManager.save()`, read the REST authentication token exclusively from the environment variable named by `RestApiConfig.token_env_var` (default: `DATAMANAGER_REST_API_TOKEN`) via `ConfigManager.get_rest_token()`, and pass only `ApplicationSettingsDto` (with `rest_auth_configured: bool`) to the Presentation layer.
- **Consequences**: Secret tokens never touch JSON configuration files or UI state objects, while Presentation can still display whether authentication is configured.

### ADR-005: Native `PySide6.QtQuick3D` + QML via `QQuickWidget` for 3D Visualization
- **Status**: Accepted
- **Context**: Section 10 requires an interactive 3D spatial visualization module with isometric and perspective cameras, mouse picking, dynamic SQLite synchronization, and headless testability without introducing third-party 3D/OpenGL dependencies.
- **Decision**: Implement the 3D scene using native `PySide6.QtQuick3D` (`presentation/qml/Scene3DView.qml`) embedded inside a `QQuickWidget` (`Visualization3DView`), backed by Python `QAbstractListModel` adapters (`SceneObjectListModel`, `SceneGroupListModel`) and `Scene3DBridge`. Configure `QSurfaceFormat.setDefaultFormat(QQuick3D.idealSurfaceFormat(4))` on desktop displays in `main.py` and fall back to `QSGRendererInterface.GraphicsApi.Software` via `_ensure_qtquick_graphics_api()` when `QGuiApplication.platformName()` is `offscreen` or `minimal`.
- **Consequences**: Preserves the zero-extra-dependency runtime strategy (`PySide6>=6.12.0`), keeps layout computation cleanly separated in `application/services/scene_projection_service.py`, and enables deterministic `pytest-qt` QML/3D verification in headless CI environments.
