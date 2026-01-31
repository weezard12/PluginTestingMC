import os
import queue
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from .config import AppConfig
from .utils import (
    DEFAULT_SERVER_PORT,
    get_server_ports,
    get_jdk_major_for_version,
    get_server_port,
    parse_version_key,
    resolve_java_home,
    resolve_path,
    resolve_max_parallel,
    set_server_port,
    terminate_existing_servers,
    timestamp_slug,
)


@dataclass
class ServerEntry:
    version: str
    path: Path
    port: int
    jdk_major: int


@dataclass
class ServerTestResult:
    version: str
    status: str
    details: List[str] = field(default_factory=list)
    exit_code: int = 0
    plugin_loaded: bool = False
    plugin_enabled: bool = False
    warnings: int = 0
    errors: int = 0
    console_errors: int = 0
    start_time: float = 0.0
    end_time: float = 0.0
    log_file: Optional[Path] = None

    @property
    def duration_seconds(self) -> float:
        if self.end_time <= self.start_time:
            return 0.0
        return self.end_time - self.start_time


class TestEngine:
    def __init__(self, config: AppConfig, project_root: Path, event_queue: "queue.Queue[dict]") -> None:
        self.config = config
        self.project_root = project_root
        self.event_queue = event_queue
        self._stop_event = threading.Event()
        self._process_lock = threading.Lock()
        self._processes: Dict[str, subprocess.Popen] = {}
        self.session_dir: Optional[Path] = None

    def stop(self) -> None:
        self._stop_event.set()
        with self._process_lock:
            for version, process in list(self._processes.items()):
                try:
                    self._send_stop(process)
                except Exception:
                    pass
                try:
                    process.terminate()
                except Exception:
                    pass
                self._log_system(f"Stop requested for {version}")

    def discover_servers(self, only_versions: Optional[List[str]] = None) -> List[ServerEntry]:
        if not self.config.servers_root:
            raise RuntimeError("Servers root path is not configured")
        servers_root = resolve_path(self.config.servers_root, self.project_root)
        if not servers_root.exists():
            raise RuntimeError(f"Servers root directory not found: {servers_root}")

        server_dirs = [entry for entry in servers_root.iterdir() if entry.is_dir()]
        server_dirs.sort(key=lambda entry: (parse_version_key(entry.name), entry.name), reverse=True)

        selected = only_versions if only_versions is not None else self.config.only_versions
        if selected:
            selected_set = {item.strip() for item in selected if item.strip()}
            server_dirs = [entry for entry in server_dirs if entry.name in selected_set]

        if not server_dirs:
            raise RuntimeError(f"No server directories found in: {servers_root}")

        entries: List[ServerEntry] = []
        for server_dir in server_dirs:
            version = server_dir.name
            port = get_server_port(server_dir)
            jdk_major = get_jdk_major_for_version(version)
            entries.append(ServerEntry(version=version, path=server_dir, port=port, jdk_major=jdk_major))
        return entries

    def run_tests(self, entries: List[ServerEntry]) -> None:
        self._stop_event.clear()
        if not entries:
            self._log_system("No servers selected")
            return

        logs_root = resolve_path(self.config.logs_root or "logs", self.project_root)
        self.session_dir = logs_root / timestamp_slug()
        self.session_dir.mkdir(parents=True, exist_ok=True)

        self.event_queue.put({"type": "session_start", "session_dir": str(self.session_dir)})

        for entry in entries:
            self.event_queue.put({"type": "status", "version": entry.version, "status": "QUEUED"})

        worker_count = resolve_max_parallel(self.config.max_parallel, len(entries))
        if worker_count > 1 and len(entries) > 1:
            self._ensure_unique_ports(entries)

        if self.config.auto_terminate_existing:
            ports: set[int] = set()
            for entry in entries:
                ports.update(get_server_ports(entry.path))
            for message in terminate_existing_servers(ports):
                self._log_system(message)

        task_queue: "queue.Queue[ServerEntry]" = queue.Queue()
        for entry in entries:
            task_queue.put(entry)

        threads = [threading.Thread(target=self._worker, args=(task_queue,), daemon=True) for _ in range(worker_count)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.event_queue.put({"type": "session_end", "session_dir": str(self.session_dir)})

    def _worker(self, task_queue: "queue.Queue[ServerEntry]") -> None:
        while True:
            try:
                entry = task_queue.get_nowait()
            except queue.Empty:
                return
            try:
                if self._stop_event.is_set():
                    result = ServerTestResult(version=entry.version, status="CANCELLED", details=["Cancelled"])
                    self._emit_result(result)
                else:
                    result = self._run_single(entry)
                    self._emit_result(result)
            finally:
                task_queue.task_done()

    def _run_single(self, entry: ServerEntry) -> ServerTestResult:
        start_time = time.time()
        self.event_queue.put({"type": "status", "version": entry.version, "status": "RUNNING"})
        details: List[str] = []

        try:
            if not self.config.plugin_jar_path:
                raise RuntimeError("Plugin jar path is not configured")
            plugin_path = resolve_path(self.config.plugin_jar_path, self.project_root)
            if not plugin_path.exists():
                raise RuntimeError(f"Plugin jar not found: {plugin_path}")

            server_jar = entry.path / self.config.server_jar_name
            if not server_jar.exists():
                raise RuntimeError(f"Server jar not found: {server_jar}")

            self._prepare_plugins(entry.path, plugin_path)
            if self.config.accept_eula:
                self._ensure_eula(entry.path)

            java_home = resolve_java_home(entry.jdk_major, self.project_root, self.config.java_homes)
            if not java_home:
                raise RuntimeError(
                    f"Missing JDK {entry.jdk_major} (set JAVA{entry.jdk_major}_HOME or configure javaHomes)"
                )
            java_exe = java_home / "bin" / ("java.exe" if os.name == "nt" else "java")
            if not java_exe.exists():
                raise RuntimeError(f"java executable not found: {java_exe}")

            log_dir = self.session_dir / entry.version
            log_dir.mkdir(parents=True, exist_ok=True)
            log_file = log_dir / "server.log"

            run_result = self._run_process(
                version=entry.version,
                java_exe=java_exe,
                jar_path=server_jar,
                work_dir=entry.path,
                log_file=log_file,
                xms=self.config.xms,
                xmx=self.config.xmx,
            )

            analysis = analyze_output(run_result["stdout"], run_result["stderr"])
            result = self._build_result(entry.version, analysis, run_result["exit_code"], start_time, log_file)
            return result
        except Exception as exc:
            details.append(f"Error: {exc}")
            end_time = time.time()
            return ServerTestResult(
                version=entry.version,
                status="ERROR",
                details=details,
                exit_code=-1,
                start_time=start_time,
                end_time=end_time,
            )
        finally:
            self.event_queue.put({"type": "status", "version": entry.version, "status": "DONE"})

    def _prepare_plugins(self, server_dir: Path, plugin_path: Path) -> None:
        plugins_dir = server_dir / "plugins"
        plugins_dir.mkdir(parents=True, exist_ok=True)
        if self.config.clear_plugins:
            for item in plugins_dir.iterdir():
                try:
                    if item.is_dir():
                        shutil.rmtree(item)
                    else:
                        item.unlink()
                except Exception:
                    pass
        dest = plugins_dir / plugin_path.name
        if self.config.copy_plugin_jar:
            try:
                if dest.exists():
                    dest.unlink()
            except Exception:
                pass
            try:
                if plugin_path.resolve() != dest.resolve():
                    shutil.copy2(plugin_path, dest)
            except Exception:
                shutil.copy2(plugin_path, dest)
        else:
            if not dest.exists():
                raise RuntimeError(
                    "Plugin jar not found in server plugins folder. Enable copy or place the jar manually."
                )

    def _ensure_eula(self, server_dir: Path) -> None:
        eula_path = server_dir / "eula.txt"
        content = "# Auto-accepted by Plugin Tester\n" "eula=true\n"
        try:
            eula_path.write_text(content, encoding="utf-8")
        except Exception:
            pass

    def _run_process(
        self,
        version: str,
        java_exe: Path,
        jar_path: Path,
        work_dir: Path,
        log_file: Path,
        xms: str,
        xmx: str,
    ) -> Dict[str, List[str]]:
        stdout_lines: List[str] = []
        stderr_lines: List[str] = []

        args = [
            str(java_exe),
            f"-Xms{xms}",
            f"-Xmx{xmx}",
            "-jar",
            str(jar_path),
            "--nogui",
        ]

        process = subprocess.Popen(
            args,
            cwd=str(work_dir),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )

        with self._process_lock:
            self._processes[version] = process

        def handle_line(line: str, stream: str) -> None:
            if stream == "stderr":
                output_line = f"[STDERR] {line}"
            else:
                output_line = line
            target = stderr_lines if stream == "stderr" else stdout_lines
            target.append(line)
            try:
                with log_file.open("a", encoding="utf-8") as handle:
                    handle.write(output_line + "\n")
            except Exception:
                pass
            self.event_queue.put(
                {
                    "type": "log",
                    "version": version,
                    "stream": stream,
                    "line": output_line,
                }
            )

        stdout_thread = threading.Thread(
            target=_read_stream, args=(process.stdout, lambda line: handle_line(line, "stdout")), daemon=True
        )
        stderr_thread = threading.Thread(
            target=_read_stream, args=(process.stderr, lambda line: handle_line(line, "stderr")), daemon=True
        )
        stdout_thread.start()
        stderr_thread.start()

        deadline = time.time() + self.config.boot_wait_seconds
        while time.time() < deadline:
            if self._stop_event.is_set() or process.poll() is not None:
                break
            time.sleep(0.2)

        if process.poll() is None:
            self._send_stop(process)

            shutdown_deadline = time.time() + self.config.shutdown_wait_seconds
            while time.time() < shutdown_deadline:
                if process.poll() is not None:
                    break
                time.sleep(0.2)

        if process.poll() is None:
            try:
                process.terminate()
            except Exception:
                pass

        if process.poll() is None:
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                try:
                    process.kill()
                except Exception:
                    pass

        exit_code = process.wait(timeout=5)

        if process.stdout:
            process.stdout.close()
        if process.stderr:
            process.stderr.close()
        if process.stdin:
            process.stdin.close()

        stdout_thread.join(timeout=2)
        stderr_thread.join(timeout=2)

        with self._process_lock:
            self._processes.pop(version, None)

        return {"exit_code": exit_code, "stdout": stdout_lines, "stderr": stderr_lines}

    def _send_stop(self, process: subprocess.Popen) -> None:
        try:
            if process.stdin:
                process.stdin.write("stop\n")
                process.stdin.flush()
        except Exception:
            pass

    def _build_result(
        self,
        version: str,
        analysis: Dict[str, object],
        exit_code: int,
        start_time: float,
        log_file: Path,
    ) -> ServerTestResult:
        details: List[str] = []
        status = "UNKNOWN"

        errors = analysis.get("errors", [])
        console_errors = analysis.get("console_errors", [])
        warnings = analysis.get("warnings", [])
        plugin_loaded = bool(analysis.get("plugin_loaded"))
        plugin_enabled = bool(analysis.get("plugin_enabled"))

        if errors or console_errors:
            status = "FAIL"
            details.append(f"Errors: {len(errors) + len(console_errors)}")
        elif not plugin_loaded:
            status = "FAIL"
            details.append("Plugin not loaded")
        elif not plugin_enabled:
            status = "WARN"
            details.append("Plugin loaded but not enabled")
        else:
            status = "SUCCESS"
            details.append("Plugin loaded and enabled")

        if warnings:
            details.append(f"Warnings: {len(warnings)}")

        end_time = time.time()
        return ServerTestResult(
            version=version,
            status=status,
            details=details,
            exit_code=exit_code,
            plugin_loaded=plugin_loaded,
            plugin_enabled=plugin_enabled,
            warnings=len(warnings),
            errors=len(errors),
            console_errors=len(console_errors),
            start_time=start_time,
            end_time=end_time,
            log_file=log_file,
        )

    def _emit_result(self, result: ServerTestResult) -> None:
        payload = {
            "version": result.version,
            "status": result.status,
            "details": result.details,
            "exit_code": result.exit_code,
            "plugin_loaded": result.plugin_loaded,
            "plugin_enabled": result.plugin_enabled,
            "warnings": result.warnings,
            "errors": result.errors,
            "console_errors": result.console_errors,
            "start_time": result.start_time,
            "end_time": result.end_time,
            "duration": result.duration_seconds,
            "log_file": str(result.log_file) if result.log_file else "",
        }
        self.event_queue.put({"type": "result", "result": payload})

    def _log_system(self, message: str) -> None:
        self.event_queue.put({"type": "system", "message": message})

    def _ensure_unique_ports(self, entries: List[ServerEntry]) -> None:
        used_ports: set[int] = set()
        to_assign: List[ServerEntry] = []

        for entry in entries:
            if entry.port != DEFAULT_SERVER_PORT and entry.port not in used_ports:
                used_ports.add(entry.port)
            else:
                to_assign.append(entry)

        if not to_assign:
            return

        next_port = DEFAULT_SERVER_PORT + 1
        for entry in to_assign:
            while next_port in used_ports or next_port == DEFAULT_SERVER_PORT:
                next_port += 1
            old_port = entry.port
            try:
                set_server_port(entry.path, next_port)
            except Exception as exc:
                self._log_system(f"Failed to update port for {entry.version}: {exc}")
                continue
            entry.port = next_port
            used_ports.add(next_port)
            if old_port == DEFAULT_SERVER_PORT:
                self._log_system(f"Assigned port {next_port} to {entry.version} (was default {DEFAULT_SERVER_PORT})")
            else:
                self._log_system(f"Assigned port {next_port} to {entry.version} (was {old_port})")


def _read_stream(stream, on_line) -> None:
    try:
        for line in iter(stream.readline, ""):
            if line == "":
                break
            on_line(line.rstrip("\r\n"))
    except Exception:
        return


def analyze_output(stdout_lines: List[str], stderr_lines: List[str]) -> Dict[str, object]:
    error_patterns = [
        r"Error loading plugin",
        r"Error enabling plugin",
        r"Could not load plugin",
        r"Plugin .* does not have a main class",
        r"Exception.*loading plugin",
        r"Caused by:.*Exception",
        r"at org\.bukkit",
        r"at net\.minecraft",
        r"NoClassDefFoundError",
        r"ClassNotFoundException",
        r"NoSuchMethodError",
        r"UnsupportedClassVersionError",
        r"IncompatibleClassChangeError",
        r"LinkageError",
        r"\[SEVERE\]",
        r"\[ERROR\]",
    ]

    console_error_patterns = [
        r"\[[^\]]+/(ERROR|SEVERE)\]",
        r"\[(ERROR|SEVERE)\]",
    ]

    loaded_patterns = [
        r"Loading .* v\d",
        r"Loaded plugin",
        r"Loading plugin",
    ]

    enabled_patterns = [
        r"Enabling .* v\d",
        r"Enabled plugin",
        r"Enabling plugin",
    ]

    errors: List[str] = []
    warnings: List[str] = []
    console_errors: List[str] = []
    plugin_loaded = False
    plugin_enabled = False

    combined = list(stdout_lines) + list(stderr_lines)

    for line in combined:
        if not line or not line.strip():
            continue
        trimmed = line.strip()

        if not plugin_loaded:
            for pattern in loaded_patterns:
                if re.search(pattern, trimmed):
                    plugin_loaded = True
                    break

        if not plugin_enabled:
            for pattern in enabled_patterns:
                if re.search(pattern, trimmed):
                    plugin_enabled = True
                    break

        for pattern in console_error_patterns:
            if re.search(pattern, trimmed):
                console_errors.append(trimmed)
                break

        for pattern in error_patterns:
            if re.search(pattern, trimmed):
                errors.append(trimmed)
                break

        if "[WARN]" in trimmed or "[WARNING]" in trimmed:
            warnings.append(trimmed)

    return {
        "plugin_loaded": plugin_loaded,
        "plugin_enabled": plugin_enabled,
        "errors": errors,
        "warnings": warnings,
        "console_errors": console_errors,
        "total_lines": len(combined),
    }
