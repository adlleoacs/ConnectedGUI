# Data Manager — Software Quality & Metrics Report (Section 14)

> Centralized software quality and architectural assessment record (Section 14.8).  
> **Measured Baseline Commit**: `0631245` (`feat/section-14-quality-metrics` / `develop`) · **Target Runtime**: Python `>=3.11` (measured on `3.14.10`), `PySide6 6.12.0`

---

## 1. Toolchain Selection & Rationale (Section 14.7)

Tools were selected to provide non-overlapping diagnostic coverage across static analysis, architectural contracts, automated testing, memory profiling, and micro/GUI benchmarking:

| Category | Selected Tool | Version | Purpose & Selection Rationale |
| --- | --- | --- | --- |
| Linting & Formatting | **Ruff** | `0.17.6` | Fast AST lint (`E`, `F`, `W`, `I`, `B`, `UP`, `SIM`, `C4`) and canonical code formatting. |
| Complexity & Maintainability | **Radon** | `6.0.1` | Cyclomatic Complexity (CC), Maintainability Index (MI), and raw LOC/SLOC/LLOC across source layers. |
| Complexity Gate | **Xenon** | `0.9.3` | CI-enforceable Radon CC rank threshold gate (`--max-absolute`, `--max-modules`, `--max-average`). |
| Static Type Checking | **mypy** | `2.4.1` | Strict Python `3.11`-targeted type checking across all layers, packaging, and `tools/`. |
| Architecture Contracts | **Import Linter** + **AST Guard** | `2.17` | Contract-based layer enforcement (`lint-imports`) paired with submodule prefix (`PySide6.QtNetwork`, `sqlite3`) and Tarjan cycle checks in `tests/unit/test_architecture_boundaries.py`. |
| Coverage & Test Runner | **coverage.py** + **pytest** / **pytest-qt** | `7.17.5` / `9.2.0` / `4.5.0` | Line + branch coverage (`branch = true`) and unit, integration, and offscreen PySide6 GUI testing. |
| Benchmarking | **pytest-benchmark** | `5.3.1` | Repeatable latency/throughput benchmarks for SQLite, mock REST, 3D projection/models, and GUI heartbeat responsiveness. |
| Memory Profiling | **Memray** + `tracemalloc` | `1.21.0` | Native + Python allocation tracking and 200-iteration headless soak leak verification. |
| Complementary Static Metrics | `tools/quality/analysis.py` | stdlib | Computes SonarSource-style cognitive complexity, LCOM4 cohesion, Ca/Ce/Instability, BCVI/SCVI, logical-line duplication, type-annotation %, debt markers, and dependency audit without external overlap. |

- **Excluded Overlapping Tool — Lizard**: Skipped because its cyclomatic complexity overlaps directly with Radon + Xenon, while Python-specific MI, cognitive complexity, and AST metrics are already covered accurately by Radon and `tools/quality/analysis.py`.
- **Note on CC Counting Differences**: This report uses **Radon** CC values everywhere (`radon.complexity.cc_visit`), which count boolean operator branches (`and`/`or`), whereas Ruff's `C901` McCabe check yields slightly lower scores (e.g., `ConfigManager._apply_dict` measures `20` in Radon vs `19` in Ruff; `QtRestClient._on_reply_finished` measures `18` vs `13`).

---

## 2. Quality Gates & Calibration (Section 14.9)

