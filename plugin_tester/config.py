import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List


CONFIG_VERSION = 1


@dataclass
class AppConfig:
    config_version: int = CONFIG_VERSION
    theme: str = "dark"
    servers_root: str = ""
    plugin_jar_path: str = ""
    test_plan_path: str = ""
    server_jar_name: str = "paper.jar"
    xms: str = "1G"
    xmx: str = "1G"
    boot_wait_seconds: int = 30
    shutdown_wait_seconds: int = 10
    max_parallel: str = "2"
    only_versions: List[str] = field(default_factory=list)
    auto_terminate_existing: bool = True
    accept_eula: bool = True
    clear_plugins: bool = False
    copy_plugin_jar: bool = True
    java_homes: Dict[str, str] = field(default_factory=dict)
    jdk_scan_paths: List[str] = field(default_factory=list)
    logs_root: str = "logs"


def _coerce_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    if isinstance(value, str):
        return [piece.strip() for piece in value.split(",") if piece.strip()]
    return []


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


def _coerce_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except Exception:
        return default


def _coerce_max_parallel(value: Any) -> str:
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized == "all":
            return "all"
        if normalized.isdigit():
            return str(max(1, int(normalized)))
    if isinstance(value, (int, float)):
        return str(max(1, int(value)))
    return "2"


def _serialize_max_parallel(value: str) -> Any:
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized == "all":
            return "all"
        if normalized.isdigit():
            return int(normalized)
    try:
        return int(value)
    except Exception:
        return 2


def load_config(path: Path) -> AppConfig:
    if not path.exists():
        return AppConfig()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return AppConfig()

    theme = str(data.get("theme") or "dark").strip().lower()
    if theme not in {"dark", "light"}:
        theme = "dark"

    return AppConfig(
        config_version=_coerce_int(data.get("configVersion"), CONFIG_VERSION),
        theme=theme,
        servers_root=str(data.get("serversRoot") or ""),
        plugin_jar_path=str(data.get("pluginJarPath") or ""),
        test_plan_path=str(data.get("testPlanPath") or ""),
        server_jar_name=str(data.get("serverJarName") or "paper.jar"),
        xms=str(data.get("xms") or "1G"),
        xmx=str(data.get("xmx") or "1G"),
        boot_wait_seconds=_coerce_int(data.get("bootWaitSeconds"), 30),
        shutdown_wait_seconds=_coerce_int(data.get("shutdownWaitSeconds"), 10),
        max_parallel=_coerce_max_parallel(data.get("maxParallel")),
        only_versions=_coerce_list(data.get("onlyVersions")),
        auto_terminate_existing=_coerce_bool(data.get("autoTerminateExisting"), True),
        accept_eula=_coerce_bool(data.get("acceptEula"), True),
        clear_plugins=_coerce_bool(data.get("clearPlugins"), False),
        copy_plugin_jar=_coerce_bool(data.get("copyPluginJar"), True),
        java_homes={
            str(key): str(value)
            for key, value in (data.get("javaHomes") or {}).items()
            if str(key).strip() and str(value).strip()
        },
        jdk_scan_paths=_coerce_list(data.get("jdkScanPaths")),
        logs_root=str(data.get("logsRoot") or "logs"),
    )


def save_config(path: Path, config: AppConfig) -> None:
    payload = {
        "configVersion": config.config_version,
        "theme": config.theme,
        "serversRoot": config.servers_root,
        "pluginJarPath": config.plugin_jar_path,
        "testPlanPath": config.test_plan_path,
        "serverJarName": config.server_jar_name,
        "xms": config.xms,
        "xmx": config.xmx,
        "bootWaitSeconds": config.boot_wait_seconds,
        "shutdownWaitSeconds": config.shutdown_wait_seconds,
        "maxParallel": _serialize_max_parallel(config.max_parallel),
        "onlyVersions": config.only_versions,
        "autoTerminateExisting": config.auto_terminate_existing,
        "acceptEula": config.accept_eula,
        "clearPlugins": config.clear_plugins,
        "copyPluginJar": config.copy_plugin_jar,
        "javaHomes": config.java_homes,
        "jdkScanPaths": config.jdk_scan_paths,
        "logsRoot": config.logs_root,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
