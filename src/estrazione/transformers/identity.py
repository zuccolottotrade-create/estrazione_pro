from __future__ import annotations

from typing import Any, Iterable


def identity_transform(rows: Iterable[dict[str, Any]]) -> Iterable[dict[str, Any]]:
    # Placeholder: qui inserirai pulizia/normalizzazione.
    yield from rows
