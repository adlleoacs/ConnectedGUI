# Data Manager — Development Tracking

> Centralized development tracking record (Section 9.6).

## 1. Current Status

- **Project**: `data-manager` (`Data Manager` v`0.1.0`)
- **Current Phase**: `Phase 6 — Background Processing (In Progress)`
- **Target Runtime**: Python `>=3.11`, `PySide6 >=6.12.0`
- **Next Checkpoint**: `Phase 6 — Background Workers & Progress/Cancellation`

## 2. Requirements Traceability Matrix

### 2.1 Functional Requirements (`FR-01`–`FR-05`)

| ID | Requirement | Target Phases | Architectural Layer(s) | Status |
| --- | --- | --- | --- | --- |
| **FR-01** | Application shell, composition root, typed JSON/env configuration, rotating-file logging, and settings summary projection (`ApplicationSettingsDto`). | Phase 1 | `infrastructure/`, `application/dto/`, `presentation/`, `main.py` | Completed (Checkpoint 1) |
| **FR-02** | Local SQLite record management (schema migrations, CRUD operations, search/filter, and persistence repository contracts for `DataRecord`). | Phases 2–3 | `domain/`, `application/`, `data_access/persistence/sqlite/` | Completed (Checkpoint 3) |
| **FR-03** | REST API integration for retrieving and pushing `RemoteItem` resources using `QNetworkAccessManager` with token auth from `DATAMANAGER_REST_API_TOKEN`. | Phases 2, 4 | `domain/`, `application/`, `data_access/integrations/rest/` | Completed (Checkpoint 4) |
| **FR-04** | Data management UI: Qt Model/View presentation, filtering, sorting, pagination, forms, deletion confirmation, and manual refresh. | Phases 5–6 | `presentation/`, `application/workflows/`, `application/services/` | Completed (Checkpoint 5; Background offload in Phase 6) |
| **FR-05** | Centralized error handling, background workers (`QThread` / `QThreadPool`), and user-facing error/status notifications. | Phases 1, 6–7 | `presentation/`, `infrastructure/error_handling.py` | In Progress (Foundation Complete) |

### 2.2 Non-Functional Requirements (`NFR-01`–`NFR-05`)

| ID | Requirement | Verification Strategy | Target Phases | Status |
| --- | --- | --- | --- | --- |
| **NFR-01** | **Strict Layer Separation**: Enforce allowed import edges across `presentation/`, `application/`, `domain/`, `data_access/`, and `infrastructure/`. | Automated `ast`-based import boundary tests in `tests/unit/` (ADR-003). | Phase 1+ | Verified (Phase 1) |
| **NFR-02** | **Non-Blocking UI Thread**: Keep database, REST, and sync I/O off the Qt main thread via `QThread`/`QThreadPool` and `QNetworkAccessManager`. | Worker unit/integration tests and GUI responsiveness checks. | Phases 4–6 | Planned |
| **NFR-03** | **Credential & Secret Hygiene**: Never persist REST tokens in `config/settings.json`; read `DATAMANAGER_REST_API_TOKEN` from environment and expose only `rest_auth_configured: bool` to Presentation. | Unit tests on `ConfigManager` and `ApplicationSettingsDto` (ADR-004). | Phase 1 | Verified |
| **NFR-04** | **Observability & Crash Safety**: Idempotent console + `RotatingFileHandler` logging (`logs/datamanager.log`) and global `sys.excepthook` error routing. | Unit tests on `configure_logging` and `install_exception_hook`. | Phase 1 | Verified |
| **NFR-05** | **Headless CI Testability**: Run unit, integration, and `pytest-qt` GUI suites headless via `QT_QPA_PLATFORM=offscreen venv/bin/pytest -v`. | Pytest execution in `tests/unit/`, `tests/integration/`, `tests/gui/`. | Phase 1+ | Verified (Phase 1) |

## 3. Incremental Roadmap & Checkpoints (Phases 1–8)

