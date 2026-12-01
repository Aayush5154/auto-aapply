"""Typed tailoring failures that map cleanly onto API errors."""

from __future__ import annotations


class TailoringError(Exception):
    code = "tailoring_error"

    def __init__(self, message: str, *, code: str | None = None, details: dict | None = None):
        super().__init__(message)
        self.code = code or self.code
        self.details = details or {}


class TailoringIntegrityError(TailoringError):
    code = "tailoring_integrity_failed"


class TailoringOverflow(TailoringError):
    code = "tailoring_overflow"
