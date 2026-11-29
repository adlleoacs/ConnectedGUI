"""Real-display QtQuick3D rendering benchmark across progressive scene sizes."""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QGuiApplication, QSurfaceFormat
from PySide6.QtQuick import QQuickView
from PySide6.QtQuick3D import QQuick3D
from PySide6.QtWidgets import QApplication

from application.dto.record_dto import RecordDto
from application.services.scene_projection_service import SceneProjectionService
from presentation.models.scene_list_model import (
    Scene3DBridge,
    SceneGroupListModel,
    SceneObjectListModel,
)


def _make_records(count: int) -> list[RecordDto]:
    statuses = ("active", "draft", "archived", "flagged")
    return [
        RecordDto(
            id=idx + 1,
            code=f"R3D-{idx:05d}",
            title=f"Render Node {idx}",
            category=f"Zone-{idx % 10}",
            status=statuses[idx % len(statuses)],
            priority=(idx % 4) + 1,
            description=f"3D benchmark object #{idx}",
            tags=("bench",),
            created_at="2026-01-01T00:00:00+00:00",
            updated_at="2026-01-01T00:00:00+00:00",
        )
        for idx in range(count)
    ]


def _git_short_sha() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (subprocess.SubprocessError, OSError):
        return "unknown"


def _benchmark_scene_size(
    app: QApplication,
    quick_view: QQuickView,
    bridge: Scene3DBridge,
    objects_model: SceneObjectListModel,
    groups_model: SceneGroupListModel,
    service: SceneProjectionService,
    scene_size: int,
    duration_s: float,
) -> dict[str, Any]:
    snapshot = service.build_scene(_make_records(scene_size))
    objects_model.set_objects(snapshot.objects)
    groups_model.set_groups(snapshot.groups)
    bridge.set_counts(len(snapshot.objects), len(snapshot.groups))
    bridge.resetCamera()

    frame_times_ms: list[float] = []
    last_ts = time.perf_counter()
    start_ts = last_ts

    def _on_frame_swapped() -> None:
        nonlocal last_ts
        now = time.perf_counter()
        frame_times_ms.append((now - last_ts) * 1000.0)
        last_ts = now

    quick_view.frameSwapped.connect(_on_frame_swapped)

    orbit_timer = QTimer()
    orbit_timer.setInterval(16)

    def _tick() -> None:
        bridge.orbit(1.5, 0.0)
        quick_view.requestUpdate()

    orbit_timer.timeout.connect(_tick)
    orbit_timer.start()

    try:
        while (time.perf_counter() - start_ts) < duration_s:
            app.processEvents()
            time.sleep(0.002)
    finally:
        orbit_timer.stop()
        quick_view.frameSwapped.disconnect(_on_frame_swapped)

    elapsed = max(0.001, time.perf_counter() - start_ts)
    frames = len(frame_times_ms)
    avg_fps = round(frames / elapsed, 2)
    sorted_deltas = sorted(frame_times_ms) if frame_times_ms else [0.0]
    p95_idx = min(len(sorted_deltas) - 1, max(0, math.ceil(0.95 * len(sorted_deltas)) - 1))
    return {
        "scene_objects": scene_size,
        "groups": len(snapshot.groups),
        "frames": frames,
        "duration_s": round(elapsed, 3),
        "avg_fps": avg_fps,
        "p95_frame_ms": round(sorted_deltas[p95_idx], 2),
    }


def main(argv: list[str] | None = None) -> int:
    """Launch QtQuick3D scene and benchmark FPS across 100..5000 objects."""
    parser = argparse.ArgumentParser(description="Benchmark QtQuick3D scene rendering FPS.")
    parser.add_argument("--duration", type=float, default=5.0, help="Seconds per scene size.")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(f"docs/metrics/render_{_git_short_sha()}.json"),
    )
    args = parser.parse_args(argv)

    app = QApplication.instance()
    if not isinstance(app, QApplication):
        app = QApplication(sys.argv)

    if os.environ.get("QT_QPA_PLATFORM") not in {"offscreen", "minimal"}:
        QSurfaceFormat.setDefaultFormat(QQuick3D.idealSurfaceFormat(4))

    quick_view = QQuickView()
    quick_view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    quick_view.resize(960, 640)

    objects_model = SceneObjectListModel(quick_view)
    groups_model = SceneGroupListModel(quick_view)
    bridge = Scene3DBridge(objects_model, groups_model, parent=quick_view)

    ctx = quick_view.rootContext()
    ctx.setContextProperty("bridge", bridge)
    ctx.setContextProperty("objectsModel", objects_model)
    ctx.setContextProperty("groupsModel", groups_model)

    qml_path = Path(__file__).resolve().parents[2] / "presentation" / "qml" / "Scene3DView.qml"
    quick_view.setSource(QUrl.fromLocalFile(str(qml_path)))
    quick_view.show()

    wait_start = time.perf_counter()
    while (
        quick_view.status() != QQuickView.Status.Ready and (time.perf_counter() - wait_start) < 10.0
    ):
        app.processEvents()
        time.sleep(0.01)

    if quick_view.status() != QQuickView.Status.Ready:
        print(f"QML failed to load: {quick_view.errors()}", file=sys.stderr)
        return 1

    service = SceneProjectionService(None)
    results: list[dict[str, Any]] = []
    for size in (100, 500, 1000, 2500, 5000):
        res = _benchmark_scene_size(
            app,
            quick_view,
            bridge,
            objects_model,
            groups_model,
            service,
            size,
            args.duration,
        )
        results.append(res)
        print(
            f"objects={res['scene_objects']} frames={res['frames']} "
            f"avg_fps={res['avg_fps']} p95_frame_ms={res['p95_frame_ms']}"
        )

    quick_view.close()
    app.quit()

    payload = {
        "platform": QGuiApplication.platformName(),
        "commit_sha": _git_short_sha(),
        "results": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
