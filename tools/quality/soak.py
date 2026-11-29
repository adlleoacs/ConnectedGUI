"""Headless memory soak script (200 iterations of create 500 -> list -> build scene -> delete)."""

from __future__ import annotations

import resource
import tempfile
import tracemalloc
from pathlib import Path

from application.dto.record_dto import CreateRecordRequest, RecordQuery
from application.services.record_service import RecordService
from application.services.scene_projection_service import SceneProjectionService
from data_access.persistence.sqlite.connection import SqliteConnectionManager
from data_access.persistence.sqlite.migrations.migrator import SqliteMigrator
from data_access.persistence.sqlite.repositories.sqlite_record_repository import (
    SqliteRecordRepository,
)


def main() -> int:
    """Execute 200 headless workload iterations while tracking tracemalloc and RSS."""
    tracemalloc.start()
    samples: list[tuple[int, float, float, float]] = []

    with tempfile.TemporaryDirectory() as tmpdir:
        manager = SqliteConnectionManager(Path(tmpdir) / "soak.db")
        SqliteMigrator(manager).migrate()
        record_service = RecordService(SqliteRecordRepository(manager))
        scene_service = SceneProjectionService(record_service)

        try:
            for iteration in range(1, 201):
                requests = [
                    CreateRecordRequest(
                        code=f"SOAK-{iteration:03d}-{idx:03d}",
                        title=f"Soak Record {iteration}-{idx}",
                        category=f"Group-{idx % 6}",
                        status="active" if idx % 2 == 0 else "draft",
                        priority=(idx % 4) + 1,
                        description="Soak test record payload",
                        tags=("soak",),
                    )
                    for idx in range(500)
                ]
                record_service.bulk_create_records(requests)
                paged = record_service.list_records(RecordQuery(page=1, page_size=500))
                scene_service.build_scene(paged.items)

                for rec in paged.items:
                    record_service.delete_record(rec.id)

                if iteration % 20 == 0 or iteration == 1:
                    cur_b, peak_b = tracemalloc.get_traced_memory()
                    rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
                    samples.append(
                        (
                            iteration,
                            round(cur_b / (1024.0 * 1024.0), 3),
                            round(peak_b / (1024.0 * 1024.0), 3),
                            round(rss_mb, 2),
                        )
                    )
        finally:
            manager.close()
            tracemalloc.stop()

    print("Iteration | Tracemalloc Current (MiB) | Tracemalloc Peak (MiB) | Max RSS (MiB)")
    print("--- | --- | --- | ---")
    for iteration, cur_mib, peak_mib, rss_mb in samples:
        print(f"{iteration} | {cur_mib:.3f} | {peak_mib:.3f} | {rss_mb:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
