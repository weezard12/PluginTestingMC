import os
import queue
import threading
from pathlib import Path
from typing import Dict, List, Optional
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .config import AppConfig, load_config, save_config
from .engine import TestEngine
from .utils import detect_java_homes, parse_version_key


class PluginTesterApp(tk.Tk):
    def __init__(self, project_root: Path, config_path: Path) -> None:
        super().__init__()
        self.project_root = project_root
        self.config_path = config_path
        self.title("Minecraft Plugin Tester")
        self.geometry("1200x800")

        self.event_queue: "queue.Queue[dict]" = queue.Queue()
        self._running = False
        self._session_dir: Optional[Path] = None
        self._logs: Dict[str, List[str]] = {}
        self._log_files: Dict[str, Path] = {}
        self._server_entries: List[dict] = []

        self.config_data = load_config(self.config_path)
        self.engine = TestEngine(self.config_data, self.project_root, self.event_queue)

        self._build_ui()
        self._load_config_into_ui(self.config_data)
        self._schedule_event_processing()
        self._apply_theme(self.config_data.theme)

    def _build_ui(self) -> None:
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)

        self.tab_config = ttk.Frame(self.notebook)
        self.tab_servers = ttk.Frame(self.notebook)
        self.tab_run = ttk.Frame(self.notebook)
        self.tab_logs = ttk.Frame(self.notebook)

        self.notebook.add(self.tab_config, text="Configuration")
        self.notebook.add(self.tab_servers, text="Servers")
        self.notebook.add(self.tab_run, text="Run")
        self.notebook.add(self.tab_logs, text="Logs")

        self._build_config_tab()
        self._build_servers_tab()
        self._build_run_tab()
        self._build_logs_tab()

    def _build_config_tab(self) -> None:
        frame = self.tab_config
        frame.columnconfigure(1, weight=1)

        self.plugin_jar_var = tk.StringVar()
        self.servers_root_var = tk.StringVar()
        self.server_jar_name_var = tk.StringVar()
        self.xms_var = tk.StringVar()
        self.xmx_var = tk.StringVar()
        self.boot_wait_var = tk.StringVar()
        self.shutdown_wait_var = tk.StringVar()
        self.max_parallel_var = tk.StringVar()
        self.logs_root_var = tk.StringVar()
        self.theme_var = tk.StringVar()

        self.auto_terminate_var = tk.BooleanVar()
        self.accept_eula_var = tk.BooleanVar()
        self.clear_plugins_var = tk.BooleanVar()
        self.copy_plugin_var = tk.BooleanVar()

        ttk.Label(frame, text="Plugin jar").grid(row=0, column=0, sticky="w", padx=8, pady=6)
        ttk.Entry(frame, textvariable=self.plugin_jar_var).grid(row=0, column=1, sticky="ew", padx=8, pady=6)
        ttk.Button(frame, text="Browse", command=self._browse_plugin_jar).grid(row=0, column=2, padx=8, pady=6)

        ttk.Label(frame, text="Servers root").grid(row=1, column=0, sticky="w", padx=8, pady=6)
        ttk.Entry(frame, textvariable=self.servers_root_var).grid(row=1, column=1, sticky="ew", padx=8, pady=6)
        ttk.Button(frame, text="Browse", command=self._browse_servers_root).grid(row=1, column=2, padx=8, pady=6)

        ttk.Label(frame, text="Server jar name").grid(row=2, column=0, sticky="w", padx=8, pady=6)
        ttk.Entry(frame, textvariable=self.server_jar_name_var, width=20).grid(row=2, column=1, sticky="w", padx=8, pady=6)

        ttk.Label(frame, text="Memory Xms").grid(row=3, column=0, sticky="w", padx=8, pady=6)
        ttk.Entry(frame, textvariable=self.xms_var, width=10).grid(row=3, column=1, sticky="w", padx=8, pady=6)

        ttk.Label(frame, text="Memory Xmx").grid(row=4, column=0, sticky="w", padx=8, pady=6)
        ttk.Entry(frame, textvariable=self.xmx_var, width=10).grid(row=4, column=1, sticky="w", padx=8, pady=6)

        ttk.Label(frame, text="Boot wait (sec)").grid(row=5, column=0, sticky="w", padx=8, pady=6)
        ttk.Entry(frame, textvariable=self.boot_wait_var, width=10).grid(row=5, column=1, sticky="w", padx=8, pady=6)

        ttk.Label(frame, text="Shutdown wait (sec)").grid(row=6, column=0, sticky="w", padx=8, pady=6)
        ttk.Entry(frame, textvariable=self.shutdown_wait_var, width=10).grid(row=6, column=1, sticky="w", padx=8, pady=6)

        ttk.Label(frame, text="Max parallel (number or all)").grid(row=7, column=0, sticky="w", padx=8, pady=6)
        ttk.Entry(frame, textvariable=self.max_parallel_var, width=12).grid(
            row=7, column=1, sticky="w", padx=8, pady=6
        )

        ttk.Label(frame, text="Logs root").grid(row=8, column=0, sticky="w", padx=8, pady=6)
        ttk.Entry(frame, textvariable=self.logs_root_var).grid(row=8, column=1, sticky="ew", padx=8, pady=6)
        ttk.Button(frame, text="Browse", command=self._browse_logs_root).grid(row=8, column=2, padx=8, pady=6)

        ttk.Checkbutton(frame, text="Auto-terminate existing servers", variable=self.auto_terminate_var).grid(
            row=9, column=0, columnspan=2, sticky="w", padx=8, pady=4
        )
        ttk.Checkbutton(frame, text="Auto-accept EULA", variable=self.accept_eula_var).grid(
            row=10, column=0, columnspan=2, sticky="w", padx=8, pady=4
        )
        ttk.Checkbutton(frame, text="Clear plugins folder before copy", variable=self.clear_plugins_var).grid(
            row=11, column=0, columnspan=2, sticky="w", padx=8, pady=4
        )
        ttk.Checkbutton(frame, text="Copy plugin jar (replace existing)", variable=self.copy_plugin_var).grid(
            row=12, column=0, columnspan=2, sticky="w", padx=8, pady=4
        )

        ttk.Label(frame, text="Theme").grid(row=13, column=0, sticky="w", padx=8, pady=6)
        theme_select = ttk.Combobox(frame, textvariable=self.theme_var, values=["dark", "light"], state="readonly")
        theme_select.grid(row=13, column=1, sticky="w", padx=8, pady=6)
        theme_select.bind("<<ComboboxSelected>>", lambda _event: self._apply_theme(self.theme_var.get()))

        java_frame = ttk.LabelFrame(frame, text="Java Homes (optional)", style="Card.TLabelframe")
        java_frame.grid(row=14, column=0, columnspan=3, sticky="ew", padx=8, pady=8)
        java_frame.columnconfigure(1, weight=1)

        self.java_home_vars: dict[int, tk.StringVar] = {}
        row = 0
        for major in (8, 16, 17, 21):
            var = tk.StringVar()
            self.java_home_vars[major] = var
            ttk.Label(java_frame, text=f"JDK {major}").grid(row=row, column=0, sticky="w", padx=6, pady=4)
            ttk.Entry(java_frame, textvariable=var).grid(row=row, column=1, sticky="ew", padx=6, pady=4)
            ttk.Button(java_frame, text="Browse", command=lambda m=major: self._browse_java_home(m)).grid(
                row=row, column=2, padx=6, pady=4
            )
            row += 1
        ttk.Button(java_frame, text="Auto Detect", command=self._auto_detect_java_homes).grid(
            row=row, column=0, columnspan=3, sticky="w", padx=6, pady=6
        )

        button_frame = ttk.Frame(frame, style="Toolbar.TFrame")
        button_frame.grid(row=15, column=0, columnspan=3, sticky="w", padx=8, pady=10)
        ttk.Button(button_frame, text="Save Config", command=self._save_config, style="Accent.TButton").pack(
            side="left", padx=5
        )
        ttk.Button(button_frame, text="Reload Config", command=self._reload_config).pack(side="left", padx=5)

    def _build_servers_tab(self) -> None:
        frame = self.tab_servers
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)

        toolbar = ttk.Frame(frame, style="Toolbar.TFrame")
        toolbar.grid(row=0, column=0, sticky="ew", padx=8, pady=8)
        ttk.Button(toolbar, text="Refresh", command=self._refresh_servers).pack(side="left")
        ttk.Button(toolbar, text="Select All", command=self._select_all_servers).pack(side="left", padx=5)
        ttk.Button(toolbar, text="Select None", command=self._select_none_servers).pack(side="left", padx=5)

        self.server_listbox = tk.Listbox(frame, selectmode="extended")
        self.server_listbox.grid(row=1, column=0, sticky="nsew", padx=8, pady=8)
        self.server_listbox.bind("<<ListboxSelect>>", self._update_server_details)

        self.server_details = tk.Text(frame, height=8, wrap="word")
        self.server_details.grid(row=2, column=0, sticky="ew", padx=8, pady=8)
        self.server_details.configure(state="disabled")

    def _build_run_tab(self) -> None:
        frame = self.tab_run
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(2, weight=1)

        toolbar = ttk.Frame(frame, style="Toolbar.TFrame")
        toolbar.grid(row=0, column=0, sticky="ew", padx=8, pady=8)
        ttk.Button(toolbar, text="Start Tests", command=self._start_tests, style="Accent.TButton").pack(side="left")
        ttk.Button(toolbar, text="Stop", command=self._stop_tests, style="Danger.TButton").pack(side="left", padx=6)

        self.run_status_var = tk.StringVar(value="Idle")
        ttk.Label(frame, textvariable=self.run_status_var).grid(row=1, column=0, sticky="w", padx=8)

        columns = ("status", "details", "exit", "duration")
        self.results_tree = ttk.Treeview(frame, columns=columns, show="headings", height=12)
        self.results_tree.heading("status", text="Status")
        self.results_tree.heading("details", text="Details")
        self.results_tree.heading("exit", text="Exit")
        self.results_tree.heading("duration", text="Duration (s)")
        self.results_tree.column("status", width=100)
        self.results_tree.column("details", width=500)
        self.results_tree.column("exit", width=80)
        self.results_tree.column("duration", width=120)
        self.results_tree.grid(row=2, column=0, sticky="nsew", padx=8, pady=8)

        self.system_log = tk.Text(frame, height=8, wrap="word")
        self.system_log.grid(row=3, column=0, sticky="ew", padx=8, pady=8)
        self.system_log.configure(state="disabled")

    def _build_logs_tab(self) -> None:
        frame = self.tab_logs
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(0, weight=1)

        self.log_listbox = tk.Listbox(frame)
        self.log_listbox.grid(row=0, column=0, sticky="ns", padx=8, pady=8)
        self.log_listbox.bind("<<ListboxSelect>>", self._show_selected_log)

        log_frame = ttk.Frame(frame, style="Card.TFrame")
        log_frame.grid(row=0, column=1, sticky="nsew", padx=8, pady=8)
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)

        self.log_text = tk.Text(log_frame, wrap="word")
        self.log_text.grid(row=0, column=0, sticky="nsew")

        scroll = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.log_text.configure(yscrollcommand=scroll.set)

        controls = ttk.Frame(frame, style="Toolbar.TFrame")
        controls.grid(row=1, column=1, sticky="w", padx=8, pady=4)
        self.auto_scroll_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(controls, text="Auto-scroll", variable=self.auto_scroll_var).pack(side="left", padx=4)
        ttk.Button(controls, text="Open Log File", command=self._open_log_file).pack(side="left", padx=4)
        ttk.Button(controls, text="Open Logs Folder", command=self._open_logs_folder).pack(side="left", padx=4)

    def _browse_plugin_jar(self) -> None:
        path = filedialog.askopenfilename(title="Select Plugin Jar", filetypes=[("Jar Files", "*.jar")])
        if path:
            self.plugin_jar_var.set(path)

    def _browse_servers_root(self) -> None:
        path = filedialog.askdirectory(title="Select Servers Root")
        if path:
            self.servers_root_var.set(path)

    def _browse_logs_root(self) -> None:
        path = filedialog.askdirectory(title="Select Logs Root")
        if path:
            self.logs_root_var.set(path)

    def _browse_java_home(self, major: int) -> None:
        path = filedialog.askdirectory(title=f"Select JDK {major} Home")
        if path:
            self.java_home_vars[major].set(path)

    def _auto_detect_java_homes(self) -> None:
        detected = detect_java_homes(refresh=True)
        if not detected:
            messagebox.showinfo("Java Homes", "No Java installations detected.")
            return
        for major, var in self.java_home_vars.items():
            home = detected.get(major)
            if home:
                var.set(str(home))

    def _load_config_into_ui(self, config: AppConfig) -> None:
        self.plugin_jar_var.set(config.plugin_jar_path)
        self.servers_root_var.set(config.servers_root)
        self.server_jar_name_var.set(config.server_jar_name)
        self.xms_var.set(config.xms)
        self.xmx_var.set(config.xmx)
        self.boot_wait_var.set(str(config.boot_wait_seconds))
        self.shutdown_wait_var.set(str(config.shutdown_wait_seconds))
        self.max_parallel_var.set(str(config.max_parallel))
        self.logs_root_var.set(config.logs_root)
        self.theme_var.set(config.theme or "dark")
        self.auto_terminate_var.set(config.auto_terminate_existing)
        self.accept_eula_var.set(config.accept_eula)
        self.clear_plugins_var.set(config.clear_plugins)
        self.copy_plugin_var.set(config.copy_plugin_jar)

        for major, var in self.java_home_vars.items():
            var.set(config.java_homes.get(str(major), ""))
        detected = detect_java_homes()
        if detected:
            for major, var in self.java_home_vars.items():
                if not var.get().strip():
                    home = detected.get(major)
                    if home:
                        var.set(str(home))

    def _collect_config_from_ui(self) -> AppConfig:
        java_homes = {}
        for major, var in self.java_home_vars.items():
            value = var.get().strip()
            if value:
                java_homes[str(major)] = value

        return AppConfig(
            theme=(self.theme_var.get().strip().lower() or "dark"),
            servers_root=self.servers_root_var.get().strip(),
            plugin_jar_path=self.plugin_jar_var.get().strip(),
            server_jar_name=self.server_jar_name_var.get().strip() or "paper.jar",
            xms=self.xms_var.get().strip() or "1G",
            xmx=self.xmx_var.get().strip() or "1G",
            boot_wait_seconds=_safe_int(self.boot_wait_var.get(), 30),
            shutdown_wait_seconds=_safe_int(self.shutdown_wait_var.get(), 10),
            max_parallel=_normalize_max_parallel(self.max_parallel_var.get()),
            only_versions=self._get_selected_versions(),
            auto_terminate_existing=self.auto_terminate_var.get(),
            accept_eula=self.accept_eula_var.get(),
            clear_plugins=self.clear_plugins_var.get(),
            copy_plugin_jar=self.copy_plugin_var.get(),
            java_homes=java_homes,
            logs_root=self.logs_root_var.get().strip() or "logs",
        )

    def _save_config(self) -> None:
        self.config_data = self._collect_config_from_ui()
        save_config(self.config_path, self.config_data)
        self.engine.config = self.config_data
        self._apply_theme(self.config_data.theme)
        messagebox.showinfo("Saved", f"Config saved to {self.config_path}")

    def _reload_config(self) -> None:
        self.config_data = load_config(self.config_path)
        self.engine.config = self.config_data
        self._load_config_into_ui(self.config_data)
        self._apply_theme(self.config_data.theme)

    def _refresh_servers(self) -> None:
        try:
            config = self._collect_config_from_ui()
            temp_engine = TestEngine(config, self.project_root, self.event_queue)
            entries = temp_engine.discover_servers(only_versions=[])
        except Exception as exc:
            messagebox.showerror("Error", str(exc))
            return

        self._server_entries = [
            {
                "version": entry.version,
                "path": entry.path,
                "port": entry.port,
                "jdk": entry.jdk_major,
            }
            for entry in entries
        ]
        self._server_entries.sort(key=lambda item: (parse_version_key(item["version"]), item["version"]), reverse=True)

        self.server_listbox.delete(0, tk.END)
        selected_set = set(config.only_versions)
        for idx, entry in enumerate(self._server_entries):
            self.server_listbox.insert(tk.END, entry["version"])
            if selected_set and entry["version"] in selected_set:
                self.server_listbox.select_set(idx)

        self._update_server_details()

    def _select_all_servers(self) -> None:
        self.server_listbox.select_set(0, tk.END)

    def _select_none_servers(self) -> None:
        self.server_listbox.select_clear(0, tk.END)

    def _get_selected_versions(self) -> list[str]:
        selected = []
        for index in self.server_listbox.curselection():
            selected.append(self.server_listbox.get(index))
        return selected

    def _update_server_details(self, event=None) -> None:
        selections = self.server_listbox.curselection()
        details_lines = []
        for index in selections:
            entry = self._server_entries[index]
            details_lines.append(f"Version: {entry['version']}")
            details_lines.append(f"Path: {entry['path']}")
            details_lines.append(f"Port: {entry['port']}")
            details_lines.append(f"JDK: {entry['jdk']}")
            details_lines.append("")

        if not details_lines:
            details_lines = ["Select one or more servers to see details."]

        self.server_details.configure(state="normal")
        self.server_details.delete("1.0", tk.END)
        self.server_details.insert(tk.END, "\n".join(details_lines))
        self.server_details.configure(state="disabled")

    def _start_tests(self) -> None:
        if self._running:
            return

        config = self._collect_config_from_ui()
        if not config.plugin_jar_path:
            messagebox.showerror("Error", "Plugin jar path is required")
            return
        if not config.servers_root:
            messagebox.showerror("Error", "Servers root is required")
            return

        self.config_data = config
        self.engine = TestEngine(self.config_data, self.project_root, self.event_queue)

        try:
            entries = self.engine.discover_servers(only_versions=config.only_versions)
        except Exception as exc:
            messagebox.showerror("Error", str(exc))
            return

        self._running = True
        self._session_dir = None
        self._logs.clear()
        self._log_files.clear()
        self.run_status_var.set("Running...")

        for row in self.results_tree.get_children():
            self.results_tree.delete(row)
        for entry in entries:
            self.results_tree.insert("", tk.END, iid=entry.version, values=("QUEUED", "", "", ""))

        self.log_listbox.delete(0, tk.END)
        for entry in entries:
            self.log_listbox.insert(tk.END, entry.version)

        thread = threading.Thread(target=self.engine.run_tests, args=(entries,), daemon=True)
        thread.start()

    def _stop_tests(self) -> None:
        if self.engine:
            self.engine.stop()
            self.run_status_var.set("Stopping...")

    def _schedule_event_processing(self) -> None:
        self.after(150, self._process_events)

    def _process_events(self) -> None:
        try:
            while True:
                event = self.event_queue.get_nowait()
                self._handle_event(event)
        except queue.Empty:
            pass
        self._schedule_event_processing()

    def _handle_event(self, event: dict) -> None:
        event_type = event.get("type")
        if event_type == "session_start":
            session_dir = event.get("session_dir", "")
            if session_dir:
                self._session_dir = Path(session_dir)
                self._append_system_log(f"Session logs: {session_dir}")
        elif event_type == "session_end":
            self._running = False
            self.run_status_var.set("Finished")
        elif event_type == "system":
            self._append_system_log(event.get("message", ""))
        elif event_type == "status":
            version = event.get("version")
            status = event.get("status")
            if version and status and self.results_tree.exists(version):
                current = list(self.results_tree.item(version, "values"))
                if current:
                    current[0] = status
                    self.results_tree.item(version, values=current)
        elif event_type == "log":
            version = event.get("version")
            line = event.get("line")
            if version and line is not None:
                self._logs.setdefault(version, []).append(line)
                self._update_log_view_if_selected(version, line)
        elif event_type == "result":
            result = event.get("result", {})
            version = result.get("version")
            if not version:
                return
            details = "; ".join(result.get("details", []))
            exit_code = result.get("exit_code", "")
            duration = result.get("duration", 0.0)
            status = result.get("status", "")
            if self.results_tree.exists(version):
                self.results_tree.item(version, values=(status, details, exit_code, f"{duration:.1f}"))
            log_file = result.get("log_file")
            if log_file:
                self._log_files[version] = Path(log_file)
        else:
            return

    def _append_system_log(self, message: str) -> None:
        if not message:
            return
        self.system_log.configure(state="normal")
        self.system_log.insert(tk.END, message + "\n")
        self.system_log.configure(state="disabled")
        self.system_log.see(tk.END)

    def _update_log_view_if_selected(self, version: str, line: str) -> None:
        selection = self.log_listbox.curselection()
        if not selection:
            return
        selected_version = self.log_listbox.get(selection[0])
        if selected_version != version:
            return
        self.log_text.insert(tk.END, line + "\n")
        if self.auto_scroll_var.get():
            self.log_text.see(tk.END)

    def _show_selected_log(self, event=None) -> None:
        selection = self.log_listbox.curselection()
        if not selection:
            return
        version = self.log_listbox.get(selection[0])
        self.log_text.delete("1.0", tk.END)
        lines = self._logs.get(version)
        if lines:
            self.log_text.insert(tk.END, "\n".join(lines) + "\n")
        else:
            log_file = self._log_files.get(version)
            if log_file and log_file.exists():
                try:
                    content = log_file.read_text(encoding="utf-8", errors="replace")
                    self.log_text.insert(tk.END, content)
                except Exception:
                    self.log_text.insert(tk.END, "Log file could not be loaded.")
            else:
                self.log_text.insert(tk.END, "No logs for this server yet.")

    def _open_log_file(self) -> None:
        selection = self.log_listbox.curselection()
        if not selection:
            return
        version = self.log_listbox.get(selection[0])
        log_file = self._log_files.get(version)
        if not log_file or not log_file.exists():
            messagebox.showinfo("Log File", "Log file not available yet.")
            return
        if os.name == "nt":
            os.startfile(log_file)
        else:
            messagebox.showinfo("Log File", str(log_file))

    def _open_logs_folder(self) -> None:
        if not self._session_dir:
            messagebox.showinfo("Logs", "No session logs available yet.")
            return
        if os.name == "nt":
            os.startfile(self._session_dir)
        else:
            messagebox.showinfo("Logs", str(self._session_dir))

    def _apply_theme(self, theme_name: str) -> None:
        theme = (theme_name or "dark").strip().lower()
        if theme not in {"dark", "light"}:
            theme = "dark"
        colors = _theme_palette(theme)

        self.configure(bg=colors["bg"])
        self.option_add("*background", colors["bg"])
        self.option_add("*foreground", colors["fg"])
        self.option_add("*insertBackground", colors["fg"])
        self.option_add("*selectBackground", colors["select_bg"])
        self.option_add("*selectForeground", colors["select_fg"])
        self.option_add("*activeBackground", colors["panel_alt"])
        self.option_add("*activeForeground", colors["fg"])
        self.option_add("*highlightColor", colors["border_focus"])
        self.option_add("*highlightBackground", colors["border"])
        self.option_add("*TCombobox*Listbox*background", colors["panel"])
        self.option_add("*TCombobox*Listbox*foreground", colors["fg"])
        self.option_add("*TCombobox*Listbox*selectBackground", colors["select_bg"])
        self.option_add("*TCombobox*Listbox*selectForeground", colors["select_fg"])
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        style.configure(
            ".",
            background=colors["bg"],
            foreground=colors["fg"],
            bordercolor=colors["border"],
            lightcolor=colors["border"],
            darkcolor=colors["border"],
            focuscolor=colors["border_focus"],
        )
        style.configure("TFrame", background=colors["bg"])
        style.configure("Card.TFrame", background=colors["panel"])
        style.configure("Toolbar.TFrame", background=colors["panel_alt"])

        style.configure("TLabel", background=colors["bg"], foreground=colors["fg"])
        style.configure("Muted.TLabel", background=colors["bg"], foreground=colors["muted"])

        style.configure("TLabelframe", background=colors["panel"], foreground=colors["fg"], bordercolor=colors["border"])
        style.configure("TLabelframe.Label", background=colors["panel"], foreground=colors["fg"])

        style.configure(
            "TButton",
            background=colors["panel_alt"],
            foreground=colors["fg"],
            padding=(12, 6),
            borderwidth=1,
            relief="solid",
        )
        style.map(
            "TButton",
            background=[("active", colors["panel_raised"]), ("pressed", colors["panel"])],
            foreground=[("disabled", colors["muted"])],
            bordercolor=[("active", colors["border_focus"]), ("focus", colors["border_focus"])],
        )
        style.configure(
            "Accent.TButton",
            background=colors["accent"],
            foreground=colors["select_fg"],
            padding=(12, 6),
            borderwidth=1,
            relief="solid",
        )
        style.map(
            "Accent.TButton",
            background=[("active", colors["accent_hover"]), ("pressed", colors["accent_active"])],
            foreground=[("disabled", colors["muted"])],
        )
        style.configure(
            "Danger.TButton",
            background=colors["danger"],
            foreground=colors["select_fg"],
            padding=(12, 6),
            borderwidth=1,
            relief="solid",
        )
        style.map(
            "Danger.TButton",
            background=[("active", colors["danger_hover"]), ("pressed", colors["danger_active"])],
            foreground=[("disabled", colors["muted"])],
        )

        style.configure(
            "TEntry",
            fieldbackground=colors["entry_bg"],
            foreground=colors["fg"],
            background=colors["entry_bg"],
            padding=(8, 4),
            bordercolor=colors["border"],
            lightcolor=colors["border"],
            darkcolor=colors["border"],
            borderwidth=1,
            relief="solid",
        )
        style.map(
            "TEntry",
            fieldbackground=[("focus", colors["entry_focus"])],
            bordercolor=[("focus", colors["border_focus"])],
            lightcolor=[("focus", colors["border_focus"])],
            darkcolor=[("focus", colors["border_focus"])],
        )

        style.configure(
            "TCombobox",
            fieldbackground=colors["entry_bg"],
            background=colors["entry_bg"],
            foreground=colors["fg"],
            arrowcolor=colors["fg"],
            padding=(8, 4),
            bordercolor=colors["border"],
            lightcolor=colors["border"],
            darkcolor=colors["border"],
            borderwidth=1,
            relief="solid",
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", colors["entry_bg"]), ("focus", colors["entry_focus"])],
            background=[("readonly", colors["entry_bg"]), ("focus", colors["entry_focus"])],
            arrowcolor=[("disabled", colors["muted"])],
            bordercolor=[("focus", colors["border_focus"])],
            lightcolor=[("focus", colors["border_focus"])],
            darkcolor=[("focus", colors["border_focus"])],
        )

        style.configure("TCheckbutton", background=colors["bg"], foreground=colors["fg"])
        style.map(
            "TCheckbutton",
            background=[("active", colors["bg"])],
            foreground=[("disabled", colors["muted"])],
        )

        style.configure("TNotebook", background=colors["bg"], borderwidth=0, relief="flat")
        style.configure("TNotebook.Tab", background=colors["panel"], foreground=colors["muted"], padding=(16, 8))
        style.map(
            "TNotebook.Tab",
            background=[("selected", colors["panel_alt"]), ("active", colors["panel_alt"])],
            foreground=[("selected", colors["fg"]), ("active", colors["fg"])],
        )

        style.configure(
            "Treeview",
            background=colors["panel"],
            fieldbackground=colors["panel"],
            foreground=colors["fg"],
            bordercolor=colors["border"],
            rowheight=24,
            relief="flat",
        )
        style.map(
            "Treeview",
            background=[("selected", colors["select_bg"])],
            foreground=[("selected", colors["select_fg"])],
        )
        style.configure(
            "Treeview.Heading",
            background=colors["panel_alt"],
            foreground=colors["fg"],
            bordercolor=colors["border"],
            relief="flat",
        )
        style.map("Treeview.Heading", background=[("active", colors["panel_raised"])])

        style.configure(
            "Vertical.TScrollbar",
            background=colors["panel_alt"],
            troughcolor=colors["bg"],
            bordercolor=colors["border"],
            arrowcolor=colors["fg"],
        )
        style.configure(
            "Horizontal.TScrollbar",
            background=colors["panel_alt"],
            troughcolor=colors["bg"],
            bordercolor=colors["border"],
            arrowcolor=colors["fg"],
        )

        for widget in (
            self.server_listbox,
            self.log_listbox,
        ):
            widget.configure(
                bg=colors["panel"],
                fg=colors["fg"],
                selectbackground=colors["select_bg"],
                selectforeground=colors["select_fg"],
                highlightbackground=colors["border"],
                highlightcolor=colors["border_focus"],
                relief="flat",
                bd=0,
                highlightthickness=1,
                activestyle="none",
                selectborderwidth=0,
            )

        for widget in (
            self.server_details,
            self.system_log,
            self.log_text,
        ):
            widget.configure(
                bg=colors["panel"],
                fg=colors["fg"],
                insertbackground=colors["fg"],
                highlightbackground=colors["border"],
                highlightcolor=colors["border_focus"],
                selectbackground=colors["select_bg"],
                selectforeground=colors["select_fg"],
                inactiveselectbackground=colors["select_bg"],
                relief="flat",
                bd=0,
                highlightthickness=1,
            )


