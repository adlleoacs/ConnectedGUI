"""Data transfer objects for 3D scene visualization."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SceneGroupDto:
    """Represents a spatial modular group platform in the 3D scene."""

    group_id: str
    label: str
    center_x: float
    center_z: float
    width: float
    depth: float
    color_hex: str
    object_count: int


@dataclass(frozen=True, slots=True)
class SceneObjectDto:
    """Represents an individual 3D object mapped from an application record."""

    object_id: str
    record_id: int | None
    code: str
    title: str
    category: str
    group_id: str
    status: str
    priority: int
    description: str
    tags: tuple[str, ...]
    geometry_type: str
    pos_x: float
    pos_y: float
    pos_z: float
    scale_x: float
    scale_y: float
    scale_z: float
    color_hex: str
    visual_state: str


@dataclass(frozen=True, slots=True)
class SceneSnapshotDto:
    """Complete immutable 3D scene projection snapshot."""

    groups: tuple[SceneGroupDto, ...]
    objects: tuple[SceneObjectDto, ...]
    total_objects: int
    color_scheme: str
    source_label: str
