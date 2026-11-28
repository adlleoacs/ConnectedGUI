"""Long-running application workflows for sample data generation and JSON export."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
import json
from pathlib import Path
import tempfile
import uuid

from application.dto.record_dto import CreateRecordRequest, RecordQuery
from application.exceptions import ValidationError
from application.services.record_service import RecordService

_SAMPLE_CATEGORIES: tuple[str, ...] = (
    "Engineering",
    "Operations",
    "Finance",
    "Inventory",
    "Quality",
)
_SAMPLE_STATUSES: tuple[str, ...] = ("active", "draft", "archived", "flagged")
_SAMPLE_PRIORITIES: tuple[int, ...] = (1, 2, 3, 4)
_SAMPLE_TAGS: tuple[tuple[str, ...], ...] = (
    ("baseline", "verified"),
    ("audit", "q1"),
    ("core", "monitoring"),
    ("routine",),
    ("priority", "review"),
)


class DataSyncWorkflow:
    """Coordinates chunked sample record generation and paginated JSON export."""

    def __init__(self, record_service: RecordService) -> None:
        self._record_service = record_service

    def generate_sample_records(
        self,
        count: int,
        chunk_size: int = 250,
        on_progress: Callable[[int, int, str], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> int:
        """Generate and insert realistic sample records in chunks."""
        field_errors: dict[str, str] = {}
        if count < 0:
            field_errors["count"] = "Count must be 0 or greater."
        if chunk_size < 1:
            field_errors["chunk_size"] = "Chunk size must be at least 1."
        if field_errors:
            raise ValidationError("Invalid sample generation parameters", field_errors)

        if count == 0:
            return 0

        run_token = uuid.uuid4().hex[:8].upper()
        inserted_total = 0

        for start in range(0, count, chunk_size):
            if is_cancelled is not None and is_cancelled():
                break

            end = min(start + chunk_size, count)
            chunk: list[CreateRecordRequest] = []

            for index in range(start + 1, end + 1):
                category = _SAMPLE_CATEGORIES[(index - 1) % len(_SAMPLE_CATEGORIES)]
                status = _SAMPLE_STATUSES[(index - 1) % len(_SAMPLE_STATUSES)]
                priority = _SAMPLE_PRIORITIES[
                    ((index - 1) + (index - 1) // len(_SAMPLE_STATUSES))
                    % len(_SAMPLE_PRIORITIES)
                ]
                if status == "archived" and priority == 4:
                    # Respect domain rule: archived records cannot have CRITICAL priority.
                    priority = 2
                tags = _SAMPLE_TAGS[(index - 1) % len(_SAMPLE_TAGS)]

                chunk.append(
                    CreateRecordRequest(
                        code=f"SMP-{run_token}-{index:05d}",
                        title=f"{category} Sample Record #{index}",
                        category=category,
                        status=status,
                        priority=priority,
                        description=(
                            f"Generated {category.lower()} record {index} "
                            f"from batch {run_token}."
                        ),
                        tags=tags,
                    )
                )

            inserted = self._record_service.bulk_create_records(chunk)
            inserted_total += inserted

            if on_progress is not None:
                on_progress(
                    inserted_total,
                    count,
                    f"Generated {inserted_total} of {count} sample records",
                )

        return inserted_total

    def export_records_to_json(
        self,
        output_path: Path,
        page_size: int = 500,
        on_progress: Callable[[int, int, str], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> int:
        """Stream all local records page-by-page into a JSON array file."""
        if page_size < 1 or page_size > 500:
            raise ValidationError(
                "Invalid export page size",
                {"page_size": "Page size must be between 1 and 500."},
            )

        output_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path: Path | None = None
        exported_count = 0
        cancelled = False

        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=output_path.parent,
                prefix=f".{output_path.stem}_",
                suffix=".tmp",
                delete=False,
            ) as handle:
                temp_path = Path(handle.name)
                handle.write("[\n")
                first_item = True
                page = 1

                while True:
                    if is_cancelled is not None and is_cancelled():
                        cancelled = True
                        break

                    paged = self._record_service.list_records(
                        RecordQuery(page=page, page_size=page_size)
                    )

                    for dto in paged.items:
                        if not first_item:
                            handle.write(",\n")
                        else:
                            first_item = False
                        handle.write(json.dumps(asdict(dto), indent=2))
                        exported_count += 1

                    if on_progress is not None:
                        on_progress(
                            exported_count,
                            paged.total_count,
                            f"Exported {exported_count} of {paged.total_count} records",
                        )

                    if page >= paged.total_pages or not paged.items:
                        break
                    page += 1

                handle.write("\n]\n")

            if cancelled:
                if temp_path is not None:
                    temp_path.unlink(missing_ok=True)
                return exported_count

            if temp_path is not None:
                temp_path.replace(output_path)
            return exported_count
        except Exception:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
            raise
