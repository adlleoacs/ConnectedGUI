"""Application service projecting structured records into 3D scene layouts."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
import math

from application.dto.record_dto import RecordDto, RecordQuery
from application.dto.scene_dto import (
    SceneGroupDto,
    SceneObjectDto,
    SceneSnapshotDto,
)
from application.exceptions import ValidationError
from application.services.record_service import RecordService

COLOR_SCHEMES: tuple[str, ...] = ("status", "priority", "category")
VISUAL_STATES: tuple[str, ...] = ("normal", "highlighted", "warning", "muted")

_STATUS_COLORS: dict[str, str] = {
    "active": "#22c55e",
    "draft": "#38bdf8",
    "archived": "#64748b",
    "flagged": "#f97316",
}

_PRIORITY_COLORS: dict[int, str] = {
    1: "#38bdf8",
    2: "#22c55e",
    3: "#eab308",
    4: "#ef4444",
}

_CATEGORY_PALETTE: tuple[str, ...] = (
    "#38bdf8",
    "#34d399",
    "#a78bfa",
    "#fb923c",
    "#f472b6",
    "#facc15",
    "#2dd4bf",
    "#60a5fa",
)

_PRIORITY_GEOMETRY: dict[int, tuple[str, float, float, float]] = {
    # (geometry_type, scale_x, scale_y, scale_z) — QtQuick3D base unit is 100
    1: ("cube", 0.50, 0.55, 0.50),
    2: ("cube", 0.56, 0.85, 0.56),
    3: ("cylinder", 0.54, 1.15, 0.54),
    4: ("cone", 0.60, 1.45, 0.60),
}

_PRIMITIVE_UNIT_HEIGHT = 100.0
_OBJECT_CELL_STEP = 96.0
_GROUP_PADDING = 52.0
_GROUP_SPACING = 110.0


def _slugify_group(category: str) -> str:
    """Create a deterministic identifier for a group category."""
    cleaned = "".join(ch.lower() if ch.isalnum() else "-" for ch in category.strip())
    collapsed = "-".join(part for part in cleaned.split("-") if part)
    return collapsed or "general"


def _default_demo_records() -> list[RecordDto]:
    """Return a structured 16-item modular system layout for empty databases."""
    specs = [
        ("CMP-01", "Primary Compute Node", "Compute Nodes", "active", 3, ("rack-a", "core")),
        ("CMP-02", "Worker Node Alpha", "Compute Nodes", "active", 2, ("rack-a", "worker")),
        ("CMP-03", "Worker Node Beta", "Compute Nodes", "draft", 2, ("rack-a", "worker")),
        ("CMP-04", "GPU Accelerator Pod", "Compute Nodes", "flagged", 4, ("rack-a", "gpu")),
        ("STR-01", "NVMe Pool Primary", "Storage Arrays", "active", 3, ("san", "nvme")),
        ("STR-02", "Archive Vault", "Storage Arrays", "archived", 1, ("san", "cold")),
        ("STR-03", "Replica Target", "Storage Arrays", "active", 2, ("san", "backup")),
        ("STR-04", "Cache Tier Array", "Storage Arrays", "active", 3, ("san", "cache")),
        ("NET-01", "Core Edge Router", "Network Gateways", "active", 4, ("edge", "bgp")),
        ("NET-02", "Ingress Switch A", "Network Gateways", "active", 2, ("lan", "switch")),
        ("NET-03", "Ingress Switch B", "Network Gateways", "draft", 2, ("lan", "switch")),
        ("NET-04", "Telemetry Collector", "Network Gateways", "flagged", 3, ("obs", "metrics")),
        ("CTL-01", "Master Controller", "Control Units", "active", 4, ("ctrl", "primary")),
        ("CTL-02", "Standby Controller", "Control Units", "active", 3, ("ctrl", "standby")),
        ("CTL-03", "Power Distribution Unit", "Control Units", "active", 2, ("power", "pdu")),
        ("CTL-04", "Diagnostics Relay", "Control Units", "archived", 1, ("diag", "aux")),
    ]
    return [
        RecordDto(
            id=idx,
            code=code,
            title=title,
            category=category,
            status=status,
            priority=priority,
            description=f"Modular system component {code} ({title}) in {category}.",
            tags=tags,
            created_at="2026-01-01T00:00:00+00:00",
            updated_at="2026-01-01T00:00:00+00:00",
        )
        for idx, (code, title, category, status, priority, tags) in enumerate(specs, start=1)
    ]


class SceneProjectionService:
    """Transforms application records into grouped, color-coded 3D scene DTOs."""

    def __init__(self, record_service: RecordService | None = None) -> None:
        self._record_service = record_service

    def load_scene(
        self,
        max_records: int = 120,
        *,
        color_scheme: str = "status",
        color_overrides: Mapping[str, str] | None = None,
        state_overrides: Mapping[str, str] | None = None,
    ) -> SceneSnapshotDto:
        """Load records from RecordService (or built-in demo layout) and project to 3D."""
        if max_records < 1:
            raise ValidationError(
                "max_records must be at least 1.",
                {"max_records": "Value must be >= 1."},
            )

        if self._record_service is not None:
            paged = self._record_service.list_records(
                RecordQuery(page=1, page_size=min(max_records, 500), sort_by="id")
            )
            if paged.items:
                return self.build_scene(
                    paged.items,
                    color_scheme=color_scheme,
                    color_overrides=color_overrides,
                    state_overrides=state_overrides,
                    source_label="Local SQLite Database",
                )

        return self.build_scene(
            _default_demo_records(),
            color_scheme=color_scheme,
            color_overrides=color_overrides,
            state_overrides=state_overrides,
            source_label="Built-in Demo Layout",
        )

    def build_scene(
        self,
        records: Sequence[RecordDto],
        *,
        color_scheme: str = "status",
        color_overrides: Mapping[str, str] | None = None,
        state_overrides: Mapping[str, str] | None = None,
        source_label: str = "Local SQLite Database",
    ) -> SceneSnapshotDto:
        """Group records by category and lay out 3D objects without overlap."""
        normalized_scheme = color_scheme.strip().lower()
        if normalized_scheme not in COLOR_SCHEMES:
            raise ValidationError(
                f"Unsupported 3D color scheme: '{color_scheme}'.",
                {"color_scheme": f"Choose one of: {', '.join(COLOR_SCHEMES)}."},
            )

        if not records:
            return SceneSnapshotDto(
                groups=(),
                objects=(),
                total_objects=0,
                color_scheme=normalized_scheme,
                source_label=source_label,
            )

        grouped: dict[str, list[RecordDto]] = defaultdict(list)
        for record in records:
            category = record.category.strip() or "General"
            grouped[category].append(record)

        sorted_categories = sorted(grouped.keys(), key=lambda c: (c.lower(), c))
        group_layouts: list[tuple[str, str, list[RecordDto], int, int, float, float, str]] = []
        used_group_ids: set[str] = set()
        for cat_idx, category in enumerate(sorted_categories):
            members = sorted(grouped[category], key=lambda item: item.code)
            cols = max(1, math.ceil(math.sqrt(len(members))))
            rows = math.ceil(len(members) / cols)
            plate_width = cols * _OBJECT_CELL_STEP + _GROUP_PADDING
            plate_depth = rows * _OBJECT_CELL_STEP + _GROUP_PADDING
            group_color = _CATEGORY_PALETTE[cat_idx % len(_CATEGORY_PALETTE)]
            base_slug = _slugify_group(category)
            group_id = base_slug
            suffix = 2
            while group_id in used_group_ids:
                group_id = f"{base_slug}-{suffix}"
                suffix += 1
            used_group_ids.add(group_id)
            group_layouts.append(
                (group_id, category, members, cols, rows, plate_width, plate_depth, group_color)
            )

        cluster_cols = max(1, math.ceil(math.sqrt(len(group_layouts))))
        cluster_rows = math.ceil(len(group_layouts) / cluster_cols)

        col_widths = [0.0] * cluster_cols
        row_depths = [0.0] * cluster_rows
        for idx, layout in enumerate(group_layouts):
            r = idx // cluster_cols
            c = idx % cluster_cols
            col_widths[c] = max(col_widths[c], layout[5])
            row_depths[r] = max(row_depths[r], layout[6])

        total_cluster_w = sum(col_widths) + max(0, cluster_cols - 1) * _GROUP_SPACING
        total_cluster_d = sum(row_depths) + max(0, cluster_rows - 1) * _GROUP_SPACING

        col_centers: list[float] = []
        cursor_x = -total_cluster_w / 2.0
        for w in col_widths:
            col_centers.append(cursor_x + w / 2.0)
            cursor_x += w + _GROUP_SPACING

        row_centers: list[float] = []
        cursor_z = -total_cluster_d / 2.0
        for d in row_depths:
            row_centers.append(cursor_z + d / 2.0)
            cursor_z += d + _GROUP_SPACING

        group_dtos: list[SceneGroupDto] = []
        object_dtos: list[SceneObjectDto] = []
        color_map = color_overrides or {}
        state_map = state_overrides or {}

        for idx, (
            group_id,
            category,
            members,
            cols,
            rows,
            plate_width,
            plate_depth,
            group_color,
        ) in enumerate(group_layouts):
            cluster_r = idx // cluster_cols
            cluster_c = idx % cluster_cols
            center_x = col_centers[cluster_c]
            center_z = row_centers[cluster_r]

            group_dtos.append(
                SceneGroupDto(
                    group_id=group_id,
                    label=category,
                    center_x=center_x,
                    center_z=center_z,
                    width=plate_width,
                    depth=plate_depth,
                    color_hex=group_color,
                    object_count=len(members),
                )
            )

            start_x = center_x - ((cols - 1) * _OBJECT_CELL_STEP) / 2.0
            start_z = center_z - ((rows - 1) * _OBJECT_CELL_STEP) / 2.0

            for m_idx, record in enumerate(members):
                local_r = m_idx // cols
                local_c = m_idx % cols
                pos_x = start_x + local_c * _OBJECT_CELL_STEP
                pos_z = start_z + local_r * _OBJECT_CELL_STEP

                geom_type, scale_x, scale_y, scale_z = _PRIORITY_GEOMETRY.get(
                    record.priority,
                    ("cube", 0.56, 0.85, 0.56),
                )
                pos_y = (scale_y * _PRIMITIVE_UNIT_HEIGHT) / 2.0

                object_id = (
                    f"rec-{record.id}"
                    if record.id is not None
                    else f"code-{record.code}"
                )
                resolved_color = color_map.get(object_id) or self._resolve_color(
                    record=record,
                    scheme=normalized_scheme,
                    group_color=group_color,
                )
                resolved_state = state_map.get(object_id) or self._resolve_state(record)

                object_dtos.append(
                    SceneObjectDto(
                        object_id=object_id,
                        record_id=record.id,
                        code=record.code,
                        title=record.title,
                        category=category,
                        group_id=group_id,
                        status=record.status,
                        priority=record.priority,
                        description=record.description,
                        tags=record.tags,
                        geometry_type=geom_type,
                        pos_x=pos_x,
                        pos_y=pos_y,
                        pos_z=pos_z,
                        scale_x=scale_x,
                        scale_y=scale_y,
                        scale_z=scale_z,
                        color_hex=resolved_color,
                        visual_state=resolved_state,
                    )
                )

        return SceneSnapshotDto(
            groups=tuple(group_dtos),
            objects=tuple(object_dtos),
            total_objects=len(object_dtos),
            color_scheme=normalized_scheme,
            source_label=source_label,
        )

    @staticmethod
    def _resolve_color(
        *,
        record: RecordDto,
        scheme: str,
        group_color: str,
    ) -> str:
        if scheme == "status":
            return _STATUS_COLORS.get(record.status.lower(), "#38bdf8")
        if scheme == "priority":
            return _PRIORITY_COLORS.get(record.priority, "#22c55e")
        return group_color

    @staticmethod
    def _resolve_state(record: RecordDto) -> str:
        status = record.status.lower()
        if status == "flagged":
            return "warning"
        if status == "archived":
            return "muted"
        return "normal"