def _safe_int(value: str, default: int) -> int:
    try:
        return int(value)
    except Exception:
        return default


def _normalize_max_parallel(value: str) -> str:
    if not value:
        return "2"
    normalized = value.strip().lower()
    if normalized == "all":
        return "all"
    if normalized.isdigit():
        return str(max(1, int(normalized)))
    return "2"


def _theme_palette(theme: str) -> Dict[str, str]:
    if theme == "light":
        return {
            "bg": "#f3f5f8",
            "panel": "#ffffff",
            "panel_alt": "#f7f9fc",
            "panel_raised": "#eef2f7",
            "fg": "#1c2026",
            "muted": "#5a6676",
            "accent": "#2f6fed",
            "accent_hover": "#3a79ff",
            "accent_active": "#285dc7",
            "entry_bg": "#ffffff",
            "entry_focus": "#eef3ff",
            "select_bg": "#2f6fed",
            "select_fg": "#ffffff",
            "border": "#cfd6e2",
            "border_focus": "#6b88c4",
            "danger": "#d64545",
            "danger_hover": "#e25a5a",
            "danger_active": "#c13c3c",
        }
    return {
        "bg": "#0f1115",
        "panel": "#171a21",
        "panel_alt": "#1b212c",
        "panel_raised": "#202838",
        "fg": "#e6e9ef",
        "muted": "#a4acb9",
        "accent": "#6aa6ff",
        "accent_hover": "#7db4ff",
        "accent_active": "#5a93e6",
        "entry_bg": "#151b26",
        "entry_focus": "#1a2130",
        "select_bg": "#2c5bd6",
        "select_fg": "#f8fbff",
        "border": "#253041",
        "border_focus": "#374a66",
        "danger": "#ff6b6b",
        "danger_hover": "#ff8181",
        "danger_active": "#e05b5b",
    }


def run_app() -> None:
    project_root = Path(__file__).resolve().parents[1]
    config_path = project_root / "config.json"
    app = PluginTesterApp(project_root, config_path)
    app.mainloop()
