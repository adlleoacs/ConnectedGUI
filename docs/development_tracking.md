# Data Manager — Development Tracking

> Centralized development tracking record (Section 9.6).

## 1. Current Status

- **Project**: `data-manager` (`Data Manager` v`0.1.0`)
- **Current Phase**: `Phase 9 (Section 10) — 3D Visualization Module (Completed — All Phases 1–9 Verified)`
- **Target Runtime**: Python `>=3.11`, `PySide6 >=6.12.0`
- **Next Checkpoint**: `Release / Deployment Ready`

## 2. Requirements Traceability Matrix

### 2.1 Functional Requirements (`FR-01`–`FR-05`)

| ID | Requirement | Target Phases | Architectural Layer(s) | Status |
| --- | --- | --- | --- | --- |
| **FR-01** | Application shell, composition root (`DependencyContainer`), typed JSON/env configuration (`ConfigManager`), rotating-file logging, and settings summary projection (`ApplicationSettingsDto`). | Phase 1 | `infrastructure/`, `application/dto/`, `presentation/`, `main.py` | **Completed / Verified** |
| **FR-02** | Local SQLite record management: schema migrations (`v001`, `v002`), WAL connection management, CRUD operations, search/filter, and `RecordRepository` / `RecordService` contracts for `DataRecord`. | Phases 2–3 | `domain/`, `application/`, `data_access/persistence/sqlite/` | **Completed / Verified** |
| **FR-03** | Asynchronous REST API integration for retrieving, creating, updating, patching, and deleting `RemoteItem` resources using `QtRestClient` (`QNetworkAccessManager`), `AuthStrategy`, and `DATAMANAGER_REST_API_TOKEN`. | Phases 2, 4 | `domain/`, `application/`, `data_access/integrations/rest/` | **Completed / Verified** |
| **FR-04** | Multi-step workflows (`DataSyncWorkflow`) for chunked sample record generation and JSON export with progress reporting and cooperative cancellation. | Phase 5 | `application/workflows/`, `application/services/` | **Completed / Verified** |
| **FR-05** | Responsive PySide6 Model/View data grids (`RecordTableModel`, `RemoteItemTableModel`, `RecordFilterProxyModel`, `RecordDetailPanel`), non-blocking `QThread`/`QThreadPool` workers (`BackgroundTaskManager`), and non-modal error/status notifications. | Phases 1, 6–7 | `presentation/`, `infrastructure/error_handling.py` | **Completed / Verified** |

### 2.2 Non-Functional Requirements (`NFR-01`–`NFR-05`)

| ID | Requirement | Verification Strategy | Target Phases | Status |
| --- | --- | --- | --- | --- |
| **NFR-01** | **Strict Layer Separation**: Enforce allowed import edges across `presentation/`, `application/`, `domain/`, `data_access/`, and `infrastructure/`. | Automated `ast`-based import boundary tests in `tests/unit/test_architecture_boundaries.py` (ADR-003). | Phase 1+ | **Completed / Verified** |
| **NFR-02** | **Non-Blocking UI Thread**: Keep database, bulk workflows, and REST I/O off the Qt main thread via `LongRunningWorker`/`WorkerThreadController`, `FunctionRunnable`, `BackgroundTaskManager`, and `QNetworkAccessManager`. | Verified in `tests/gui/test_workers.py` and `tests/gui/test_rest_api_view.py`. | Phases 4–7 | **Completed / Verified** |
| **NFR-03** | **Credential & Secret Hygiene**: Never persist REST tokens in `config/settings.json`; read `DATAMANAGER_REST_API_TOKEN` from environment and expose only `rest_auth_configured: bool` to Presentation. | Verified in `tests/unit/test_configuration.py` (ADR-004). | Phase 1 | **Completed / Verified** |
| **NFR-04** | **Observability & Crash Safety**: Idempotent console + `RotatingFileHandler` logging (`logs/datamanager.log`) and global `sys.excepthook` error routing to `MainWindow.show_error()`. | Verified in `tests/unit/test_logging.py`, `tests/unit/test_error_handling.py`, and `tests/integration/test_reliability_and_scale.py`. | Phase 1, 7 | **Completed / Verified** |
| **NFR-05** | **Headless CI & Packaging Readiness**: Full `pytest` + `pytest-qt` execution under `QT_QPA_PLATFORM=offscreen` plus wheel/console-script packaging (`data-manager`, including `presentation/qml/*.qml`). | Verified via `QT_QPA_PLATFORM=offscreen venv/bin/pytest -v` (**164 passed**) and wheel/external CWD launch smoke check. | Phases 1–9 | **Completed / Verified** |

