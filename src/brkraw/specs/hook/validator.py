from __future__ import annotations

from collections.abc import Mapping
from typing import Any, List

CONVERTER_KEYS = {"get_dataobj", "get_affine", "convert"}
# Flag keys: a bool, not a callable. raw_only=True declares that the hook's convert reconstructs
# raw-data-only scans (no 2dseq/visu_pars).
# frame_range=True declares that the hook's get_dataobj returns only the asked frames itself.
CONVERTER_FLAG_KEYS = {"raw_only", "frame_range"}


def validate_hook(hook: Any, *, raise_on_error: bool = True) -> List[str]:
    errors: List[str] = []
    if not isinstance(hook, Mapping):
        errors.append("converter_hook: must be a mapping.")
    else:
        for key, value in hook.items():
            if key in CONVERTER_FLAG_KEYS:
                if not isinstance(value, bool):
                    errors.append(f"converter_hook[{key!r}]: must be a bool.")
                continue
            if key not in CONVERTER_KEYS:
                errors.append(f"converter_hook: invalid key {key!r}.")
            if not callable(value):
                errors.append(f"converter_hook[{key!r}]: must be callable.")
    if errors and raise_on_error:
        raise ValueError("Invalid converter hook:\n" + "\n".join(errors))
    return errors

