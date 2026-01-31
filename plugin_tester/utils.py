import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

DEFAULT_SERVER_PORT = 25565
DEFAULT_RCON_PORT = 25575


def resolve_path(path_text: str, base_path: Path) -> Path:
    candidate = Path(path_text)
    if not candidate.is_absolute():
        candidate = base_path / candidate
    return candidate.expanduser().resolve()


def get_base_version(version_name: str) -> str:
    if not version_name:
        return version_name
    return version_name.split("-")[0]


def parse_version_key(version_name: str) -> Tuple[int, ...]:
    base = get_base_version(version_name)
    if not base:
        return (0,)
    parts: List[int] = []
    for piece in base.split("."):
        match = re.match(r"(\d+)", piece)
        if match:
            parts.append(int(match.group(1)))
        else:
            parts.append(0)
    return tuple(parts) if parts else (0,)


def get_jdk_major_for_version(version: str) -> int:
    base = get_base_version(version)
    if not base:
        return 21
    pieces = base.split(".")
    if len(pieces) < 2:
        return 21
    try:
        minor = int(pieces[1])
    except Exception:
        return 21
    patch = 0
    if len(pieces) >= 3:
        try:
            patch = int(re.match(r"(\d+)", pieces[2]).group(1))
        except Exception:
            patch = 0

    if minor <= 16:
        return 8
    if minor == 17:
        return 16
    if minor in (18, 19):
        return 17
    if minor == 20:
        return 21 if patch >= 5 else 17
    return 21


def resolve_java_home(jdk_major: int, project_root: Path, java_homes: Dict[str, str]) -> Optional[Path]:
    direct = java_homes.get(str(jdk_major))
    if direct:
        candidate = Path(direct)
        if (candidate / "bin" / "java.exe").exists() or (candidate / "bin" / "java").exists():
            return candidate.resolve()

    env_var = f"JAVA{jdk_major}_HOME"
    java_home = os.environ.get(env_var)
    if java_home:
        candidate = Path(java_home)
        if (candidate / "bin" / "java.exe").exists() or (candidate / "bin" / "java").exists():
            return candidate.resolve()

    default_root = project_root / "jdks" / f"jdk{jdk_major}"
    if default_root.exists():
        return default_root.resolve()

    fallback = project_root / f"jdk{jdk_major}"
    if fallback.exists():
        return fallback.resolve()

    detected = detect_java_homes()
    if jdk_major in detected:
        return detected[jdk_major]

    return None


def get_server_port(server_dir: Path) -> int:
    props = _read_server_properties(server_dir)
    return _parse_port(props.get("server-port"), DEFAULT_SERVER_PORT)


def get_server_ports(server_dir: Path) -> Set[int]:
    props = _read_server_properties(server_dir)
    server_port = _parse_port(props.get("server-port"), DEFAULT_SERVER_PORT)
    ports: Set[int] = {server_port}

    if _parse_bool(props.get("enable-query")):
        query_port = _parse_port(props.get("query.port"), server_port)
        ports.add(query_port)

    if _parse_bool(props.get("enable-rcon")):
        rcon_port = _parse_port(props.get("rcon.port"), DEFAULT_RCON_PORT)
        ports.add(rcon_port)

    return ports


def set_server_port(server_dir: Path, port: int) -> None:
    props_path = server_dir / "server.properties"
    lines: List[str] = []
    if props_path.exists():
        lines = props_path.read_text(encoding="utf-8", errors="ignore").splitlines()

    updated = False
    new_lines: List[str] = []
    for line in lines:
        if re.match(r"\s*server-port\s*[:=]\s*\d+\s*$", line):
            new_lines.append(f"server-port={port}")
            updated = True
        else:
            new_lines.append(line)

    if not updated:
        if new_lines and new_lines[-1].strip():
            new_lines.append("")
        new_lines.append(f"server-port={port}")

    props_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


def _read_server_properties(server_dir: Path) -> Dict[str, str]:
    props_path = server_dir / "server.properties"
    props: Dict[str, str] = {}
    if not props_path.exists():
        return props
    try:
        for line in props_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            raw = line.strip()
            if not raw or raw.startswith("#"):
                continue
            if "=" in raw:
                key, value = raw.split("=", 1)
            elif ":" in raw:
                key, value = raw.split(":", 1)
            else:
                continue
            props[key.strip()] = value.strip()
    except Exception:
        return props
    return props