| Gate / Metric | Target (Section 14.9) | Pre-Refactor (`0631245`) | Final (`0631245`) | Status |
| --- | --- | --- | --- | --- |
| Function Cyclomatic Complexity (prefer 1–10) | Review `> 10`, Refactor `> 20` | `14` funcs `> 10`; `1` func `> 20` (`26`) | `12` funcs `> 10`; `0` funcs `> 20` (`max = 20`) | **PASS** |
| Xenon Complexity Gate (`source` packages + `main.py`) | Calibrated strictest passing | Would fail (`D` at 26) | `--max-absolute C --max-modules B --max-average A` | **PASS** |
| Circular Dependencies | `0` | `0` | `0` | **PASS** |
| Forbidden Layer Dependencies | `0` | `0` | `0` | **PASS** |
| Critical Architectural Violations (BCVI / SCVI / GUI→DB/REST) | `0` | `0` | `0` | **PASS** |
| Import Linter Contracts (`lint-imports`) | `5 kept, 0 broken` | `5 kept, 0 broken` | `5 kept, 0 broken` | **PASS** |
| Critical Business Logic Coverage (`domain` + `application`) | `>= 90%` line | `98.20%` (`95.40%` branch) | `98.20%` (`95.40%` branch) | **PASS** |
| Overall Line Coverage | `>= 80%` line | `91.14%` (`87.58%` combined) | `91.43%` (`87.99%` combined) | **PASS** |
| Critical Linting / Formatting / Type Errors | `0` | `0` | `0` | **PASS** |

- **Xenon Calibration Evidence**: Tested progressively stricter module/average limits on `domain application data_access presentation infrastructure main.py`: `--max-absolute C --max-modules B --max-average A` exits `0`, whereas tightening `--max-modules A` exits `1` due to 4 rank-B modules (`scene_projection_service.py`, `data_sync_workflow.py`, `sqlite/mappers.py`, `rest/mappers.py`).

---

## 3. Historical Phase Trend Analysis (Section 14.8)

Snapshots were collected statically via `tools/quality/collect_metrics.py` across detached historical worktrees (`f69ae0b`, `53ebd9d`, `06533fa`) and the current branch:

| Metric | Phase 1–8 (`f69ae0b`) | Phase 9 3D (`53ebd9d`) | Section 13 (`06533fa`) | Sec. 14 Pre-Refactor (`0631245`) | Sec. 14 Final (`0631245`) | Sec. 13 → Final Δ |
| --- | :---: | :---: | :---: | :---: | :---: | :---: |
| Source SLOC | `5,458` | `6,828` | `7,176` | `7,181` | `7,172` | `-4` |
| Functions Analyzed | `413` | `508` | `543` | `544` | `544` | `+1` |
| Average CC | `2.48` | `2.58` | `2.56` | `2.56` | `2.51` | `-0.05` (improved) |
| Max CC | `22` | `26` | `26` | `26` | `20` | `-6` (improved) |
| Functions `CC > 10` / `> 20` | `9` / `1` | `13` / `2` | `14` / `1` | `14` / `1` | `12` / `0` | `-2` / `-1` (improved) |
| Average / Max Cognitive | `1.73` / `31` | `1.81` / `31` | `1.96` / `31` | `1.96` / `31` | `1.91` / `31` | `-0.05` / `0` |
| Average MI | `68.49` | `66.05` | `65.50` | `65.72` | `65.72` | `+0.22` (improved) |
| Layer Compliance % | `100.0%` | `100.0%` | `100.0%` | `100.0%` | `100.0%` | `0%` |
| Dependency Violations / Cycles | `0` / `0` | `0` / `0` | `0` / `0` | `0` / `0` | `0` / `0` | `0` / `0` |
| Logical-Line Duplication % | `7.43%` | `6.27%` | `5.58%` | `5.57%` | `5.62%` | `+0.04%` |
| Fn Type Annotations % | `100.0%` | `100.0%` | `100.0%` | `100.0%` | `100.0%` | `0%` |
| LCOM4 > 1 Classes | `10` | `13` | `13` | `13` | `13` | `0` |
| Tests Passed | N/A | N/A | `178` (`docs`) | `187` | `192` | `+14` |
| Overall Coverage | N/A | N/A | `87%` combined (`docs`) | `91.14%` line (`87.58%` comb.) | `91.43%` line (`87.99%` comb.) | `+0.99%` comb. |

