"""Regression unit tests covering QA review findings across all layers."""

from __future__ import annotations

import importlib.util
import json
import logging
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from pytestqt.qtbot import QtBot

from application.dto.record_dto import OperationResult, RecordDto
from application.dto.scene_dto import SceneGroupDto, SceneObjectDto
from application.exceptions import ValidationError
from application.services.scene_projection_service import SceneProjectionService
from data_access.integrations.rest.authentication import (
    ApiKeyAuth,
    BasicAuth,
    BearerTokenAuth,
)
from data_access.integrations.rest.client import QtRestClient
from data_access.integrations.rest.repositories.rest_item_repository import (
    RestItemRepository,
    _item_path,
)
from infrastructure.configuration.settings import AppConfig, ConfigManager
from infrastructure.logging.logger import resolve_log_level
from presentation.models.scene_list_model import (
    Scene3DBridge,
    SceneGroupListModel,
    SceneObjectListModel,
)


def _load_packaging_build_module() -> ModuleType:
    """Load packaging/build.py directly without colliding with PyPA packaging."""
    build_path = Path(__file__).resolve().parents[2] / "packaging" / "build.py"
    spec = importlib.util.spec_from_file_location("local_packaging_build", build_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_operation_result_ok_and_fail() -> None:
    """OperationResult.ok and OperationResult.fail populate fields consistently."""
    ok_res = OperationResult.ok(data={"id": 42}, message="Completed")
    assert ok_res.success is True
    assert ok_res.data == {"id": 42}
    assert ok_res.error is None
    assert ok_res.message == "Completed"

    ok_default = OperationResult.ok()
    assert ok_default.success is True
    assert ok_default.data is None
    assert ok_default.error is None
    assert ok_default.message == ""

    err = ValidationError("Invalid payload", {"code": "Required"})
    fail_default = OperationResult.fail(err)
    assert fail_default.success is False
    assert fail_default.data is None
    assert fail_default.error is err
    assert fail_default.message == str(err)

    fail_custom = OperationResult.fail(err, message="Custom error message")
    assert fail_custom.success is False
    assert fail_custom.error is err
    assert fail_custom.message == "Custom error message"


def test_config_manager_rejects_malformed_json_and_bool_int_fields(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ConfigManager rejects invalid JSON and ignores booleans or negative ints."""
    for env_var in (
        "DATAMANAGER_CONFIG_PATH",
        "DATAMANAGER_DB_PATH",
        "DATAMANAGER_REST_BASE_URL",
        "DATAMANAGER_LOG_LEVEL",
        "DATAMANAGER_LOG_DIR",
    ):
        monkeypatch.delenv(env_var, raising=False)

    config_path = tmp_path / "settings.json"
    manager = ConfigManager(config_path=config_path)

    # Malformed JSON raises RuntimeError
    config_path.write_text("{not-valid-json", encoding="utf-8")
    with pytest.raises(RuntimeError):
        manager.load()

    # Non-object JSON raises RuntimeError
    config_path.write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(RuntimeError):
        manager.load()

    # Booleans and negative integers must not overwrite defaults
    defaults = AppConfig()
    config_path.write_text(
        json.dumps(
            {
                "rest_api": {"timeout_ms": True},
                "logging": {"max_bytes": False, "backup_count": -1},
                "ui": {"default_width": True, "default_height": -500},
            }
        ),
        encoding="utf-8",
    )
    loaded = manager.load()
    assert loaded.rest_api.timeout_ms == defaults.rest_api.timeout_ms
    assert loaded.logging.max_bytes == defaults.logging.max_bytes
    assert loaded.logging.backup_count == defaults.logging.backup_count
    assert loaded.ui.default_width == defaults.ui.default_width
    assert loaded.ui.default_height == defaults.ui.default_height

    # Negative timeout_ms and bool backup_count are also ignored; 0 is allowed for backup_count
    config_path.write_text(
        json.dumps(
            {
                "rest_api": {"timeout_ms": -100},
                "logging": {"max_bytes": -10, "backup_count": 0},
                "ui": {"default_width": -1, "default_height": False},
            }
        ),
        encoding="utf-8",
    )
    loaded_zero = manager.load()
    assert loaded_zero.rest_api.timeout_ms == defaults.rest_api.timeout_ms
    assert loaded_zero.logging.max_bytes == defaults.logging.max_bytes
    assert loaded_zero.logging.backup_count == 0
    assert loaded_zero.ui.default_width == defaults.ui.default_width
    assert loaded_zero.ui.default_height == defaults.ui.default_height


def test_resolve_log_level_safely_falls_back_on_invalid_names() -> None:
    """resolve_log_level maps valid names and safely falls back to logging.INFO."""
    assert resolve_log_level("getLogger") == logging.INFO
    assert resolve_log_level("") == logging.INFO
    assert resolve_log_level("unknown") == logging.INFO
    assert resolve_log_level("debug") == logging.DEBUG
    assert resolve_log_level("WARNING") == logging.WARNING
    assert resolve_log_level(" error ") == logging.ERROR
    assert resolve_log_level("critical") == logging.CRITICAL


def test_auth_strategies_redact_secrets_in_repr_and_reject_crlf_injection() -> None:
    """Auth strategies omit tokens/passwords in repr() and reject CR/LF characters."""
    bearer = BearerTokenAuth(token="secret-bearer-token")
    assert "secret-bearer-token" not in repr(bearer)

    api_key = ApiKeyAuth(token="secret-api-key", header_name="X-Custom-Key")
    assert "secret-api-key" not in repr(api_key)
    assert "X-Custom-Key" in repr(api_key)

    basic = BasicAuth(username="operator", password="secret-password")
    assert "secret-password" not in repr(basic)
    assert "operator" in repr(basic)

    for bad_val in ("abc\rdef", "abc\ndef", "abc\r\ndef"):
        with pytest.raises(ValueError):
            BearerTokenAuth(token=bad_val)
        with pytest.raises(ValueError):
            ApiKeyAuth(token=bad_val)
        with pytest.raises(ValueError):
            ApiKeyAuth(token="valid-key", header_name=bad_val)
        with pytest.raises(ValueError):
            BasicAuth(username=bad_val, password="valid")
        with pytest.raises(ValueError):
            BasicAuth(username="valid", password=bad_val)


class _HeaderCaptureServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, server_address: tuple[str, int]) -> None:
        self.lock = threading.Lock()
        self.captured_headers: list[dict[str, str]] = []
        super().__init__(server_address, _HeaderCaptureHandler)


class _HeaderCaptureHandler(BaseHTTPRequestHandler):
    server: _HeaderCaptureServer

    def log_message(self, format: str, *args: object) -> None:
        """Silence HTTP server logs during tests."""

    def do_GET(self) -> None:
        with self.server.lock:
            self.server.captured_headers.append({k.lower(): v for k, v in self.headers.items()})
        body = json.dumps([]).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def test_qt_rest_client_suppresses_auth_on_cross_origin_requests(qtbot: QtBot) -> None:
    """QtRestClient sends auth headers to same-origin URLs and omits them cross-origin."""
    same_origin_server = _HeaderCaptureServer(("127.0.0.1", 0))
    cross_origin_server = _HeaderCaptureServer(("127.0.0.1", 0))

    same_url = (
        f"http://{same_origin_server.server_address[0]}:{same_origin_server.server_address[1]}"
    )
    cross_url = (
        f"http://{cross_origin_server.server_address[0]}:{cross_origin_server.server_address[1]}"
    )

    t1 = threading.Thread(target=same_origin_server.serve_forever, daemon=True)
    t2 = threading.Thread(target=cross_origin_server.serve_forever, daemon=True)
    t1.start()
    t2.start()

    try:
        client = QtRestClient(
            base_url=same_url,
            timeout_ms=2000,
            auth_strategy=BearerTokenAuth(token="top-secret-token"),
        )

        def _get(target: str) -> None:
            ok: list[Any] = []
            err: list[Exception] = []
            client.get(target, ok.append, err.append)
            qtbot.waitUntil(lambda: bool(ok or err), timeout=3000)
            assert err == []

        # Relative path -> same origin -> Authorization sent
        _get("/items")
        assert same_origin_server.captured_headers[-1].get("authorization") == (
            "Bearer top-secret-token"
        )

        # Matching absolute URL -> same origin -> Authorization sent
        _get(f"{same_url}/items")
        assert same_origin_server.captured_headers[-1].get("authorization") == (
            "Bearer top-secret-token"
        )

        # Different port (cross-origin) -> Authorization suppressed
        _get(f"{cross_url}/items")
        assert "authorization" not in cross_origin_server.captured_headers[-1]
    finally:
        same_origin_server.shutdown()
        same_origin_server.server_close()
        cross_origin_server.shutdown()
        cross_origin_server.server_close()
        t1.join(timeout=2.0)
        t2.join(timeout=2.0)


def test_rest_item_repository_percent_encodes_item_ids() -> None:
    """_item_path percent-encodes slashes, query delimiters, and fragments in IDs."""
    assert _item_path("/items", "a/b?x=1#frag") == "/items/a%2Fb%3Fx%3D1%23frag"
    assert _item_path("", "a/b?x=1#frag") == "a%2Fb%3Fx%3D1%23frag"


def test_scene_projection_deduplicates_colliding_group_slugs() -> None:
    """build_scene deduplicates colliding group_id slugs deterministically."""
    service = SceneProjectionService()
    records = [
        RecordDto(
            id=idx,
            code=f"CAT-{idx}",
            title=f"Item {idx}",
            category=category,
            status="active",
            priority=2,
            description="",
            tags=(),
            created_at="2026-01-01T00:00:00+00:00",
            updated_at="2026-01-01T00:00:00+00:00",
        )
        for idx, category in enumerate(("Ops", "ops", "Ops-2", "Ops 2"), start=1)
    ]

    snapshot = service.build_scene(records)
    group_ids = [grp.group_id for grp in snapshot.groups]
    assert group_ids == ["ops", "ops-2", "ops-2-2", "ops-2-3"]
    assert len(set(group_ids)) == 4


def test_scene_3d_bridge_select_object_clears_group_selection() -> None:
    """Selecting an object clears any prior group selection on bridge and models."""
    objects_model = SceneObjectListModel()
    groups_model = SceneGroupListModel()
    bridge = Scene3DBridge(objects_model=objects_model, groups_model=groups_model)

    groups_model.set_groups(
        [
            SceneGroupDto("grp-a", "Group A", -100.0, 0.0, 148.0, 148.0, "#38bdf8", 1),
            SceneGroupDto("grp-b", "Group B", 100.0, 0.0, 148.0, 148.0, "#34d399", 1),
        ]
    )
    objects_model.set_objects(
        [
            SceneObjectDto(
                object_id="obj-1",
                record_id=1,
                code="A-1",
                title="Obj One",
                category="Group A",
                group_id="grp-a",
                status="active",
                priority=2,
                description="",
                tags=(),
                geometry_type="cube",
                pos_x=-100.0,
                pos_y=42.5,
                pos_z=0.0,
                scale_x=0.56,
                scale_y=0.85,
                scale_z=0.56,
                color_hex="#22c55e",
                visual_state="normal",
            ),
            SceneObjectDto(
                object_id="obj-2",
                record_id=2,
                code="B-1",
                title="Obj Two",
                category="Group B",
                group_id="grp-b",
                status="active",
                priority=3,
                description="",
                tags=(),
                geometry_type="cylinder",
                pos_x=100.0,
                pos_y=57.5,
                pos_z=0.0,
                scale_x=0.54,
                scale_y=1.15,
                scale_z=0.54,
                color_hex="#22c55e",
                visual_state="normal",
            ),
        ]
    )

    bridge.selectGroup("grp-a")
    assert bridge.selectedGroupId == "grp-a"
    assert objects_model.index(0, 0).data(SceneObjectListModel.IS_GROUP_SELECTED_ROLE) is True
    assert groups_model.index(0, 0).data(SceneGroupListModel.IS_SELECTED_ROLE) is True

    bridge.selectObject("obj-2")
    assert bridge.selectedObjectId == "obj-2"
    assert bridge.selectedGroupId == ""
    assert objects_model.index(0, 0).data(SceneObjectListModel.IS_GROUP_SELECTED_ROLE) is False
    assert objects_model.index(1, 0).data(SceneObjectListModel.IS_SELECTED_ROLE) is True
    assert groups_model.index(0, 0).data(SceneGroupListModel.IS_SELECTED_ROLE) is False


def test_packaging_build_commands_and_dry_run(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """packaging/build.py constructs valid commands for all modes and supports --dry-run."""
    build_mod = _load_packaging_build_module()
    project_root = build_mod.PROJECT_ROOT
    build_command = build_mod.build_command
    build_main = build_mod.main

    out_dir = tmp_path / "dist_out"

    editable_cmd = build_command("editable", out_dir)
    assert editable_cmd == [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--no-build-isolation",
        "--no-deps",
        "-e",
        str(project_root),
    ]

    wheel_cmd = build_command("wheel", out_dir)
    assert out_dir.is_dir()
    assert wheel_cmd == [
        sys.executable,
        "-m",
        "pip",
        "wheel",
        "--no-build-isolation",
        "--no-deps",
        "--wheel-dir",
        str(out_dir),
        str(project_root),
    ]

    deploy_cmd = build_command("pyside6-deploy", out_dir)
    assert "pyside6-deploy" in deploy_cmd[0]
    assert deploy_cmd[1:] == [str(project_root / "main.py"), "--name", "DataManager"]

    with pytest.raises(ValueError):
        build_command("unknown-mode", out_dir)

    rc = build_main(["--mode", "wheel", "--output-dir", str(out_dir), "--dry-run"])
    assert rc == 0
    captured = capsys.readouterr()
    assert "DRY_RUN:" in captured.out
    assert str(out_dir) in captured.out


def test_rest_item_repository_configure_translates_crlf_to_validation_error() -> None:
    """RestItemRepository.configure translates CRLF auth ValueError to ValidationError."""
    repository = RestItemRepository()
    with pytest.raises(ValidationError) as exc_info:
        repository.configure(
            "https://api.example.com",
            5000,
            auth_type="bearer",
            token="bad\r\ntoken",
        )
    assert "auth" in exc_info.value.field_errors
