from __future__ import annotations


class MissingRequiredFieldError(RuntimeError):
    pass


class SnapshotPropagationError(RuntimeError):
    pass