### 2.3 Section 10 — 3D Visualization Functional Requirements (`FR-3D-01`–`FR-3D-13`)

| ID | Requirement | Implementation & Verification | Status |
| --- | --- | --- | --- |
| **FR-3D-01** | Dedicated **3D Visualization** tab and sidebar navigation route (`visualization_3d`) in `MainWindow`. | `MainWindow.visualization_3d_view`, `NavigationSidebar`, `DependencyContainer.scene_projection_service`. | **Completed / Verified** |
| **FR-3D-02** | Category-grouped non-overlapping 3D spatial layout (`SceneGroupDto`, `SceneObjectDto`, `SceneSnapshotDto`). | `SceneProjectionService.build_scene()` verified in `test_build_scene_groups_by_category_and_avoids_overlap`. | **Completed / Verified** |
| **FR-3D-03** | Priority-driven 3D primitive geometry (`cube`, `cylinder`, `cone`; plus `sphere` in QML) and floor-aligned Y elevation. | `SceneProjectionService._PRIORITY_GEOMETRY` & `Scene3DView.qml` verified in `test_build_scene_priority_geometry_scale_and_floor_alignment`. | **Completed / Verified** |
| **FR-3D-04** | Built-in 16-object / 4-group modular demo layout when SQLite is empty, transitioning dynamically to live SQLite records when populated. | `SceneProjectionService.load_scene()` & `_default_demo_records()` verified in `test_load_scene_demo_fallback_and_live_record_service` and `test_visualization_3d_dynamic_sqlite_refresh_and_refresh_async`. | **Completed / Verified** |
| **FR-3D-05** | Dual projection camera rig (`OrthographicCamera` isometric default + `PerspectiveCamera`) with runtime switching. | `Scene3DView.qml`, `Scene3DBridge.setCameraMode()`, and `projection_combo` verified in `test_visualization_3d_camera_mode_orbit_zoom_pan_presets_and_reset`. | **Completed / Verified** |
| **FR-3D-06** | Interactive orbit, pan, zoom, grid toggle, and preset camera views (`Reset Camera`, `Top View`, `Zoom In`, `Zoom Out`). | `Scene3DView.qml` (`MouseArea`, `WheelHandler`) and `Scene3DBridge` (`orbit`, `pan`, `zoom`, `applyPresetView`, `resetCamera`, `setGridVisible`). | **Completed / Verified** |
| **FR-3D-07** | Raycast mouse picking (`view3d.pick()`) for 3D objects and group platforms, background click deselection, and floating selection halo. | `Scene3DView.qml` (`objectIdRole`, `groupIdRole`, selection halo disc) and `Scene3DBridge` (`selectObject`, `selectGroup`, `clearSelection`). | **Completed / Verified** |
| **FR-3D-08** | QML-bound `QAbstractListModel` adapters emitting granular `dataChanged` signals for selection and appearance changes without full model resets. | `SceneObjectListModel`, `SceneGroupListModel`, and `Scene3DBridge` verified in `test_visualization_3d_selection_models_emit_data_changed_and_populate_inspector`. | **Completed / Verified** |
| **FR-3D-09** | Synchronized `QTreeWidget` scene hierarchy, group selector combo, and `Selected Object` inspector panel. | `Visualization3DView.hierarchy_tree`, `group_combo`, and `inspector_fields` (`code`, `title`, `group`, `status`, `priority`, `geometry`, `coordinates`, `visual_state`, `tags`, `description`, `source`). | **Completed / Verified** |
| **FR-3D-10** | Configurable color schemes (`status`, `priority`, `category`) plus per-object custom color (`QColorDialog`) and visual state overrides (`normal`, `highlighted`, `warning`, `muted`). | `Visualization3DView` (`color_scheme_combo`, `set_object_custom_color`, `set_object_visual_state`, `reset_object_appearance`) verified in `test_visualization_3d_color_schemes_and_appearance_overrides`. | **Completed / Verified** |
| **FR-3D-11** | Non-blocking asynchronous 3D scene projection with QML HUD loading overlay. | `Visualization3DView.refresh_async()` via `BackgroundTaskManager.run_in_pool()` and `bridge.isLoading` overlay verified in `test_visualization_3d_dynamic_sqlite_refresh_and_refresh_async`. | **Completed / Verified** |
| **FR-3D-12** | Headless CI `offscreen`/`minimal` `Software` graphics fallback alongside `QQuick3D.idealSurfaceFormat(4)` on desktop displays. | `_ensure_qtquick_graphics_api()` in `visualization_3d_view.py` and `main.py` verified in `test_visualization_3d_view_loads_qml_ready_without_errors`. | **Completed / Verified** |
| **FR-3D-13** | Distribution packaging of QML assets and full automated unit + `pytest-qt` test coverage. | `pyproject.toml` (`presentation = ["qml/*.qml"]`), `tests/unit/test_scene_projection_service.py`, and `tests/gui/test_visualization_3d_view.py`. | **Completed / Verified** |