- **Pre-Refactor → Final Refactor Delta (`report.py compare`)**: Max CC `26 → 20` (`-6`), Functions `CC > 10` `14 → 12` (`-2`), Functions `CC > 20` `1 → 0` (`-1`), Average CC `2.56 → 2.51` (`-0.05`), Average Cognitive `1.96 → 1.91` (`-0.05`), Overall Line Coverage `91.14% → 91.43%` (`+0.29%`).

---

## 4. Architectural Compliance & Layering Metrics (Section 14.3)

Evaluated against the permitted layer dependency matrix (`domain` Ring 0, `application` Ring 1, `presentation` & `data_access` Ring 2, `infrastructure` Ring 3, `main` Ring 4):

| Metric | Measured Value | Target |
| --- | :---: | :---: |
| Total Distinct Inter-Layer Module Edges | `75` | — |
| Allowed Inter-Layer Edges | `75` | `100%` |
| Layer Dependency Compliance | `100.0%` | `100%` |
| Back-Call Violation Index (BCVI) | `0.0` (`0` back-calls) | `0.0` |
| Skip-Call Violation Index (SCVI) | `0.0` (`0` skip-calls) | `0.0` |
| Lateral Violations (`presentation` ↔ `data_access`) | `0` | `0` |
| GUI-to-DB / GUI-to-REST (`sqlite3`, `PySide6.QtNetwork`, `data_access`) | `0` | `0` |
| Application-to-Concrete Infrastructure (`data_access`, `infrastructure`) | `0` | `0` |
| Circular Dependencies (Tarjan SCC > 1) | `0` | `0` |
| Import Linter Contracts (`lint-imports`) | `5 kept, 0 broken` | `5 kept, 0 broken` |

- **Presentation `allow_indirect_imports = true` Decision**: In `pyproject.toml`, `Presentation layer dependencies` sets `allow_indirect_imports = true` because `presentation` legitimately imports `application`, which in turn imports `domain` (`presentation -> application -> domain` transitive path). Direct `presentation -> domain`, `presentation -> data_access`, `presentation -> infrastructure`, and `presentation -> sqlite3` imports remain strictly forbidden and are verified by both `lint-imports` (confirmed broken when temporarily injecting `import sqlite3` into `presentation/views/base_view.py`) and `tests/unit/test_architecture_boundaries.py` (which also guards submodule prefixes such as `PySide6.QtNetwork`).

---

## 5. Complexity Hotspots (Section 14.1)

Post-refactor `CC > 10` functions (`12` total across `544` analyzed functions; `0` above `20`):

| Module | Function | Line | Radon CC | Rank | Cognitive | Review Action |
| --- | --- | :---: | :---: | :---: | :---: | --- |
| `infrastructure.configuration.settings` | `ConfigManager._apply_dict` | `163` | `20` | `C` | `31` | **Top Refactor Candidate** — split section parsers (`_apply_database`, `_apply_rest_api`, `_apply_logging`). |
| `data_access.integrations.rest.client` | `QtRestClient._on_reply_finished` | `357` | `18` | `C` | `24` | Review — extract status/payload error translation helper. |
| `application.services.scene_projection_service` | `SceneProjectionService.build_scene` | `146` | `17` | `C` | `20` | Review — extract group layout builder vs object placement loop. |
| `application.workflows.data_sync_workflow` | `DataSyncWorkflow.export_records_to_json` | `106` | `16` | `C` | `24` | Review — separate streaming page write and atomic rename. |
| `data_access.integrations.rest.mappers` | `dict_to_remote_item` | `12` | `13` | `C` | `11` | Acceptable — defensive field coercion; low cognitive load. |
| `application.workflows.data_sync_workflow` | `DataSyncWorkflow.generate_sample_records` | `40` | `12` | `C` | `16` | Acceptable — chunked loop with cancellation checkpoints. |
| `data_access.persistence.sqlite.repositories.sqlite_record_repository` | `SqliteRecordRepository.list_records` | `66` | `12` | `C` | `10` | Acceptable — dynamic SQL clause builder (`cognitive = 10`). |
| `data_access.integrations.rest.client` | `_extract_error_details` | `30` | `11` | `C` | `17` | Acceptable — multi-shape API error payload fallback. |
| `presentation.workers.task_manager` | `BackgroundTaskManager.start_long_task` | `94` | `11` | `C` | `17` | Acceptable — scoped signal wiring helper candidate. |
| `domain.rules.record_rules` | `validate_data_record` | `60` | `11` | `C` | `16` | Acceptable — collects per-field validation errors. |
| `data_access.persistence.sqlite.connection` | `SqliteConnectionManager.transaction` | `90` | `11` | `C` | `14` | Acceptable — retry/rollback handling on `BEGIN IMMEDIATE`. |
| `presentation.views.visualization_3d_view` | `Visualization3DView._update_inspector` | `605` | `11` | `C` | `12` | Acceptable — field-to-label population. |

