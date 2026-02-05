import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, List, Optional


class TestPlanError(ValueError):
    pass


@dataclass(frozen=True)
class TestOperation:
    index: int
    op_type: str
    phase: str
    source: Optional[str] = None
    dest: Optional[str] = None
    command: Optional[str] = None
    seconds: float = 0.0
    overwrite: bool = True


def load_test_plan(path: Path) -> List[TestOperation]:
    if not path.exists():
        raise TestPlanError(f"Test plan file not found: {path}")

    try:
        raw_data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise TestPlanError(f"Failed to parse test plan JSON: {exc}")

    if isinstance(raw_data, dict):
        raw_ops = raw_data.get("operations", [])
    elif isinstance(raw_data, list):
        raw_ops = raw_data
    else:
        raise TestPlanError("Test plan must be a JSON array or an object with an 'operations' array")

    if not isinstance(raw_ops, list):
        raise TestPlanError("Test plan operations must be a JSON array")

    operations: List[TestOperation] = []
    for idx, raw_op in enumerate(raw_ops, start=1):
        if not isinstance(raw_op, dict):
            raise TestPlanError(f"Operation #{idx} must be an object")

        op_type = _normalize_type(raw_op.get("type") or raw_op.get("op"))
        if not op_type:
            raise TestPlanError(f"Operation #{idx} is missing a valid 'type'")

        phase = _normalize_phase(raw_op.get("phase"), _default_phase_for(op_type), idx)

        if op_type == "copy":
            source = _require_text(raw_op.get("from") or raw_op.get("source"), "from/source", idx)
            dest = _require_text(raw_op.get("to") or raw_op.get("dest") or raw_op.get("target"), "to/dest", idx)
            overwrite = _coerce_bool(raw_op.get("overwrite"), True)
            operations.append(
                TestOperation(
                    index=idx,
                    op_type="copy",
                    phase=phase,
                    source=source,
                    dest=dest,
                    overwrite=overwrite,
                )
            )
            continue

        if op_type == "command":
            command = _require_text(raw_op.get("command") or raw_op.get("cmd"), "command", idx)
            operations.append(
                TestOperation(
                    index=idx,
                    op_type="command",
                    phase=phase,
                    command=command,
                )
            )
            continue

        if op_type == "wait":
            seconds = _coerce_float(raw_op.get("seconds") or raw_op.get("waitSeconds") or raw_op.get("delaySeconds"), idx)
            operations.append(
                TestOperation(
                    index=idx,
                    op_type="wait",
                    phase=phase,
                    seconds=seconds,
                )
            )
            continue

        raise TestPlanError(f"Operation #{idx} has unsupported type: {op_type}")

    return operations


def _normalize_type(value: Any) -> Optional[str]:
    if value is None:
        return None
    normalized = str(value).strip().lower().replace("-", "_").replace(" ", "_")
    if normalized in {"copy", "copy_file", "file_copy"}:
        return "copy"
    if normalized in {"command", "server_command", "server_cmd", "cmd"}:
        return "command"
    if normalized in {"wait", "sleep", "delay"}:
        return "wait"
    return None


def _default_phase_for(op_type: str) -> str:
    if op_type in {"command", "wait"}:
        return "after_start"
    return "before_start"


def _normalize_phase(value: Any, default: str, idx: int) -> str:
    if value is None or str(value).strip() == "":
        return default
    normalized = str(value).strip().lower().replace("-", "_").replace(" ", "_")
    if normalized in {"before_start", "pre_start", "pre", "before"}:
        return "before_start"
    if normalized in {"after_start", "post_start", "post", "after"}:
        return "after_start"
    raise TestPlanError(f"Operation #{idx} has invalid phase: {value}")


def _require_text(value: Any, label: str, idx: int) -> str:
    if value is None:
        raise TestPlanError(f"Operation #{idx} is missing required field: {label}")
    text = str(value).strip()
    if not text:
        raise TestPlanError(f"Operation #{idx} has empty field: {label}")
    return text


def _coerce_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "yes", "1", "on"}:
            return True
        if lowered in {"false", "no", "0", "off"}:
            return False
    if isinstance(value, (int, float)):
        return bool(value)
    return default


def _coerce_float(value: Any, idx: int) -> float:
    if value is None:
        raise TestPlanError(f"Operation #{idx} requires a wait duration")
    try:
        seconds = float(value)
    except Exception:
        raise TestPlanError(f"Operation #{idx} has invalid wait duration: {value}")
    if seconds <= 0:
        raise TestPlanError(f"Operation #{idx} wait duration must be > 0")
    return seconds
