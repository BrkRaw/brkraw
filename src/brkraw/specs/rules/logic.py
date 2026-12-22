from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, List, Dict, Optional, Tuple, Union

import yaml

from ...core import config as config_module
from ..remapper import load_spec, map_parameters
from .validator import validate_rules
import logging

logger = logging.getLogger(__name__)

RULE_CATEGORIES = ("info_spec", "metadata_spec", "converter_hook")
SPEC_CATEGORIES = ("info_spec", "metadata_spec")


def _iter_rule_files(rules_dir: Path) -> List[Path]:
    if not rules_dir.exists():
        return []
    files = list(rules_dir.rglob("*.yaml")) + list(rules_dir.rglob("*.yml"))
    return sorted({p.resolve() for p in files})


_RULE_FILE_CACHE: Dict[Path, Tuple[Tuple[int, int], Dict[str, Any]]] = {}


def clear_rule_file_cache() -> None:
    _RULE_FILE_CACHE.clear()


def _load_rule_file(path: Path) -> Dict[str, Any]:
    try:
        st = path.stat()
        stamp: Optional[Tuple[int, int]] = (st.st_mtime_ns, st.st_size)
    except OSError:
        stamp = None
    if stamp is not None:
        entry = _RULE_FILE_CACHE.get(path)
        if entry is not None and entry[0] == stamp:
            return copy.deepcopy(entry[1])
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"Rule file must be a mapping: {path}")
    if stamp is not None:
        _RULE_FILE_CACHE[path] = (stamp, copy.deepcopy(data))
    return data


def _resolve_spec_path(use: str, base: Path) -> Path:
    candidate = Path(use)
    if candidate.is_absolute():
        return candidate
    if candidate.parts and candidate.parts[0] == "specs":
        return base / candidate
    return base / "specs" / candidate


def _resolve_rule_use(rule: Dict[str, Any], *, base: Path) -> Optional[Path]:
    use = rule.get("use")
    if not isinstance(use, str):
        return None
    version = rule.get("version") if isinstance(rule.get("version"), str) else None
    category = rule.get("__category__") if isinstance(rule.get("__category__"), str) else None
    try:
        from ...apps.addon.core import resolve_spec_reference
    except Exception:
        resolve_spec_reference = None
    if resolve_spec_reference is None:
        return _resolve_spec_path(use, base)
    return resolve_spec_reference(use, category=category, version=version, root=base)


def _resolve_operand(value: Any, bindings: Dict[str, Any]) -> Any:
    if isinstance(value, str) and value.startswith("$"):
        return bindings.get(value[1:])
    return value


def _eval_expr(expr: Any, bindings: Dict[str, Any]) -> bool:
    if expr is None:
        return True
    if not isinstance(expr, dict):
        raise ValueError(f"Rule if must be a mapping, got {type(expr)!r}")
    if len(expr) != 1:
        raise ValueError("Rule if must contain a single operator.")
    op, args = next(iter(expr.items()))
    if op == "any":
        return any(_eval_expr(item, bindings) for item in args)
    if op == "all":
        return all(_eval_expr(item, bindings) for item in args)
    if op == "not":
        return not _eval_expr(args, bindings)
    if op == "always":
        if not isinstance(args, bool):
            raise ValueError("always expects a boolean.")
        return args

    if not isinstance(args, (list, tuple)) or len(args) != 2:
        raise ValueError(f"Operator {op!r} requires two arguments.")
    left = _resolve_operand(args[0], bindings)
    right = _resolve_operand(args[1], bindings)

    if left is None or right is None:
        if op == "eq":
            return left == right
        if op == "ne":
            return left != right
        return False

    if op == "eq":
        return left == right
    if op == "ne":
        return left != right
    if op == "in":
        try:
            return left in right
        except TypeError:
            return False
    if op == "regex":
        import re
        if left is None:
            return False
        return re.search(str(right), str(left)) is not None
    if op == "startswith":
        if left is None:
            return False
        return str(left).startswith(str(right))
    if op == "contains":
        if left is None:
            return False
        if isinstance(left, (list, tuple, set)):
            return right in left
        return str(right) in str(left)
    if op == "gt":
        return left > right
    if op == "ge":
        return left >= right
    if op == "lt":
        return left < right
    if op == "le":
        return left <= right
    raise ValueError(f"Unsupported operator: {op}")