---

## 6. Coupling & Cohesion Observations (Section 14.2)

### 6.1 Layer Coupling (`Ca`, `Ce`, `I = Ce / (Ca + Ce)`)

| Layer | Afferent (`Ca`) | Efferent (`Ce`) | Instability (`I`) | Architectural Interpretation |
| --- | :---: | :---: | :---: | --- |
| `domain` | `9` | `0` | `0.0000` | Maximally stable core; zero outgoing dependencies. |
| `application` | `22` | `5` | `0.1852` | Stable orchestration/contract core (`application.dto` `I = 0.0455`, `application.exceptions` `I = 0.0500`). |
| `presentation` | `1` | `8` | `0.8889` | Outer UI boundary (`presentation.views` `I = 0.9412`, `presentation.windows` `I = 0.9333`) depending inward on stable application abstractions. |
| `data_access` | `1` | `9` | `0.9000` | Concrete adapter layer (`data_access.persistence` `I = 0.8750`, `data_access.integrations` `I = 0.7500`). |
| `infrastructure` | `1` | `11` | `0.9167` | Composition root (`dependency_container` `I = 0.9286`) wiring outer concrete adapters. |
| `main` | `0` | `3` | `1.0000` | Pure entry-point bootstrap (`I = 1.0`). |

- **Top Fan-In Modules**: `application.exceptions` (`19`), `application.dto.record_dto` (`13`), `application.dto.settings_dto` (`7`), `domain.exceptions.domain_errors` (`7`), `application.services.record_service` (`6`), `application.services.remote_item_service` (`6`).
- **Top Fan-Out Modules**: `presentation.windows.main_window` (`14` — expected top-level shell assembling 5 views), `infrastructure.dependency_container` (`13` — expected composition root), `presentation.views.local_data_view` (`10`).

### 6.2 Cohesion (LCOM4)

- **Evaluated Classes**: `43` classes (`>= 2` non-`__init__` methods); average LCOM4 = `1.65`; `13` classes with `LCOM4 > 1`.
- **Contextual Interpretation**:
  - `RecordRepository` (`LCOM4 = 9`) and `RemoteItemGateway` (`LCOM4 = 8`) are `typing.Protocol` interfaces with body stubs (`...`); having zero shared `self` state is inherent to abstract protocols, not a cohesion flaw.
  - `BaseView` (`LCOM4 = 3`), `OperationResult` (`LCOM4 = 2`, `@classmethod` constructors), `TagSet` (`LCOM4 = 2`), and Qt item models `SceneObjectListModel` / `SceneGroupListModel` (`LCOM4 = 2`, `roleNames()` reads class-level `_ROLE_NAMES` vs instance row state) reflect normal Qt/Python patterns.
  - True multi-responsibility candidate: `Scene3DBridge` (`15` methods, `LCOM4 = 3`: camera rig, selection sync, and loading/grid HUD state) and `MainWindow` (`21` methods, `LCOM4 = 2`).