## 3. Incremental Roadmap & Checkpoints (Phases 1–9)

| Phase | Name | Scope & Checkpoint Exit Criteria | Status |
| --- | --- | --- | --- |
| **Phase 1** | **Foundation** | Package skeleton, `pyproject.toml`, `ApplicationSettingsDto`, `ConfigManager`, `DependencyContainer`, rotating-file logger, global `sys.excepthook`, and initial docs. | **Completed** |
| **Phase 2** | **Domain and Application** | Core entities (`DataRecord`, `RemoteItem`), value objects (`RecordStatus`, `RecordPriority`, `TagSet`), `record_rules`, `domain_errors`, repository/gateway protocols, DTOs, services, and `DataSyncWorkflow`. | **Completed** |
| **Phase 3** | **SQLite Persistence** | `SqliteConnectionManager` (WAL mode), `SqliteMigrator` (`v001_initial_schema`, `v002_add_search_index`), `SqliteRecordRepository`, and row/param mappers. | **Completed** |
| **Phase 4** | **REST API Integration** | `QtRestClient` (`QNetworkAccessManager`), `CancellableRequestHandle`, `AuthStrategy` implementations (`NoAuth`, `BearerTokenAuth`, `ApiKeyAuth`, `BasicAuth`), `RestItemRepository`, and JSON mappers. | **Completed** |
| **Phase 5** | **Composition & Workflows** | Full `DependencyContainer` wiring of SQLite, migrations, `RecordService`, `DataSyncWorkflow`, and lazy `RemoteItemService` with clean shutdown cancellation. | **Completed** |
| **Phase 6** | **Presentation Views & Model/View** | `MainWindow`, `NavigationSidebar`, `StatusIndicatorWidget`, `DashboardView`, `LocalDataView`, `RestApiView`, `SettingsView`, Qt table/proxy models, dialogs, `QDataWidgetMapper` detail panel, and `main.py`. | **Completed** |
| **Phase 7** | **Background Workers & Reliability** | `LongRunningWorker`, `WorkerThreadController`, `FunctionRunnable`, `BackgroundTaskManager`, async bulk generation/export/query integration, 5k-row scale, WAL concurrency, and network/DB fault tests. | **Completed** |
| **Phase 8** | **Packaging** | `pyproject.toml` `setuptools` build config & `data-manager` console script, `packaging/build.py` (`editable`, `wheel`, `pyside6-deploy`), `packaging/README.md`, and final documentation. | **Completed** |
| **Phase 9** | **3D Visualization Module** | Section 10 `SceneProjectionService`, `Scene*Dto`, `SceneObjectListModel`, `SceneGroupListModel`, `Scene3DBridge`, `Scene3DView.qml` (`QtQuick3D`), `Visualization3DView`, `MainWindow` 3D tab, QML package-data, and unit/GUI tests. | **Completed** |