def _load_rule_transforms(rule: Dict[str, Any], base: Path) -> Dict[str, Any]:
    transforms = rule.get("__transforms__")
    if isinstance(transforms, dict):
        return transforms
    category = rule.get("__category__") if isinstance(rule.get("__category__"), str) else None
    if category and category not in SPEC_CATEGORIES:
        return {}
    use = rule.get("use")
    if not isinstance(use, str):
        return {}
    spec_path = rule.get("__spec_path__")
    if isinstance(spec_path, Path):
        _, transforms = load_spec(spec_path, validate=False)
        return transforms
    spec_path = _resolve_rule_use(rule, base=base)
    if isinstance(spec_path, Path) and spec_path.exists():
        _, transforms = load_spec(spec_path, validate=False)
        return transforms
    return {}


def rule_matches(
    source: Any,
    rule: Dict[str, Any],
    *,
    base: Path,
) -> bool:
    when = rule.get("when")
    if when is None:
        logger.debug("Rule %r: no 'when' clause, matches by default.", rule.get("name"))
        return True
    if not isinstance(when, dict):
        raise ValueError("Rule 'when' must be a mapping.")
    transforms = _load_rule_transforms(rule, base)
    bindings = map_parameters(source, when, transforms, validate=False)
    logger.debug("Rule %r: when bindings=%s", rule.get("name"), bindings)
    try:
        matched = _eval_expr(rule.get("if"), bindings)
        logger.debug(
            "Rule %r: bindings=%s if=%s matched=%s",
            rule.get("name"),
            bindings,
            rule.get("if"),
            matched,
        )
        return matched
    except Exception as exc:
        name = rule.get("name", "<unnamed>")
        raise ValueError(f"Rule {name!r} evaluation failed: {exc}") from exc


RULE_MODES = ("replace", "overlay")
SIDECAR_ONLY = "only"


def _rule_priority(rule: Dict[str, Any]) -> int:
    value = rule.get("priority", 0)
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value


def _rule_mode(rule: Dict[str, Any]) -> str:
    mode = rule.get("mode", "replace")
    if mode not in RULE_MODES:
        raise ValueError(f"Rule {rule.get('name', '<unnamed>')!r}: unknown mode {mode!r}.")
    if mode == "overlay" and rule.get("__category__") == "converter_hook":
        raise ValueError(
            f"Rule {rule.get('name', '<unnamed>')!r}: mode 'overlay' is not allowed on converter_hook."
        )
    if "sidecar" in rule:
        name = rule.get("name", "<unnamed>")
        if rule["sidecar"] != SIDECAR_ONLY:
            raise ValueError(f"Rule {name!r}: unknown sidecar value {rule['sidecar']!r}.")
        if mode != "overlay":
            raise ValueError(f"Rule {name!r}: 'sidecar' is only allowed with mode 'overlay'.")
        category = rule.get("__category__")
        if category is not None and category != "metadata_spec":
            raise ValueError(f"Rule {name!r}: 'sidecar' is only allowed on metadata_spec.")
    return mode


def _rule_use_value(
    rule: Dict[str, Any], *, base: Path, resolve_paths: bool
) -> Optional[Union[str, Path]]:
    use = rule.get("use")
    if not isinstance(use, str):
        logger.debug("Rule %r matched but has no usable 'use' entry.", rule.get("name"))
        return None
    if not resolve_paths:
        return use
    spec_path = rule.get("__spec_path__")
    if isinstance(spec_path, Path):
        return spec_path
    return _resolve_spec_path(use, base)


def select_rule_specs(
    source: Any,
    rules: List[Dict[str, Any]],
    *,
    base: Path,
    resolve_paths: bool = True,
    with_sidecar: bool = False,
) -> Any:
    """Select the base spec and the overlay specs for a source.

    Entries are sorted (stable) by ``priority`` ascending and walked in order;
    a matching ``replace`` entry sets the base and drops the overlays collected
    before it, a matching ``overlay`` entry is appended to the overlay list.

    Returns:
        Tuple of (base, overlays). ``base`` is None when no replace entry matched.
        With ``with_sidecar=True`` a third item lists the selected overlays that
        carry ``sidecar: only`` (a subset of ``overlays``, same order).
    """
    ordered = sorted(
        (r for r in rules if isinstance(r, dict)),
        key=_rule_priority,
    )
    selected: Optional[Union[str, Path]] = None
    overlays: List[Union[str, Path]] = []
    owners: List[Union[str, Path]] = []
    for rule in ordered:
        logger.debug("Evaluating rule %r (use=%r).", rule.get("name"), rule.get("use"))
        try:
            mode = _rule_mode(rule)
            matched = rule_matches(source, rule, base=base)
        except Exception as exc:
            logger.debug(
                "Rule %r evaluation failed: %s",
                rule.get("name"),
                exc,
                exc_info=True,
            )
            continue
        logger.debug("Rule %r: match=%s", rule.get("name"), matched)
        if not matched:
            continue
        value = _rule_use_value(rule, base=base, resolve_paths=resolve_paths)
        if value is None:
            continue
        if mode == "overlay":
            overlays.append(value)
            if rule.get("sidecar") == SIDECAR_ONLY:
                owners.append(value)
        else:
            selected = value
            overlays = []
            owners = []
        logger.debug("Rule %r matched (mode=%s), use=%r.", rule.get("name"), mode, value)
    logger.debug("Rule selection result: base=%r overlays=%r", selected, overlays)
    if with_sidecar:
        return selected, overlays, owners
    return selected, overlays