---

## 7. Maintainability, Duplication, Typing, Debt & Dependencies (Section 14.4)

- **Maintainability Index (MI)**: Average `65.72` (Rank A `>= 20`). Three large presentation modules fall into Rank C (`< 10`): `presentation.models.scene_list_model` (`MI = 0.0`, `587` SLOC), `presentation.views.local_data_view` (`MI = 4.55`, `609` SLOC), and `presentation.views.visualization_3d_view` (`MI = 8.71`, `539` SLOC). Radon's MI weights Halstead Volume and SLOC heavily on long PySide6 UI/bridge files despite low per-function CC.
- **Code Duplication**: `5.62%` (`266 / 4,731` normalized logical lines across `19` merged blocks `>= 6` logical lines, excluding comments, docstrings, blank lines, and imports). Main sources are symmetric UI adapters: `record_table_model.py` ↔ `remote_item_table_model.py` (`17` lines) and `record_dialog.py` ↔ `remote_item_dialog.py` (`4` blocks of `10–11` lines).
- **Type Annotation Coverage**: `100.0%` (`508 / 508` direct top-level and class methods fully annotated; `500 / 500` non-`self`/`cls` parameters annotated), verified by `mypy`. *(Note: Radon counts `544` functions across the same files because it also includes nested helper functions and both branches of `Scene3DBridge`'s 18 `if TYPE_CHECKING: ... else: ...` `@Property` getters, whereas `analyze_type_annotations()` inspects the `508` direct module/class definitions without double-counting conditional `TYPE_CHECKING` stubs.)*
- **Technical Debt Indicators**: `TODO/FIXME/XXX/HACK = 0`, `# type: ignore = 0`, `# noqa = 0`, `# pragma: no cover = 0`, broad `except Exception` handlers = `5` (all intentional resilience boundaries in `error_handling.py`, `base_worker.py`, and `qt_rest_client`), functions `CC > 10 = 12`.
- **Dependency Audit**: Single declared runtime dependency (`PySide6>=6.12.0`; transitive runtime closure `PySide6_Addons`, `PySide6_Essentials`, `PySide6_Pdf`, `PySide6_WebEngine`, `shiboken6`, `tomli`), `0` declared-but-unused runtime deps, `0` used-but-undeclared runtime deps.

---

## 8. Test Coverage, Reliability & Defects (Section 14.5)

- **Automated Test Execution**: `192 passed, 0 failed, 0 skipped` (`100.0%` pass rate in `8.97s` under `QT_QPA_PLATFORM=offscreen`).
- **Coverage Summary (`coverage.py` with `branch = true`)**:

| Layer / Scope | Line % | Branch % | Combined % | Statements |
| --- | :---: | :---: | :---: | :---: |
| **Overall** | `91.43%` | `72.60%` | `87.99%` | `4,949` |
| **Critical (`domain` + `application`)** | **`98.20%`** | **`95.40%`** | **`97.69%`** | `777` |
| `domain` | `99.40%` | `97.50%` | `99.03%` | `166` |
| `application` | `97.87%` | `94.78%` | `97.32%` | `611` |
| `infrastructure` | `98.63%` | `88.37%` | `96.29%` | `291` |
| `presentation` | `89.75%` | `66.31%` | `85.67%` | `3,112` |
| `data_access` | `89.57%` | `68.13%` | `85.29%` | `729` |
| `main` | `72.50%` | `25.00%` | `64.58%` | `40` |

- **Regressions**: `0` test regressions.
- **Defects Identified & Resolved (`1`)**:
  - **Entry-Point Segfault on Wayland (`0631245`)**: Calling `QQuick3D.idealSurfaceFormat(4)` before constructing `QApplication` triggered a null-pointer segfault in `QOpenGLContext::create()` on real Wayland sessions (masked previously by `QT_QPA_PLATFORM=offscreen`). Fixed in `main.py` (`configure_default_surface_format()` invoked immediately after `QApplication(...)`), verified on live Wayland, and guarded by `tests/gui/test_entry_point.py`.

---

## 9. Refactor Evidence: Scene List Models (Section 14.11)

Before refactoring `SceneObjectListModel.data` (`CC = 26`) and `SceneGroupListModel.data` (`CC = 14`) in `presentation/models/scene_list_model.py`, all roles were pinned by `tests/unit/test_scene_list_models.py` and benchmarked with `benchmarks/bench_scene.py`. Replacing the long `if`-chains with class-level `_ATTR_BY_ROLE` dict literals precompiled via `operator.attrgetter` improved both complexity and throughput with zero behavior change:

| Measure | Pre-Refactor | Post-Refactor | Delta |
| --- | :---: | :---: | :---: |
| `SceneObjectListModel.data` Radon CC (Rank) | `26` (`D`) | `9` (`B`) | `-17` (`-65.4%`) |
| `SceneGroupListModel.data` Radon CC (Rank) | `14` (`C`) | `7` (`B`) | `-7` (`-50.0%`) |
| `data()` full role sweep — `1,000` objects (mean / median) | `15.323 ms` / `15.285 ms` | `6.741 ms` / `6.709 ms` | **`-56.0%`** (`2.27x` faster) |
| `data()` full role sweep — `10,000` objects (mean / median) | `159.416 ms` / `157.813 ms` | `68.864 ms` / `67.929 ms` | **`-56.8%`** (`2.31x` faster) |
| Role-pinning & 3D GUI tests (`test_scene_list_models.py`, `test_visualization_3d_view.py`) | `9 passed` | `9 passed` | Identical behavior |

---

## 10. Performance Benchmarks, Query Plans, Memory Soak & 3D Rendering (Section 14.6)

### 10.1 `pytest-benchmark` Suite (`docs/metrics/benchmarks_0631245.json`)

| Category | Benchmark | Mean (ms) | Median (ms) | StdDev (ms) | Rounds | Notes / Heartbeat |
| --- | --- | :---: | :---: | :---: | :---: | --- |
| SQLite | `bulk_insert_1k` | `9.880` | `8.368` | `2.688` | `5` | `~101k` rows/s batch insert |
| SQLite | `list_first_page[1k]` / `[10k]` | `0.387` / `0.399` | `0.367` / `0.388` | `0.064` / `0.045` | `1960` / `1310` | Sub-millisecond paging |
| SQLite | `list_last_page[1k]` / `[10k]` | `0.406` / `0.556` | `0.385` / `0.542` | `0.089` / `0.056` | `2050` / `953` | Sub-millisecond deep offset |
| SQLite | `search_term[1k]` / `[10k]` | `0.425` / `2.024` | `0.411` / `2.008` | `0.056` / `0.072` | `1802` / `417` | Leading-wildcard `LIKE '%...%'` |
| SQLite | `category_filter_sort[1k]` / `[10k]` | `0.426` / `0.666` | `0.419` / `0.665` | `0.028` / `0.029` | `1793` / `875` | Uses `idx_data_records_category` |
| SQLite | `total_count[1k]` / `[10k]` | `0.097` / `0.117` | `0.090` / `0.110` | `0.024` / `0.022` | `5396` / `2316` | Covering index scan |
| REST | `list_items_round_trip` | `0.289` | `0.207` | `0.401` | `30` | Localhost `QtRestClient` round-trip |
| REST | `get_item_round_trip` | `0.343` | `0.306` | `0.140` | `30` | Localhost `QtRestClient` round-trip |
| 3D Model | `build_scene[100]` / `[1000]` | `0.188` / `1.627` | `0.184` / `1.624` | `0.015` / `0.032` | `3072` / `530` | Linear O(N) projection |
| 3D Model | `build_scene[5000]` / `[10000]` | `8.659` / `18.220` | `8.430` / `17.404` | `1.609` / `2.885` | `114` / `53` | `18.2 ms` for 10k DTOs |
| 3D Model | `set_objects[1000]` / `[10000]` | `0.002` / `0.011` | `0.002` / `0.011` | `0.001` / `0.003` | `73047` / `29257` | Fast list replacement |
| 3D Model | `data_sweep[1000]` / `[10000]` | `6.726` / `67.821` | `6.742` / `67.674` | `0.096` / `0.688` | `144` / `16` | Full role sweep (post-refactor) |
| GUI Loop | `local_data_async_generate_5k` | `67.403` | `60.399` | `12.888` | `3` | `max_gap=12.08 ms`, `p95=12.08 ms`, `threads=1`, OK (`<50 ms`) |
| GUI Loop | `rest_api_fetch` | `11.142` | `11.097` | `0.168` | `3` | `max_gap=10.99 ms`, `p95=10.99 ms`, OK (`<50 ms`) |
| GUI Loop | `visualization_3d_async_refresh` | `10.519` | `10.521` | `0.228` | `3` | `max_gap=10.66 ms`, `p95=10.66 ms`, OK (`<50 ms`); `load_scene` caps at `<= 500` records |

- All GUI responsiveness heartbeat gaps stayed at `10.66–12.08 ms` on the 10 ms timer, well below the `> 50 ms` warning and `> 100 ms` blocking thresholds.
- Note on `Visualization3DView` live DB cap: `SceneProjectionService.load_scene()` defaults to `max_records=120` (and caps `RecordQuery.page_size <= 500`), protecting UI responsiveness automatically on large SQLite datasets.

### 10.2 SQLite `EXPLAIN QUERY PLAN` (`docs/metrics/sqlite_query_plans.txt`)

- `get_by_id`: `SEARCH data_records USING INTEGER PRIMARY KEY (rowid=?)` (`0.013 ms`)
- `get_by_code`: `SEARCH data_records USING INDEX sqlite_autoindex_data_records_1 (code=?)` (`0.013 ms`)
- `list_records_default_page`: `SCAN data_records` (`0.049 ms` — primary-key `rowid` order with `LIMIT 50` early stop)
- `list_records` (category + `updated_at DESC`): `SEARCH data_records USING INDEX idx_data_records_category (category=?)` + `USE TEMP B-TREE FOR ORDER BY` (`0.535 ms`)
- `list_records` (status + `title ASC`): `SEARCH data_records USING INDEX idx_data_records_status (status=?)` + `USE TEMP B-TREE FOR ORDER BY` (`0.332 ms`)
- `list_records` (`LIKE '%...%'` search): `SCAN data_records` (`0.574 ms` — expected for unanchored multi-column `LIKE` wildcards)
- `count_all` / `list_categories`: `SCAN data_records USING COVERING INDEX` (`0.033 ms` / `0.224 ms`)

### 10.3 Headless Memory Soak & Memray (`docs/metrics/soak_summary.txt`)

- Executed `200` headless cycles (`create 500 -> list pages -> build_scene -> delete`) under `memray`:
  - `tracemalloc` current memory plateaued cleanly: `0.509 MiB` (iter 1) → `0.559 MiB` (iter 20) → `0.567 MiB` (iter 200) (`+0.008 MiB` across iterations `20..200`, zero leak).
  - Process Max RSS plateaued at `34.42 MiB` (`29.64 MiB` at iter 1 → `34.18 MiB` at iter 20 → `34.42 MiB` at iter 200).
  - Memray peak resident heap was `3.022 MB` across `20.982 GB` cumulative allocations (`49.15M` allocations), confirming `SqliteConnectionManager.transaction()` / `_open_connection()` accounts for the vast majority of short-lived allocations when deleting rows one-by-one.

### 10.4 Real-Display QtQuick3D Rendering (`docs/metrics/render_0631245.json`)

Measured on live `wayland` display (`960x640` `QQuickView` hosting `Scene3DView.qml`, `5.0s` continuous camera orbit per tier):

| Scene Objects | Groups | Frames Rendered | Avg FPS | p95 Frame Time (ms) |
| :---: | :---: | :---: | :---: | :---: |
| `100` | `10` | `311` | `62.19` | `18.83` |
| `500` | `10` | `312` | `62.39` | `20.68` |
| `1,000` | `10` | `309` | `61.78` | `25.20` |
| `2,500` | `10` | `298` | `59.59` | `18.42` |
| `5,000` | `10` | `144` | `28.79` | `36.36` |

---

## 11. Prioritized Corrective Actions

1. **Medium — Split `ConfigManager._apply_dict` (`CC = 20`, `Cognitive = 31`)**: Extract `_apply_database_config`, `_apply_rest_api_config`, and `_apply_logging_config` helpers in `infrastructure/configuration/settings.py` to bring max codebase CC below `18`.
2. **Low — Modularize `scene_list_model.py` (`MI = 0.0`, `587` SLOC) & `Scene3DBridge` (`LCOM4 = 3`)**: Split `SceneObjectListModel`, `SceneGroupListModel`, and `Scene3DBridge` into separate modules, and factor camera-rig vs selection controllers if the 3D scene expands.
3. **Low — Deduplicate Table Models & Form Dialogs (`5.62%` duplication)**: Extract shared base/mixin helpers between `RecordTableModel` / `RemoteItemTableModel` and `RecordFormDialog` / `RemoteItemFormDialog`.
4. **Low — Composite SQLite Index & Batch Delete**: Add `(category, updated_at)` / `(status, title)` composite indexes in `v003` if filtered tables scale past `100k` rows, and expose batch delete if bulk cleanup workflows are added.
5. **Low — QtQuick3D Instancing Above 2,500 Objects**: Frame rate drops from `59.59` FPS (`2,500` objects) to `28.79` FPS (`5,000` objects) due to `Repeater3D` node count; `load_scene()` currently caps SQLite projection at `<= 500`, and `InstanceList` instancing can lift that ceiling later if needed.

---

## 12. Metric Collection Procedure

```bash
# 1. Coverage + JUnit XML
QT_QPA_PLATFORM=offscreen venv/bin/coverage run -m pytest -q --junitxml=/tmp/junit.xml
venv/bin/coverage json -o /tmp/coverage.json

# 2. Performance Benchmarks
QT_QPA_PLATFORM=offscreen venv/bin/pytest benchmarks --benchmark-json=docs/metrics/benchmarks_<sha>.json -q

# 3. Static + Dynamic Snapshot & Markdown Report
venv/bin/python -m tools.quality.collect_metrics --root . --label section-14-final --coverage-json /tmp/coverage.json --junit /tmp/junit.xml --benchmark-json docs/metrics/benchmarks_<sha>.json --output docs/metrics/section-14-final_<sha>.json
venv/bin/python -m tools.quality.report render-markdown docs/metrics/section-14-final_<sha>.json
venv/bin/python -m tools.quality.report compare docs/metrics/phase-1-8_f69ae0b.json docs/metrics/section-14-final_<sha>.json

# 4. Query Plans, Memory Soak, and Real-Display 3D Render
venv/bin/python -m tools.quality.sqlite_query_plans
venv/bin/memray run -o /tmp/soak.bin -m tools.quality.soak && venv/bin/memray stats /tmp/soak.bin
venv/bin/python -m tools.quality.render_benchmark --output docs/metrics/render_<sha>.json
```

> **Guiding Principle (Section 14.11)**: Software metrics are diagnostic instruments, not development objectives. Their purpose is to provide objective evidence supporting architectural decisions, code reviews, and continuous improvement.