## 4. Agent Deliverables & Architectural Decisions (Phases 1–9)

| Agent / Role | Deliverables Across Phases 1–9 | Integration Status |
| --- | --- | --- |
| **Orchestrator / Core** | Repository structure, `pyproject.toml` (`setuptools`, `data-manager` script, `qml/*.qml` package-data), `domain/` (`DataRecord`, `RemoteItem`, value objects, rules, exceptions), `application/` (DTOs, protocols, `RecordService`, `RemoteItemService`, `SceneProjectionService`, `DataSyncWorkflow`, `exceptions.py`), `data_access/` (SQLite WAL + `v001`/`v002` migrations + `QtRestClient` + `AuthStrategy`), `infrastructure/` (`ConfigManager`, `logger`, `error_handling`, `DependencyContainer`), and `packaging/` (`build.py`, `README.md`). | **Completed & Integrated** |
| **GUI Agent** | `main.py`, `MainWindow`, `NavigationSidebar`, `StatusIndicatorWidget`, `BaseView`, `DashboardView`, `LocalDataView`, `RestApiView`, `Visualization3DView`, `SettingsView`, `RecordTableModel`, `RemoteItemTableModel`, `RecordFilterProxyModel`, `SceneObjectListModel`, `SceneGroupListModel`, `Scene3DBridge`, `Scene3DView.qml`, `RecordFormDialog`, `RecordDetailPanel` (`QDataWidgetMapper`), `RemoteItemFormDialog`, and `presentation/workers/` (`LongRunningWorker`, `WorkerThreadController`, `FunctionRunnable`, `BackgroundTaskManager`). | **Completed & Integrated** |
| **Testing Agent** | Comprehensive unit (`tests/unit/`), integration (`tests/integration/`), and offscreen `pytest-qt` GUI (`tests/gui/`) test suites covering AST boundaries, domain/services/workflows, `SceneProjectionService`, SQLite WAL/scale/faults, REST auth/cancellation/errors, UI views/workers, and `QtQuick3D` `Visualization3DView`. | **Completed & Passing (164/164)** |
| **Documentation Agent** | `docs/architecture.md`, `docs/development_tracking.md`, and `README.md` finalized for Phases 1–9. | **Completed** |

### 4.1 Architectural Decision Records

| ADR ID | Title | Status |
| --- | --- | --- |
| **ADR-001** | Top-level layer packages at repository root | Accepted |
| **ADR-002** | Generic reusable domain (`DataRecord` / `RemoteItem`) for Phases 2–5 | Accepted |
| **ADR-003** | AST-based automated layer dependency boundary verification | Accepted |
| **ADR-004** | Non-secret JSON configuration with environment-variable credential lookup (`DATAMANAGER_REST_API_TOKEN`) | Accepted |
| **ADR-005** | Native `PySide6.QtQuick3D` + QML via `QQuickWidget` with `Software` fallback for headless QPA | Accepted |

## 5. Test Results & Packaging Verification

### 5.1 Automated Test Suite

- **Command**:
  ```bash
  QT_QPA_PLATFORM=offscreen venv/bin/pytest -v
  ```
- **Observed Result**: **164 passed** (exit code `0`) on Python `3.14.10` / `PySide6 6.12.0` / `pytest 9.2.0` / `pytest-qt 4.5.0`.
- **Suite Breakdown**:
  - `tests/unit/`: **115 passed** (`test_architecture_boundaries.py`, `test_configuration.py`, `test_dependency_container.py`, `test_domain.py`, `test_error_handling.py`, `test_logging.py`, `test_record_service.py`, `test_remote_item_service.py`, `test_scene_projection_service.py`, `test_workflows.py`).
  - `tests/integration/`: **18 passed** (`test_sqlite_repository.py`, `test_rest_client.py`, `test_reliability_and_scale.py` covering 5,000-row pagination/search/export, concurrent SQLite WAL reads/writes, rollback/invalid-path resilience, REST 401/403/404/503/timeout/connection-refused handling, and `sys.excepthook` integration).
  - `tests/gui/`: **31 passed** (`test_main_window.py`, `test_local_data_view.py`, `test_rest_api_view.py`, `test_visualization_3d_view.py`, `test_workers.py` covering Model/View rendering, pagination, CRUD dialogs, async REST views, cancellation, `QThread` workers, `QThreadPool` runnables, `QtQuick3D` scene loading/camera/picking/inspector/async SQLite sync, and shutdown).