def select_rule_use(
    source: Any,
    rules: List[Dict[str, Any]],
    *,
    base: Path,
    resolve_paths: bool = True,
) -> Optional[Union[str, Path]]:
    """Return the last matching replace entry's ``use`` (priority order)."""
    selected, _ = select_rule_specs(source, rules, base=base, resolve_paths=resolve_paths)
    return selected


def _rename_transforms(node: Any, mapping: Dict[str, str]) -> Any:
    if isinstance(node, dict):
        out: Dict[Any, Any] = {}
        for key, value in node.items():
            if key == "transform":
                if isinstance(value, str):
                    value = mapping.get(value, value)
                elif isinstance(value, list):
                    value = [mapping.get(v, v) if isinstance(v, str) else v for v in value]
            else:
                value = _rename_transforms(value, mapping)
            out[key] = value
        return out
    if isinstance(node, list):
        return [_rename_transforms(v, mapping) for v in node]
    return node


def merge_specs(
    specs: List[Tuple[Dict[str, Any], Dict[str, Any]]],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Merge (spec, transforms) pairs field by field; later pairs win.

    Each field keeps the transforms of the spec it came from: when an overlay
    transform name collides with a different callable already present, the
    overlay's copy is renamed inside the overlay's fields.
    """
    if not specs:
        return {}, {}
    base_spec, base_transforms = specs[0]
    merged: Dict[str, Any] = dict(base_spec)
    transforms: Dict[str, Any] = dict(base_transforms)
    for idx, (spec, tf) in enumerate(specs[1:], start=1):
        mapping: Dict[str, str] = {}
        for name, func in tf.items():
            if name in transforms and transforms[name] is not func:
                new = f"{name}__overlay{idx}"
                mapping[name] = new
                transforms[new] = func
            else:
                transforms[name] = func
        for key, value in spec.items():
            if key == "__meta__":
                continue
            merged[key] = _rename_transforms(value, mapping) if mapping else value
    return merged, transforms


def load_selected_spec(
    base_use: Union[str, Path],
    overlays: List[Union[str, Path]],
) -> Tuple[Dict[str, Any], Dict[str, Any], Optional[Path], List[Path]]:
    """Load the base and overlay spec files and merge them.

    With no base the first overlay is the base. Returns (spec, transforms,
    base_path, overlay_paths).
    """
    paths = [Path(p) for p in ([base_use] if base_use is not None else []) + list(overlays)]
    if not paths:
        raise ValueError("No spec to load.")
    loaded = [load_spec(p, validate=False) for p in paths]
    spec, transforms = merge_specs(loaded)
    return spec, transforms, paths[0], paths[1:]


def load_rules(
    root: Optional[Union[str, Path]] = None,
    *,
    rules_dir: Optional[Path] = None,
    validate: bool = True,
) -> Dict[str, List[Dict[str, Any]]]:
    base = config_module.resolve_root(root)
    rules_path = rules_dir or (base / "rules")
    merged = {key: [] for key in RULE_CATEGORIES}
    transforms_cache: Dict[Path, Dict[str, Any]] = {}
    for path in _iter_rule_files(rules_path):
        data = _load_rule_file(path)
        if validate and data:
            validate_rules(data)
        for key in RULE_CATEGORIES:
            items = data.get(key, [])
            if items:
                if not isinstance(items, list):
                    raise ValueError(f"{path}: {key} must be a list.")
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    item["__category__"] = key
                    if key in SPEC_CATEGORIES:
                        use = item.get("use")
                        if not isinstance(use, str):
                            continue
                        spec_path = _resolve_rule_use(item, base=base)
                        if not isinstance(spec_path, Path) or not spec_path.exists():
                            if validate:
                                raise FileNotFoundError(spec_path)
                            continue
                        if spec_path not in transforms_cache:
                            _, transforms = load_spec(spec_path, validate=validate)
                            transforms_cache[spec_path] = transforms
                        item["__spec_path__"] = spec_path
                        item["__transforms__"] = transforms_cache[spec_path]
                merged[key].extend(items)
    return merged
