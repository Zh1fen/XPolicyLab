import os
from pathlib import Path


def resolve_executable(root, value):
    """Keep a venv's Python symlink: realpath would select its base interpreter."""
    path = Path(value).expanduser()
    return Path(os.path.abspath(path if path.is_absolute() else Path(root) / path))


class ValidationError(ValueError):
    pass


def integer(value, name, low, high):
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValidationError(f"{name} 必须是 {low}–{high} 的整数")
    return value