| Phase | Name | Scope & Checkpoint Exit Criteria | Status |
| --- | --- | --- | --- |
| **Phase 1** | **Foundation** | Package skeleton, `pyproject.toml`, `ApplicationSettingsDto`, `ConfigManager`, `DependencyContainer`, rotating-file logger, global `sys.excepthook`, main window shell + `main.py`, architecture docs, and Checkpoint 1 AST/unit/GUI tests. | **Completed** (Checkpoint 1 Passed) |
| **Phase 2** | **Domain and Application** | Core entities (`DataRecord`, `RemoteItem`), value objects, business rules, domain exceptions, repository/gateway interfaces, application services, workflows, and unit tests. | **Completed** (Checkpoint 2 Passed: 114 passed) |
| **Phase 3** | **SQLite Integration** | SQLite connection management, schema migrations (`data_access/persistence/sqlite/migrations/`), concrete `DataRecord` repository, and persistence integration tests. | **Completed** (Checkpoint 3 Passed) |
| **Phase 4** | **REST Integration** | `QNetworkAccessManager`-based REST client, auth strategies (`Bearer`, `API Key`, `Basic`), timeout/error mapping, and `RemoteItem` gateway tests. | **Completed** (Checkpoint 4 Passed: 129 passed total) |
| **Phase 5** | **Data Presentation** | `QAbstractTableModel` / `QSortFilterProxyModel` models, `QTableView`, `QDataWidgetMapper` detail form, CRUD dialogs, pagination, and interactive views. | **Completed** (Checkpoint 5 Passed: 142 passed total) |
| **Phase 6** | **Background Processing** | `QThread`/`QObject` workers and `QThreadPool`/`QRunnable` task manager with progress reporting, cancellation, and safe shutdown. | **In Progress** |
| **Phase 7** | **Testing and Reliability** | Expanded unit, integration, and GUI tests covering DB/REST failures, large datasets (5,000+ rows), concurrency, and full boundary compliance. | Planned |
| **Phase 8** | **Packaging** | Installable `pyproject.toml` packaging, CWD-independent execution, build helper script, and verified external execution smoke test. | Planned |

## 4. Phase 1 Agent Assignments, Deliverables & Integration Status

| Agent | Assigned Deliverables | Observed / Integration Status |
| --- | --- | --- |
| **Orchestrator** | Repository layer skeleton (`presentation/`, `application/`, `domain/`, `data_access/`, `infrastructure/`, `tests/`), `pyproject.toml`, `requirements.txt`, `requirements-dev.txt`, `application/dto/settings_dto.py`, `infrastructure/configuration/settings.py`, `infrastructure/logging/logger.py`, `infrastructure/error_handling.py`, `infrastructure/dependency_container.py`. | **Completed & Integrated** |
| **GUI Agent** | `BaseView`, `NavigationSidebar`, `StatusIndicatorWidget`, `DashboardView`, `LocalDataView`, `RestApiView`, `SettingsView`, `MainWindow`, and `main.py`. | **Completed & Integrated** |
| **Documentation Agent** | `docs/architecture.md`, `docs/development_tracking.md`, and `README.md`. | **Completed & Integrated** |
| **Testing Agent** | Phase 1 unit tests (`ConfigManager`, `DependencyContainer`, `logger`, `error_handling`, AST boundaries) and offscreen `pytest-qt` `MainWindow` tests. | **Completed & Verified (28 passed)** |

### 4.1 Phase 1 Architectural Decision Records

| ADR ID | Title | Status |
| --- | --- | --- |
| **ADR-001** | Top-level layer packages at repository root | Accepted |
| **ADR-002** | Generic reusable domain (`DataRecord` / `RemoteItem`) for Phases 2–5 | Accepted |
| **ADR-003** | AST-based automated layer dependency boundary verification | Accepted |
| **ADR-004** | Non-secret JSON configuration with environment-variable credential lookup (`DATAMANAGER_REST_API_TOKEN`) | Accepted |

## 5. Test Results

- **Checkpoint 1 Status**: **Passed (28 passed in 0.25s)** + offscreen `main.py` startup/shutdown smoke check (`SMOKE_EXIT: 0`).
- **Command**:
  ```bash
  QT_QPA_PLATFORM=offscreen venv/bin/pytest -v
  ```
- **Test Suites**:
  - `tests/unit/` — 21 passed (`test_architecture_boundaries.py`: 7, `test_configuration.py`: 5, `test_dependency_container.py`: 3, `test_error_handling.py`: 3, `test_logging.py`: 3).
  - `tests/gui/` — 7 passed (`test_main_window.py`: 7).
  - `tests/integration/` — Planned for Phases 3–4.

## 6. Next Checkpoint

- **Checkpoint Target**: **Phase 2 — Domain and Application**
- **Prerequisites to Pass Phase 2**:
  1. Implement `domain/` entities, value objects, rules, and exceptions with zero external framework imports.
  2. Implement `application/` exceptions, DTOs, `RecordRepository`/`RemoteItemGateway` protocols, `RecordService`, `RemoteItemService`, and `DataSyncWorkflow`.
  3. Add unit tests for Domain and Application layers using in-memory fakes and verify passing `pytest -v`.