def _parse_bool(value: Optional[str]) -> bool:
    if not value:
        return False
    return value.strip().lower() in {"true", "yes", "1", "on"}


def _parse_port(value: Optional[str], default: int) -> int:
    if not value:
        return default
    try:
        return int(value.strip())
    except Exception:
        match = re.search(r"(\d+)", value)
        if match:
            try:
                return int(match.group(1))
            except Exception:
                return default
    return default


def find_listening_pids_for_ports(ports: Set[int]) -> Dict[int, Set[int]]:
    port_map: Dict[int, Set[int]] = {}
    if not ports:
        return port_map
    try:
        result = subprocess.run(
            ["netstat", "-ano", "-p", "tcp"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode != 0:
            return port_map
        for line in result.stdout.splitlines():
            raw = line.strip()
            if not raw or not raw.upper().startswith("TCP"):
                continue
            parts = raw.split()
            if len(parts) < 5:
                continue
            local = parts[1]
            state = parts[3].upper()
            pid_text = parts[4]
            if state != "LISTENING":
                continue
            if ":" not in local:
                continue
            port_text = local.rsplit(":", 1)[-1]
            if not port_text.isdigit():
                continue
            port = int(port_text)
            if port not in ports:
                continue
            try:
                pid = int(pid_text)
            except ValueError:
                continue
            port_map.setdefault(port, set()).add(pid)
    except Exception:
        return port_map
    return port_map


def get_process_info(pid: int) -> Tuple[Optional[str], Optional[str]]:
    try:
        command = (
            f"Get-CimInstance Win32_Process -Filter \"ProcessId={pid}\" "
            "| Select-Object Name,CommandLine | ConvertTo-Json -Compress"
        )
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode != 0 or not result.stdout.strip():
            return None, None
        data = json.loads(result.stdout)
        if isinstance(data, list):
            data = data[0] if data else {}
        name = data.get("Name")
        cmd = data.get("CommandLine")
        return name, cmd
    except Exception:
        return None, None


def terminate_existing_servers(ports: Set[int]) -> List[str]:
    messages: List[str] = []
    if os.name != "nt":
        messages.append("Port cleanup is only supported on Windows")
        return messages
    if not ports:
        messages.append("No server ports detected for cleanup")
        return messages

    ports_list = ", ".join(str(p) for p in sorted(ports))
    messages.append(f"Checking for existing servers on ports: {ports_list}")

    port_map = find_listening_pids_for_ports(ports)
    if not port_map:
        messages.append("No existing server processes detected")
        return messages

    pid_to_ports: Dict[int, Set[int]] = {}
    for port, pids in port_map.items():
        for pid in pids:
            pid_to_ports.setdefault(pid, set()).add(port)

    for pid, pid_ports in sorted(pid_to_ports.items()):
        if pid == os.getpid() or pid <= 4:
            continue
        name, cmd = get_process_info(pid)
        desc = name or "unknown process"
        if cmd:
            desc = f"{desc} | {cmd}"
        port_list = ", ".join(str(p) for p in sorted(pid_ports))
        messages.append(f"Terminating PID {pid} on ports {port_list} ({desc})")
        result = subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode != 0:
            msg = result.stdout.strip() or result.stderr.strip()
            messages.append(f"Failed to terminate PID {pid}: {msg}")

    time.sleep(1)
    remaining = find_listening_pids_for_ports(ports)
    if remaining:
        messages.append("Some ports are still in use after cleanup")
    return messages


def timestamp_slug() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def resolve_max_parallel(value: object, total: int) -> int:
    if total <= 1:
        return max(1, total)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized == "all":
            return total
        if normalized.isdigit():
            return max(1, min(total, int(normalized)))
    if isinstance(value, (int, float)):
        return max(1, min(total, int(value)))
    return min(total, 1)


_DETECTED_JAVA_HOMES: Optional[Dict[int, Path]] = None


def detect_java_homes_from_folder(folder_path: Path) -> Dict[int, Path]:
    """Scan a folder and its subdirectories for JDK installations.
    
    Returns a dict mapping major version numbers to JDK home paths.
    """
    homes: Dict[int, Path] = {}
    
    if not folder_path.exists() or not folder_path.is_dir():
        return homes
    
    try:
        # Check if the folder itself is a JDK home
        home = _normalize_java_home(folder_path)
        if home:
            major = _read_java_major_from_home(home)
            if major is not None:
                homes[major] = home
                return homes
        
        # Scan subdirectories
        for child in folder_path.iterdir():
            if not child.is_dir():
                continue
            home = _normalize_java_home(child)
            if home:
                major = _read_java_major_from_home(home)
                if major is not None and major not in homes:
                    homes[major] = home
    except Exception:
        pass
    
    return homes


def detect_java_homes(refresh: bool = False, custom_scan_paths: Optional[List[Path]] = None) -> Dict[int, Path]:
    global _DETECTED_JAVA_HOMES
    if not refresh and _DETECTED_JAVA_HOMES is not None and not custom_scan_paths:
        return _DETECTED_JAVA_HOMES

    homes: Dict[int, Path] = {}
    candidates: List[Path] = []

    candidates.extend(_collect_env_java_candidates())
    candidates.extend(_find_java_homes_from_system())
    
    # Add candidates from custom scan paths
    if custom_scan_paths:
        for scan_path in custom_scan_paths:
            if scan_path.exists() and scan_path.is_dir():
                try:
                    for child in scan_path.iterdir():
                        if child.is_dir():
                            candidates.append(child)
                except Exception:
                    continue

    for candidate in candidates:
        home = _normalize_java_home(candidate)
        if not home:
            continue
        major = _read_java_major_from_home(home)
        if major is None:
            continue
        if major not in homes:
            homes[major] = home

    if not custom_scan_paths:
        _DETECTED_JAVA_HOMES = homes
    return homes


def _normalize_java_home(candidate: Path) -> Optional[Path]:
    if not candidate.exists():
        return None
    if candidate.is_file():
        if candidate.name.lower() in {"java", "java.exe"}:
            return _normalize_java_home(candidate.parent)
        return None
    if (candidate / "bin" / "java.exe").exists() or (candidate / "bin" / "java").exists():
        return candidate.resolve()
    mac_home = candidate / "Contents" / "Home"
    if (mac_home / "bin" / "java").exists():
        return mac_home.resolve()
    if candidate.name.lower() in {"bin", "jre"} and candidate.parent.exists():
        parent = candidate.parent
        if (parent / "bin" / "java.exe").exists() or (parent / "bin" / "java").exists():
            return parent.resolve()
    return None


def _read_java_major_from_home(home: Path) -> Optional[int]:
    release_path = home / "release"
    if release_path.exists():
        try:
            content = release_path.read_text(encoding="utf-8", errors="ignore")
            match = re.search(r'JAVA_VERSION="([^"]+)"', content)
            if match:
                version_text = match.group(1)
                return _parse_java_major(version_text)
        except Exception:
            pass
    return _parse_java_major(home.name)


def _parse_java_major(text: str) -> Optional[int]:
    if not text:
        return None
    cleaned = text.strip().lower()
    # Handle legacy "1.x" versions without matching inside 11/21/etc.
    match = re.search(r"(?<!\d)1\.(\d+)", cleaned)
    if match:
        return int(match.group(1))
    match = re.search(r"(\d+)", cleaned)
    if match:
        return int(match.group(1))
    return None


def _find_java_homes_from_system() -> List[Path]:
    if os.name == "nt":
        candidates = _find_java_homes_from_windows()
    elif sys.platform == "darwin":
        candidates = _find_java_homes_from_macos()
    else:
        candidates = _find_java_homes_from_linux()

    java_from_path = _find_java_from_path()
    if java_from_path:
        candidates.append(java_from_path)

    return candidates


def _collect_env_java_candidates() -> List[Path]:
    candidates: List[Path] = []
    for key, value in os.environ.items():
        if not value:
            continue
        normalized_key = key.upper()
        if (
            normalized_key in {"JAVA_HOME", "JDK_HOME", "JRE_HOME"}
            or re.match(r"^JAVA\d+_HOME$", normalized_key)
        ):
            cleaned = value.strip().strip('"').strip("'")
            if cleaned:
                candidates.append(Path(cleaned))
    return candidates


def _find_java_homes_from_windows() -> List[Path]:
    roots: List[Path] = []
    program_files = os.environ.get("ProgramFiles", "")
    program_files_x86 = os.environ.get("ProgramFiles(x86)", "")
    if program_files:
        roots.extend(
            [
                Path(program_files) / "Java",
                Path(program_files) / "Eclipse Adoptium",
                Path(program_files) / "AdoptOpenJDK",
                Path(program_files) / "OpenJDK",
                Path(program_files) / "Oracle",
                Path(program_files) / "Amazon Corretto",
                Path(program_files) / "Microsoft",
                Path(program_files) / "Zulu",
                Path(program_files) / "BellSoft",
            ]
        )
    if program_files_x86:
        roots.append(Path(program_files_x86) / "Java")

    roots.append(Path("C:\\Java"))
    roots.append(Path.home() / ".jdks")

    candidates: List[Path] = []
    for root in roots:
        if not root.exists():
            continue
        try:
            for child in root.iterdir():
                if child.is_dir():
                    candidates.append(child)
        except Exception:
            continue

    candidates.extend(_find_java_homes_from_registry())
    return candidates


def _find_java_homes_from_macos() -> List[Path]:
    candidates: List[Path] = []
    roots = [
        Path("/Library/Java/JavaVirtualMachines"),
        Path.home() / ".jdks",
    ]
    for root in roots:
        if not root.exists():
            continue
        try:
            for child in root.iterdir():
                if child.is_dir():
                    candidates.append(child)
        except Exception:
            continue

    try:
        result = subprocess.run(
            ["/usr/libexec/java_home", "-V"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        for line in output.splitlines():
            match = re.search(r"(/.+/Contents/Home)", line.strip())
            if match:
                candidates.append(Path(match.group(1)))
    except Exception:
        pass
    return candidates


def _find_java_homes_from_linux() -> List[Path]:
    candidates: List[Path] = []
    roots = [
        Path("/usr/lib/jvm"),
        Path("/usr/java"),
        Path("/opt/java"),
        Path.home() / ".jdks",
        Path.home() / ".sdkman" / "candidates" / "java",
    ]
    for root in roots:
        if not root.exists():
            continue
        try:
            for child in root.iterdir():
                if child.is_dir():
                    candidates.append(child)
        except Exception:
            continue

    try:
        result = subprocess.run(
            ["update-alternatives", "--list", "java"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode == 0:
            for line in result.stdout.splitlines():
                path = line.strip()
                if path:
                    candidates.append(Path(path))
    except Exception:
        pass
    return candidates


def _find_java_homes_from_registry() -> List[Path]:
    if os.name != "nt":
        return []
    keys = [
        r"HKLM\SOFTWARE\JavaSoft\Java Development Kit",
        r"HKLM\SOFTWARE\JavaSoft\JDK",
        r"HKLM\SOFTWARE\JavaSoft\Java Runtime Environment",
        r"HKLM\SOFTWARE\JavaSoft\JRE",
        r"HKLM\SOFTWARE\WOW6432Node\JavaSoft\Java Development Kit",
        r"HKLM\SOFTWARE\WOW6432Node\JavaSoft\JDK",
        r"HKLM\SOFTWARE\WOW6432Node\JavaSoft\Java Runtime Environment",
        r"HKLM\SOFTWARE\WOW6432Node\JavaSoft\JRE",
    ]
    candidates: List[Path] = []
    for key in keys:
        try:
            result = subprocess.run(
                ["reg", "query", key, "/s", "/v", "JavaHome"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if result.returncode != 0:
                continue
            for line in result.stdout.splitlines():
                match = re.search(r"JavaHome\\s+REG_\\w+\\s+(.+)", line.strip(), re.IGNORECASE)
                if match:
                    value = match.group(1).strip().strip('"')
                    if value:
                        candidates.append(Path(value))
        except Exception:
            continue
    return candidates


def _find_java_from_path() -> Optional[Path]:
    try:
        if os.name == "nt":
            result = subprocess.run(
                ["where", "java"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if result.returncode != 0:
                return None
            for line in result.stdout.splitlines():
                path = Path(line.strip())
                if path.exists():
                    return path.parent.parent
        else:
            result = subprocess.run(
                ["which", "java"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if result.returncode == 0:
                path = Path(result.stdout.strip())
                if path.exists():
                    return path.parent.parent
    except Exception:
        return None
    return None
