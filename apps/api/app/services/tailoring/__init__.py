"""Resume tailoring: facts stay fixed, language and ordering may change."""

from app.services.tailoring.service import (
    TailoringError,
    TailoringIntegrityError,
    build_plan_for,
    delete_tailoring,
    find_reusable,
    generate_outputs,
    list_tailorings,
    load_tailoring,
    preview_key,
    regenerate_outputs,
    serialize_tailoring,
    set_edit_status,
    tailoring_download,
)

__all__ = [
    "TailoringError",
    "TailoringIntegrityError",
    "build_plan_for",
    "delete_tailoring",
    "find_reusable",
    "generate_outputs",
    "list_tailorings",
    "load_tailoring",
    "preview_key",
    "regenerate_outputs",
    "serialize_tailoring",
    "set_edit_status",
    "tailoring_download",
]