### 5.2 Packaging & External Launch Smoke Check

- **Wheel Artifact**: `data_manager-0.1.0-py3-none-any.whl` built via `packaging/build.py --mode wheel`.
- **External CWD Smoke Check**: Verified installation and launch of the `data-manager` console entry point from an external working directory, confirming automatic initialization of SQLite schema **v2** (`data/datamanager.db` with `v001_initial_schema` and `v002_add_search_index`) and rotating log creation at `logs/datamanager.log`.

## 6. Git Commit Traceability

| Commit | Summary | Phase |
| --- | --- | --- |
| `82ac16a` | `chore(foundation): initialize project config and dependencies` | Phase 1 |
| `7a3181d` | `feat(domain): add domain exceptions, value objects, rules, and entities` | Phase 2 |
| `384b0d5` | `feat(application): add DTOs, application exceptions, and repository/gateway protocols` | Phase 2 |
| `d8e5c7e` | `feat(application): implement RecordService, RemoteItemService, and DataSyncWorkflow` | Phase 2 / 5 |
| `d8e6a7b` | `feat(infrastructure): add typed configuration, rotating logging, and exception hook` | Phase 1 |
| `b6033d7` | `feat(sqlite): implement SQLite connection manager, migrations, and record repository` | Phase 3 |
| `7a96cf3` | `feat(rest): implement async QNetworkAccessManager REST client, auth, and gateway` | Phase 4 |
| `c3b25c2` | `feat(infrastructure): wire SQLite and REST services in DependencyContainer` | Phase 5 |
| `d422002` | `feat(presentation): add Qt table models, filter proxy, dialogs, and QDataWidgetMapper panel` | Phase 6 |
| `0abfdfb` | `feat(presentation): implement MainWindow, interactive SQLite/REST views, and entry point` | Phase 6 |
| `a91ae2c` | `test: add unit, integration, boundary, and pytest-qt GUI suites for Phases 1-5` | Phases 1–6 |
| `cdcbe90` | `docs: add architecture specification, development tracking, and README` | Phase 1 |
| `03cc6d3` | `feat(workers): add QThread LongRunningWorker and QRunnable background primitives` | Phase 7 |
| `d96eb0c` | `feat(workers): implement BackgroundTaskManager for worker lifecycle and shutdown` | Phase 7 |
| `88ce664` | `feat(presentation): integrate background workers for bulk generation, export, and async queries` | Phase 7 |
| `feb814a` | `test(workers): add pytest-qt suite for QThread workers, QThreadPool, progress, and cancellation` | Phase 7 |
| `1c55226` | `test(reliability): add 5k-row scale, concurrent SQLite WAL, and network/DB fault tests` | Phase 7 |
| `f0f7b97` | `build(packaging): add setuptools entry point, build helper, and deployment guide` | Phase 8 |
| `f69ae0b` | `docs: finalize architecture, README, and Phase 1-8 development tracking` | Phase 8 |
| `ad0c535` | `feat(application-3d): add 3D scene DTOs and SceneProjectionService` | Phase 9 |
| `3b468eb` | `feat(presentation-3d): add QAbstractListModel scene models and Scene3DBridge` | Phase 9 |
| `a5ad0d6` | `feat(qml-3d): implement QtQuick3D perspective/isometric scene, picking, and camera rig` | Phase 9 |
| `8cece35` | `feat(presentation-3d): add Visualization3DView inspector and MainWindow 3D tab` | Phase 9 |
| `e5ba8b6` | `test(3d): add unit and pytest-qt suite for SceneProjectionService and 3D Visualization` | Phase 9 |
