"""Shapes shared by several endpoints."""

from attendance.db import Record


def snapshot_url(name: str) -> str | None:
    return f"/api/images/snapshots/{name}" if name else None


def record_view(record: Record | None) -> dict:
    return {
        "check_in": record.check_in if record else None,
        "check_out": record.check_out if record else None,
        "source": record.source if record else None,
        "note": record.note if record else "",
        "snapshot": snapshot_url(record.snapshot) if record else None,
    }
