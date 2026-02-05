import os
import queue
import threading
from pathlib import Path
from typing import Dict, List, Optional
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .config import AppConfig, load_config, save_config
from .engine import TestEngine
from .utils import (
    DEFAULT_SERVER_PORT,
    detect_java_homes,
    detect_java_homes_from_folder,
    parse_version_key,
    set_server_port,
)


class PluginTesterApp(tk.Tk):
    def __init__(self, project_root: Path, config_path: Path) -> None:
        super().__init__()
        self.project_root = project_root
        self.config_path = config_path
        self.title("Minecraft Plugin Tester")
        self.geometry("1280x1024")
        self.minsize(900, 600)

        self.event_queue: "queue.Queue[dict]" = queue.Queue()
        self._running = False
        self._session_dir: Optional[Path] = None
        self._logs: Dict[str, List[str]] = {}
        self._log_files: Dict[str, Path] = {}
        self._server_entries: List[dict] = []
        self._test_results: Dict[str, dict] = {}
        self._total_tests = 0
        self._completed_tests = 0

        self.config_data = load_config(self.config_path)
        self.engine = TestEngine(self.config_data, self.project_root, self.event_queue)

        self._build_ui()
        self._load_config_into_ui(self.config_data)
        self._schedule_event_processing()
        self._apply_theme(self.config_data.theme)
        self._bind_shortcuts()

    def _build_ui(self) -> None:
        # Main container
        main_container = ttk.Frame(self)
        main_container.pack(fill="both", expand=True)

        self.notebook = ttk.Notebook(main_container)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=(8, 0))

        self.tab_config = ttk.Frame(self.notebook)
        self.tab_servers = ttk.Frame(self.notebook)
        self.tab_run = ttk.Frame(self.notebook)
        self.tab_logs = ttk.Frame(self.notebook)

        self.notebook.add(self.tab_config, text="⚙ Configuration")
        self.notebook.add(self.tab_servers, text="📁 Servers")
        self.notebook.add(self.tab_run, text="▶ Run")
        self.notebook.add(self.tab_logs, text="📋 Logs")

        self._build_config_tab()
        self._build_servers_tab()
        self._build_run_tab()
        self._build_logs_tab()
        self._build_status_bar(main_container)

    def _build_status_bar(self, parent: ttk.Frame) -> None:
        self.status_bar = ttk.Frame(parent, style="StatusBar.TFrame")
        self.status_bar.pack(fill="x", side="bottom", padx=0, pady=0)

        self.status_label = ttk.Label(self.status_bar, text="Ready", style="StatusBar.TLabel")
        self.status_label.pack(side="left", padx=12, pady=6)

        self.version_label = ttk.Label(self.status_bar, text="v1.0.0", style="Muted.TLabel")
        self.version_label.pack(side="right", padx=12, pady=6)

    def _build_config_tab(self) -> None:
        # Create canvas with scrollbar for scrollable content
        self.config_canvas = tk.Canvas(self.tab_config, highlightthickness=0, borderwidth=0)
        scrollbar = ttk.Scrollbar(self.tab_config, orient="vertical", command=self.config_canvas.yview)
        self.config_scrollable_frame = ttk.Frame(self.config_canvas)

        self.config_scrollable_frame.bind(
            "<Configure>",
            lambda e: self.config_canvas.configure(scrollregion=self.config_canvas.bbox("all"))
        )

        self.config_canvas.create_window((0, 0), window=self.config_scrollable_frame, anchor="nw")
        self.config_canvas.configure(yscrollcommand=scrollbar.set)

        self.config_canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Enable mouse wheel scrolling
        def _on_mousewheel(event):
            self.config_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        self.config_canvas.bind_all("<MouseWheel>", _on_mousewheel)

        frame = self.config_scrollable_frame
        frame.columnconfigure(0, weight=1)

        # Variables
        self.plugin_jar_var = tk.StringVar()
        self.servers_root_var = tk.StringVar()
        self.test_plan_var = tk.StringVar()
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

        row = 0

        # ===== PATHS SECTION =====
        paths_frame = ttk.LabelFrame(frame, text="📂 Paths", style="Card.TLabelframe", padding=12)
        paths_frame.grid(row=row, column=0, sticky="ew", padx=12, pady=(12, 6))
        paths_frame.columnconfigure(1, weight=1)
        row += 1

        ttk.Label(paths_frame, text="Plugin JAR *", style="Required.TLabel").grid(row=0, column=0, sticky="w", padx=6, pady=6)
        plugin_entry = ttk.Entry(paths_frame, textvariable=self.plugin_jar_var)
        plugin_entry.grid(row=0, column=1, sticky="ew", padx=6, pady=6)
        ttk.Button(paths_frame, text="Browse", command=self._browse_plugin_jar).grid(row=0, column=2, padx=6, pady=6)

        ttk.Label(paths_frame, text="Servers Root *", style="Required.TLabel").grid(row=1, column=0, sticky="w", padx=6, pady=6)
        ttk.Entry(paths_frame, textvariable=self.servers_root_var).grid(row=1, column=1, sticky="ew", padx=6, pady=6)
        ttk.Button(paths_frame, text="Browse", command=self._browse_servers_root).grid(row=1, column=2, padx=6, pady=6)

        ttk.Label(paths_frame, text="Logs Root").grid(row=2, column=0, sticky="w", padx=6, pady=6)
        ttk.Entry(paths_frame, textvariable=self.logs_root_var).grid(row=2, column=1, sticky="ew", padx=6, pady=6)
        ttk.Button(paths_frame, text="Browse", command=self._browse_logs_root).grid(row=2, column=2, padx=6, pady=6)

        ttk.Label(paths_frame, text="Test Plan File").grid(row=3, column=0, sticky="w", padx=6, pady=6)
        ttk.Entry(paths_frame, textvariable=self.test_plan_var).grid(row=3, column=1, sticky="ew", padx=6, pady=6)
        ttk.Button(paths_frame, text="Browse", command=self._browse_test_plan).grid(row=3, column=2, padx=6, pady=6)

        # ===== SERVER SETTINGS SECTION =====
        server_frame = ttk.LabelFrame(frame, text="🖥 Server Settings", style="Card.TLabelframe", padding=12)
        server_frame.grid(row=row, column=0, sticky="ew", padx=12, pady=6)
        server_frame.columnconfigure(1, weight=1)
        server_frame.columnconfigure(3, weight=1)
        row += 1

        ttk.Label(server_frame, text="Server JAR Name").grid(row=0, column=0, sticky="w", padx=6, pady=6)
        ttk.Entry(server_frame, textvariable=self.server_jar_name_var, width=20).grid(row=0, column=1, sticky="w", padx=6, pady=6)

        ttk.Label(server_frame, text="Memory Xms").grid(row=0, column=2, sticky="w", padx=(24, 6), pady=6)
        ttk.Entry(server_frame, textvariable=self.xms_var, width=10).grid(row=0, column=3, sticky="w", padx=6, pady=6)

        ttk.Label(server_frame, text="Memory Xmx").grid(row=1, column=0, sticky="w", padx=6, pady=6)
        ttk.Entry(server_frame, textvariable=self.xmx_var, width=10).grid(row=1, column=1, sticky="w", padx=6, pady=6)

        ttk.Label(server_frame, text="Max Parallel").grid(row=1, column=2, sticky="w", padx=(24, 6), pady=6)
        ttk.Entry(server_frame, textvariable=self.max_parallel_var, width=12).grid(row=1, column=3, sticky="w", padx=6, pady=6)

        # ===== TIMING SECTION =====
        timing_frame = ttk.LabelFrame(frame, text="⏱ Timing", style="Card.TLabelframe", padding=12)
        timing_frame.grid(row=row, column=0, sticky="ew", padx=12, pady=6)
        timing_frame.columnconfigure(1, weight=1)
        timing_frame.columnconfigure(3, weight=1)
        row += 1

        ttk.Label(timing_frame, text="Boot Wait (sec)").grid(row=0, column=0, sticky="w", padx=6, pady=6)
        ttk.Entry(timing_frame, textvariable=self.boot_wait_var, width=10).grid(row=0, column=1, sticky="w", padx=6, pady=6)

        ttk.Label(timing_frame, text="Shutdown Wait (sec)").grid(row=0, column=2, sticky="w", padx=(24, 6), pady=6)
        ttk.Entry(timing_frame, textvariable=self.shutdown_wait_var, width=10).grid(row=0, column=3, sticky="w", padx=6, pady=6)

        # ===== OPTIONS SECTION =====
        options_frame = ttk.LabelFrame(frame, text="🔧 Options", style="Card.TLabelframe", padding=12)
        options_frame.grid(row=row, column=0, sticky="ew", padx=12, pady=6)
        row += 1

        options_inner = ttk.Frame(options_frame)
        options_inner.pack(fill="x")

        ttk.Checkbutton(options_inner, text="Auto-terminate existing servers", variable=self.auto_terminate_var).pack(side="left", padx=12, pady=4)
        ttk.Checkbutton(options_inner, text="Auto-accept EULA", variable=self.accept_eula_var).pack(side="left", padx=12, pady=4)
        ttk.Checkbutton(options_inner, text="Clear plugins folder", variable=self.clear_plugins_var).pack(side="left", padx=12, pady=4)
        ttk.Checkbutton(options_inner, text="Copy plugin JAR", variable=self.copy_plugin_var).pack(side="left", padx=12, pady=4)

        options_actions = ttk.Frame(options_frame)
        options_actions.pack(fill="x", pady=(6, 0))
        ttk.Button(
            options_actions,
            text="Reset Server Ports",
            command=self._reset_server_ports,
            style="Danger.TButton",
        ).pack(side="left", padx=12, pady=4)

        # ===== JAVA HOMES SECTION =====
        java_frame = ttk.LabelFrame(frame, text="☕ Java Homes", style="Card.TLabelframe", padding=12)
        java_frame.grid(row=row, column=0, sticky="ew", padx=12, pady=6)
        java_frame.columnconfigure(1, weight=1)
        row += 1

        self.java_home_vars: dict[int, tk.StringVar] = {}
        java_row = 0
        for major in (8, 16, 17, 21):
            var = tk.StringVar()
            self.java_home_vars[major] = var
            ttk.Label(java_frame, text=f"JDK {major}").grid(row=java_row, column=0, sticky="w", padx=6, pady=4)
            entry = ttk.Entry(java_frame, textvariable=var)
            entry.grid(row=java_row, column=1, sticky="ew", padx=6, pady=4)
            ttk.Button(java_frame, text="Browse", command=lambda m=major: self._browse_java_home(m)).grid(row=java_row, column=2, padx=6, pady=4)
            java_row += 1

        # JDK button bar
        jdk_buttons = ttk.Frame(java_frame)
        jdk_buttons.grid(row=java_row, column=0, columnspan=3, sticky="w", padx=6, pady=8)

        ttk.Button(jdk_buttons, text="🔍 Auto Detect", command=self._auto_detect_java_homes).pack(side="left", padx=(0, 8))
        ttk.Button(jdk_buttons, text="📂 Scan Folder", command=self._scan_jdk_folder).pack(side="left", padx=8)
        ttk.Button(jdk_buttons, text="✨ Clear All", command=self._clear_java_homes).pack(side="left", padx=8)

        # JDK Scan Paths
        java_row += 1
        self.jdk_scan_paths_var = tk.StringVar()
        ttk.Label(java_frame, text="Scan Paths", style="Muted.TLabel").grid(row=java_row, column=0, sticky="w", padx=6, pady=4)
        self.jdk_scan_entry = ttk.Entry(java_frame, textvariable=self.jdk_scan_paths_var)
        self.jdk_scan_entry.grid(row=java_row, column=1, sticky="ew", padx=6, pady=4)
        ttk.Button(java_frame, text="Add Path", command=self._add_jdk_scan_path).grid(row=java_row, column=2, padx=6, pady=4)

        # ===== APPEARANCE SECTION =====
        appearance_frame = ttk.LabelFrame(frame, text="🎨 Appearance", style="Card.TLabelframe", padding=12)
        appearance_frame.grid(row=row, column=0, sticky="ew", padx=12, pady=6)
        row += 1

        appearance_inner = ttk.Frame(appearance_frame)
        appearance_inner.pack(fill="x")

        ttk.Label(appearance_inner, text="Theme").pack(side="left", padx=6)
        theme_select = ttk.Combobox(appearance_inner, textvariable=self.theme_var, values=["dark", "light"], state="readonly", width=12)
        theme_select.pack(side="left", padx=6)
        theme_select.bind("<<ComboboxSelected>>", lambda _event: self._apply_theme(self.theme_var.get()))

        # ===== ACTION BUTTONS =====
        button_frame = ttk.Frame(frame, style="Toolbar.TFrame")
        button_frame.grid(row=row, column=0, sticky="ew", padx=12, pady=16)
        row += 1

        ttk.Button(button_frame, text="💾 Save Config", command=self._save_config, style="Accent.TButton").pack(side="left", padx=6)
        ttk.Button(button_frame, text="🔄 Reload Config", command=self._reload_config).pack(side="left", padx=6)
        ttk.Button(button_frame, text="📂 Open Config File", command=self._open_config_file).pack(side="left", padx=6)

    def _build_servers_tab(self) -> None:
        frame = self.tab_servers
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)

        # Toolbar
        toolbar = ttk.Frame(frame, style="Toolbar.TFrame")
        toolbar.grid(row=0, column=0, sticky="ew", padx=8, pady=8)

        ttk.Button(toolbar, text="🔄 Refresh", command=self._refresh_servers).pack(side="left")
        ttk.Button(toolbar, text="✓ Select All", command=self._select_all_servers).pack(side="left", padx=8)
        ttk.Button(toolbar, text="✗ Select None", command=self._select_none_servers).pack(side="left")

        self.server_count_label = ttk.Label(toolbar, text="0 servers", style="Muted.TLabel")
        self.server_count_label.pack(side="right", padx=12)

        # Main content area
        content = ttk.Frame(frame)
        content.grid(row=1, column=0, sticky="nsew", padx=8, pady=8)
        content.columnconfigure(1, weight=1)
        content.rowconfigure(0, weight=1)

        # Server list
        list_frame = ttk.Frame(content, style="Card.TFrame")
        list_frame.grid(row=0, column=0, sticky="ns", padx=(0, 8))

        self.server_listbox = tk.Listbox(list_frame, selectmode="extended", width=25)
        self.server_listbox.pack(fill="both", expand=True, padx=2, pady=2)
        self.server_listbox.bind("<<ListboxSelect>>", self._update_server_details)

        # Server details
        details_frame = ttk.LabelFrame(content, text="Server Details", style="Card.TLabelframe", padding=8)
        details_frame.grid(row=0, column=1, sticky="nsew")
        details_frame.columnconfigure(0, weight=1)
        details_frame.rowconfigure(0, weight=1)

        self.server_details = tk.Text(details_frame, wrap="word")
        self.server_details.grid(row=0, column=0, sticky="nsew")
        self.server_details.configure(state="disabled")

    def _build_run_tab(self) -> None:
        frame = self.tab_run
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(2, weight=1)

        # Toolbar
        toolbar = ttk.Frame(frame, style="Toolbar.TFrame")
        toolbar.grid(row=0, column=0, sticky="ew", padx=8, pady=8)

        self.start_btn = ttk.Button(toolbar, text="▶ Start Tests", command=self._start_tests, style="Accent.TButton")
        self.start_btn.pack(side="left")
        self.stop_btn = ttk.Button(toolbar, text="⏹ Stop", command=self._stop_tests, style="Danger.TButton")
        self.stop_btn.pack(side="left", padx=8)

        # Status and progress
        status_frame = ttk.Frame(frame)
        status_frame.grid(row=1, column=0, sticky="ew", padx=8, pady=(0, 8))
        status_frame.columnconfigure(0, weight=1)

        self.run_status_var = tk.StringVar(value="Ready to run tests")
        self.run_status_label = ttk.Label(status_frame, textvariable=self.run_status_var, style="Status.TLabel")
        self.run_status_label.grid(row=0, column=0, sticky="w")

        # Progress bar
        self.progress_var = tk.DoubleVar(value=0)
        self.progress_bar = ttk.Progressbar(status_frame, variable=self.progress_var, maximum=100, mode="determinate")
        self.progress_bar.grid(row=1, column=0, sticky="ew", pady=(4, 0))

        # Stats
        self.stats_frame = ttk.Frame(status_frame)
        self.stats_frame.grid(row=2, column=0, sticky="w", pady=(8, 0))

        self.pass_count_var = tk.StringVar(value="✓ Pass: 0")
        self.fail_count_var = tk.StringVar(value="✗ Fail: 0")
        self.warn_count_var = tk.StringVar(value="⚠ Warn: 0")

        ttk.Label(self.stats_frame, textvariable=self.pass_count_var, style="Success.TLabel").pack(side="left", padx=(0, 16))
        ttk.Label(self.stats_frame, textvariable=self.fail_count_var, style="Danger.TLabel").pack(side="left", padx=(0, 16))
        ttk.Label(self.stats_frame, textvariable=self.warn_count_var, style="Warning.TLabel").pack(side="left")

        # Results tree
        columns = ("server", "status", "details", "exit", "duration")
        self.results_tree = ttk.Treeview(frame, columns=columns, show="headings", height=12)
        self.results_tree.heading("server", text="Server")
        self.results_tree.heading("status", text="Status")
        self.results_tree.heading("details", text="Details")
        self.results_tree.heading("exit", text="Exit")
        self.results_tree.heading("duration", text="Duration (s)")
        self.results_tree.column("server", width=160)
        self.results_tree.column("status", width=100)
        self.results_tree.column("details", width=500)
        self.results_tree.column("exit", width=80)
        self.results_tree.column("duration", width=120)
        self.results_tree.grid(row=2, column=0, sticky="nsew", padx=8, pady=8)

        # System log
        log_frame = ttk.LabelFrame(frame, text="System Log", style="Card.TLabelframe", padding=4)
        log_frame.grid(row=3, column=0, sticky="ew", padx=8, pady=(0, 8))
        log_frame.columnconfigure(0, weight=1)

        self.system_log = tk.Text(log_frame, height=6, wrap="word")
        self.system_log.grid(row=0, column=0, sticky="ew")
        self.system_log.configure(state="disabled")

    def _build_logs_tab(self) -> None:
        frame = self.tab_logs
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(1, weight=1)

        # Toolbar
        toolbar = ttk.Frame(frame, style="Toolbar.TFrame")
        toolbar.grid(row=0, column=0, columnspan=2, sticky="ew", padx=8, pady=8)

        ttk.Label(toolbar, text="🔍 Filter:").pack(side="left", padx=(0, 4))
        self.log_filter_var = tk.StringVar()
        self.log_filter_var.trace_add("write", self._filter_log)
        filter_entry = ttk.Entry(toolbar, textvariable=self.log_filter_var, width=30)
        filter_entry.pack(side="left", padx=4)

        ttk.Button(toolbar, text="Clear Filter", command=lambda: self.log_filter_var.set("")).pack(side="left", padx=8)

        self.log_level_var = tk.StringVar(value="all")
        ttk.Label(toolbar, text="Level:").pack(side="left", padx=(16, 4))
        level_combo = ttk.Combobox(toolbar, textvariable=self.log_level_var, values=["all", "errors", "warnings"], state="readonly", width=10)
        level_combo.pack(side="left")
        level_combo.bind("<<ComboboxSelected>>", lambda _: self._filter_log())

        ttk.Button(toolbar, text="🗑 Clear Logs", command=self._clear_current_log).pack(side="right")

        # List of servers
        list_frame = ttk.Frame(frame, style="Card.TFrame")
        list_frame.grid(row=1, column=0, sticky="ns", padx=8, pady=8)

        self.log_listbox = tk.Listbox(list_frame, width=20)
        self.log_listbox.pack(fill="both", expand=True, padx=2, pady=2)
        self.log_listbox.bind("<<ListboxSelect>>", self._show_selected_log)

        # Log content
        log_frame = ttk.Frame(frame, style="Card.TFrame")
        log_frame.grid(row=1, column=1, sticky="nsew", padx=(0, 8), pady=8)
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)

        self.log_text = tk.Text(log_frame, wrap="word")
        self.log_text.grid(row=0, column=0, sticky="nsew")

        scroll = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.log_text.configure(yscrollcommand=scroll.set)

        # Controls
        controls = ttk.Frame(frame, style="Toolbar.TFrame")
        controls.grid(row=2, column=1, sticky="w", padx=8, pady=(0, 8))

        self.auto_scroll_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(controls, text="Auto-scroll", variable=self.auto_scroll_var).pack(side="left", padx=4)
        ttk.Button(controls, text="📄 Open Log File", command=self._open_log_file).pack(side="left", padx=8)
        ttk.Button(controls, text="📁 Open Logs Folder", command=self._open_logs_folder).pack(side="left", padx=4)

    def _bind_shortcuts(self) -> None:
        self.bind("<Control-s>", lambda e: self._save_config())
        self.bind("<Control-r>", lambda e: self._reload_config())
        self.bind("<F5>", lambda e: self._refresh_servers())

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

    def _browse_test_plan(self) -> None:
        path = filedialog.askopenfilename(
            title="Select Test Plan File",
            filetypes=[("JSON Files", "*.json"), ("All Files", "*.*")],
        )
        if path:
            self.test_plan_var.set(path)

    def _browse_java_home(self, major: int) -> None:
        path = filedialog.askdirectory(title=f"Select JDK {major} Home")
        if path:
            self.java_home_vars[major].set(path)

    def _auto_detect_java_homes(self) -> None:
        self._set_status("Detecting Java installations...")
        
        # Get custom scan paths
        scan_paths = self._get_scan_paths_list()
        custom_paths = [Path(p) for p in scan_paths if p.strip()]
        
        detected = detect_java_homes(refresh=True, custom_scan_paths=custom_paths if custom_paths else None)
        if not detected:
            messagebox.showinfo("Java Homes", "No Java installations detected.")
            self._set_status("Ready")
            return
        
        found_count = 0
        for major, var in self.java_home_vars.items():
            home = detected.get(major)
            if home:
                var.set(str(home))
                found_count += 1
        
        self._set_status(f"Detected {found_count} JDK installation(s)")
        messagebox.showinfo("Java Homes", f"Found {found_count} JDK installation(s)")

    def _scan_jdk_folder(self) -> None:
        path = filedialog.askdirectory(title="Select Folder to Scan for JDKs")
        if not path:
            return
        
        self._set_status(f"Scanning {path} for JDKs...")
        detected = detect_java_homes_from_folder(Path(path))
        
        if not detected:
            messagebox.showinfo("Scan Results", f"No JDK installations found in:\n{path}")
            self._set_status("Ready")
            return
        
        found_count = 0
        for major, home in detected.items():
            if major in self.java_home_vars:
                self.java_home_vars[major].set(str(home))
                found_count += 1
        
        # Add to scan paths if not already there
        current_paths = self._get_scan_paths_list()
        if path not in current_paths:
            current_paths.append(path)
            self.jdk_scan_paths_var.set("; ".join(current_paths))
        
        self._set_status(f"Found {found_count} JDK(s) in folder")
        messagebox.showinfo("Scan Results", f"Found {len(detected)} JDK installation(s):\n" + 
                          "\n".join(f"  JDK {major}: {home}" for major, home in sorted(detected.items())))

    def _add_jdk_scan_path(self) -> None:
        path = filedialog.askdirectory(title="Add JDK Scan Path")
        if not path:
            return
        
        current_paths = self._get_scan_paths_list()
        if path not in current_paths:
            current_paths.append(path)
            self.jdk_scan_paths_var.set("; ".join(current_paths))

    def _get_scan_paths_list(self) -> List[str]:
        text = self.jdk_scan_paths_var.get()
        if not text.strip():
            return []
        return [p.strip() for p in text.split(";") if p.strip()]

    def _clear_java_homes(self) -> None:
        for var in self.java_home_vars.values():
            var.set("")
        self._set_status("Cleared all Java home paths")

    def _reset_server_ports(self) -> None:
        if self._running:
            messagebox.showwarning("Reset Ports", "Stop running tests before resetting ports.")
            return
        servers_root = self.servers_root_var.get().strip()
        if not servers_root:
            messagebox.showerror("Reset Ports", "Servers root is required.")
            return
        confirm = messagebox.askyesno(
            "Reset Ports",
            f"Reset server port to {DEFAULT_SERVER_PORT} for all servers?",
        )
        if not confirm:
            return

        self._set_status("Resetting server ports...")
        try:
            config = self._collect_config_from_ui()
            temp_engine = TestEngine(config, self.project_root, self.event_queue)
            entries = temp_engine.discover_servers(only_versions=[])
        except Exception as exc:
            messagebox.showerror("Reset Ports", str(exc))
            self._set_status("Error resetting ports")
            return

        updated = 0
        failed = 0
        for entry in entries:
            try:
                set_server_port(entry.path, DEFAULT_SERVER_PORT)
                updated += 1
            except Exception:
                failed += 1

        self._set_status(f"Reset ports for {updated} server(s)")
        message = f"Reset port to {DEFAULT_SERVER_PORT} for {updated} server(s)."
        if failed:
            message += f" Failed: {failed}."
        messagebox.showinfo("Reset Ports", message)
        self._refresh_servers()

    def _open_config_file(self) -> None:
        if os.name == "nt":
            os.startfile(self.config_path)
        else:
            messagebox.showinfo("Config File", str(self.config_path))

    def _set_status(self, message: str) -> None:
        self.status_label.configure(text=message)
        self.update_idletasks()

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
        self.test_plan_var.set(config.test_plan_path)
        self.theme_var.set(config.theme or "dark")
        self.auto_terminate_var.set(config.auto_terminate_existing)
        self.accept_eula_var.set(config.accept_eula)
        self.clear_plugins_var.set(config.clear_plugins)
        self.copy_plugin_var.set(config.copy_plugin_jar)
        self.jdk_scan_paths_var.set("; ".join(config.jdk_scan_paths))

        for major, var in self.java_home_vars.items():
            var.set(config.java_homes.get(str(major), ""))
        
        # Try auto-detect if not configured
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
            test_plan_path=self.test_plan_var.get().strip(),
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
            jdk_scan_paths=self._get_scan_paths_list(),
            logs_root=self.logs_root_var.get().strip() or "logs",
        )

    def _save_config(self) -> None:
        self.config_data = self._collect_config_from_ui()
        save_config(self.config_path, self.config_data)
        self.engine.config = self.config_data
        self._apply_theme(self.config_data.theme)
        self._set_status(f"Config saved to {self.config_path.name}")
        messagebox.showinfo("Saved", f"Config saved to {self.config_path}")

    def _reload_config(self) -> None:
        self.config_data = load_config(self.config_path)
        self.engine.config = self.config_data
        self._load_config_into_ui(self.config_data)
        self._apply_theme(self.config_data.theme)
        self._set_status("Config reloaded")

    def _refresh_servers(self) -> None:
        self._set_status("Refreshing servers...")
        try:
            config = self._collect_config_from_ui()
            temp_engine = TestEngine(config, self.project_root, self.event_queue)
            entries = temp_engine.discover_servers(only_versions=[])
        except Exception as exc:
            messagebox.showerror("Error", str(exc))
            self._set_status("Error refreshing servers")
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

        self.server_count_label.configure(text=f"{len(self._server_entries)} servers")
        self._update_server_details()
        self._set_status(f"Found {len(self._server_entries)} servers")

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
            # Check JDK availability
            jdk_major = entry['jdk']
            jdk_path = self.java_home_vars.get(jdk_major, tk.StringVar()).get()
            jdk_status = "✓" if jdk_path else "✗ Not configured"
            
            details_lines.append(f"═══ {entry['version']} ═══")
            details_lines.append(f"  Path: {entry['path']}")
            details_lines.append(f"  Port: {entry['port']}")
            details_lines.append(f"  JDK: {entry['jdk']} ({jdk_status})")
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
        self._test_results.clear()
        self._total_tests = len(entries)
        self._completed_tests = 0
        
        self.run_status_var.set(f"Running tests on {len(entries)} server(s)...")
        self._set_status("Running tests...")
        self.progress_var.set(0)
        self._update_stats()

        for row in self.results_tree.get_children():
            self.results_tree.delete(row)
        for entry in entries:
            self.results_tree.insert(
                "",
                tk.END,
                iid=entry.version,
                values=(entry.version, "⏳ QUEUED", "", "", ""),
            )

        self.log_listbox.delete(0, tk.END)
        for entry in entries:
            self.log_listbox.insert(tk.END, entry.version)

        thread = threading.Thread(target=self.engine.run_tests, args=(entries,), daemon=True)
        thread.start()

    def _stop_tests(self) -> None:
        if self.engine:
            self.engine.stop()
            self.run_status_var.set("Stopping tests...")
            self._set_status("Stopping...")

    def _update_stats(self) -> None:
        pass_count = sum(1 for r in self._test_results.values() if r.get("status") == "SUCCESS")
        fail_count = sum(1 for r in self._test_results.values() if r.get("status") in ("FAIL", "ERROR"))
        warn_count = sum(1 for r in self._test_results.values() if r.get("status") == "WARN")
        
        self.pass_count_var.set(f"✓ Pass: {pass_count}")
        self.fail_count_var.set(f"✗ Fail: {fail_count}")
        self.warn_count_var.set(f"⚠ Warn: {warn_count}")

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
                self._append_system_log(f"📁 Session logs: {session_dir}")
        elif event_type == "session_end":
            self._running = False
            self.run_status_var.set("Tests completed")
            self._set_status("Tests completed")
            self.progress_var.set(100)
        elif event_type == "system":
            self._append_system_log(event.get("message", ""))
        elif event_type == "status":
            version = event.get("version")
            status = event.get("status")
            if version and status and self.results_tree.exists(version):
                current = list(self.results_tree.item(version, "values"))
                if current:
                    status_icon = {"QUEUED": "⏳", "RUNNING": "🔄", "DONE": "✓"}.get(status, "")
                    current[1] = f"{status_icon} {status}"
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
            
            self._test_results[version] = result
            self._completed_tests += 1
            
            # Update progress
            if self._total_tests > 0:
                progress = (self._completed_tests / self._total_tests) * 100
                self.progress_var.set(progress)
            
            details = "; ".join(result.get("details", []))
            exit_code = result.get("exit_code", "")
            duration = result.get("duration", 0.0)
            status = result.get("status", "")
            
            status_icons = {
                "SUCCESS": "✓",
                "FAIL": "✗",
                "ERROR": "⚠",
                "WARN": "⚡",
                "CANCELLED": "⏹"
            }
            status_display = f"{status_icons.get(status, '')} {status}"
            
            if self.results_tree.exists(version):
                self.results_tree.item(
                    version,
                    values=(version, status_display, details, exit_code, f"{duration:.1f}"),
                )
            
            log_file = result.get("log_file")
            if log_file:
                self._log_files[version] = Path(log_file)
            
            self._update_stats()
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
        
        # Apply filter
        filter_text = self.log_filter_var.get().lower()
        level = self.log_level_var.get()
        
        if filter_text and filter_text not in line.lower():
            return
        if level == "errors" and "[ERROR]" not in line and "[SEVERE]" not in line:
            return
        if level == "warnings" and "[WARN]" not in line and "[WARNING]" not in line and "[ERROR]" not in line and "[SEVERE]" not in line:
            return
        
        self.log_text.insert(tk.END, line + "\n")
        if self.auto_scroll_var.get():
            self.log_text.see(tk.END)

    def _filter_log(self, *args) -> None:
        self._show_selected_log()

    def _clear_current_log(self) -> None:
        self.log_text.delete("1.0", tk.END)

    def _show_selected_log(self, event=None) -> None:
        selection = self.log_listbox.curselection()
        if not selection:
            return
        version = self.log_listbox.get(selection[0])
        self.log_text.delete("1.0", tk.END)
        
        filter_text = self.log_filter_var.get().lower()
        level = self.log_level_var.get()
        
        lines = self._logs.get(version)
        if lines:
            filtered_lines = []
            for line in lines:
                if filter_text and filter_text not in line.lower():
                    continue
                if level == "errors" and "[ERROR]" not in line and "[SEVERE]" not in line:
                    continue
                if level == "warnings" and "[WARN]" not in line and "[WARNING]" not in line and "[ERROR]" not in line and "[SEVERE]" not in line:
                    continue
                filtered_lines.append(line)
            self.log_text.insert(tk.END, "\n".join(filtered_lines) + "\n")
        else:
            log_file = self._log_files.get(version)
            if log_file and log_file.exists():
                try:
                    content = log_file.read_text(encoding="utf-8", errors="replace")
                    filtered_lines = []
                    for line in content.splitlines():
                        if filter_text and filter_text not in line.lower():
                            continue
                        if level == "errors" and "[ERROR]" not in line and "[SEVERE]" not in line:
                            continue
                        if level == "warnings" and "[WARN]" not in line and "[WARNING]" not in line and "[ERROR]" not in line and "[SEVERE]" not in line:
                            continue
                        filtered_lines.append(line)
                    self.log_text.insert(tk.END, "\n".join(filtered_lines))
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
        style.configure("StatusBar.TFrame", background=colors["panel_alt"])

        style.configure("TLabel", background=colors["bg"], foreground=colors["fg"])
        style.configure("Muted.TLabel", background=colors["bg"], foreground=colors["muted"])
        style.configure("StatusBar.TLabel", background=colors["panel_alt"], foreground=colors["fg"])
        style.configure("Status.TLabel", background=colors["bg"], foreground=colors["accent"], font=("Segoe UI", 10, "bold"))
        style.configure("Required.TLabel", background=colors["bg"], foreground=colors["fg"], font=("Segoe UI", 9, "bold"))
        style.configure("Success.TLabel", background=colors["bg"], foreground=colors["success"])
        style.configure("Danger.TLabel", background=colors["bg"], foreground=colors["danger"])
        style.configure("Warning.TLabel", background=colors["bg"], foreground=colors["warning"])

        style.configure("TLabelframe", background=colors["panel"], foreground=colors["fg"], bordercolor=colors["border"])
        style.configure("TLabelframe.Label", background=colors["panel"], foreground=colors["fg"], font=("Segoe UI", 10, "bold"))
        style.configure("Card.TLabelframe", background=colors["panel"], foreground=colors["fg"], bordercolor=colors["border"])
        style.configure("Card.TLabelframe.Label", background=colors["panel"], foreground=colors["fg"], font=("Segoe UI", 10, "bold"))

        style.configure(
            "TButton",
            background=colors["panel_alt"],
            foreground=colors["fg"],
            padding=(14, 8),
            borderwidth=1,
            relief="solid",
            font=("Segoe UI", 9),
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
            padding=(14, 8),
            borderwidth=1,
            relief="solid",
            font=("Segoe UI", 9, "bold"),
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
            padding=(14, 8),
            borderwidth=1,
            relief="solid",
            font=("Segoe UI", 9),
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
            padding=(10, 6),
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
            padding=(10, 6),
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
        style.configure("TNotebook.Tab", background=colors["panel"], foreground=colors["muted"], padding=(20, 10), font=("Segoe UI", 9))
        style.map(
            "TNotebook.Tab",
            background=[("selected", colors["panel_alt"]), ("active", colors["panel_alt"])],
            foreground=[("selected", colors["fg"]), ("active", colors["fg"])],
        )

        style.configure(
            "TProgressbar",
            background=colors["accent"],
            troughcolor=colors["panel"],
            bordercolor=colors["border"],
            lightcolor=colors["accent"],
            darkcolor=colors["accent"],
        )

        style.configure(
            "Treeview",
            background=colors["panel"],
            fieldbackground=colors["panel"],
            foreground=colors["fg"],
            bordercolor=colors["border"],
            rowheight=28,
            relief="flat",
            font=("Segoe UI", 9),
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
            font=("Segoe UI", 9, "bold"),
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

        if hasattr(self, "config_canvas"):
            self.config_canvas.configure(
                bg=colors["bg"],
                highlightbackground=colors["bg"],
                highlightcolor=colors["border_focus"],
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
                font=("Segoe UI", 9),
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
                font=("Consolas", 9),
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
            "bg": "#f5f7fa",
            "panel": "#ffffff",
            "panel_alt": "#f0f3f7",
            "panel_raised": "#e8ecf2",
            "fg": "#1a1d23",
            "muted": "#6b7785",
            "accent": "#3b82f6",
            "accent_hover": "#4d8ff7",
            "accent_active": "#2970e3",
            "entry_bg": "#ffffff",
            "entry_focus": "#f0f6ff",
            "select_bg": "#3b82f6",
            "select_fg": "#ffffff",
            "border": "#d1d9e6",
            "border_focus": "#7ba3e0",
            "success": "#22c55e",
            "warning": "#f59e0b",
            "danger": "#ef4444",
            "danger_hover": "#f87171",
            "danger_active": "#dc2626",
        }
    return {
        "bg": "#0d1117",
        "panel": "#161b22",
        "panel_alt": "#1c232d",
        "panel_raised": "#242c38",
        "fg": "#e6edf3",
        "muted": "#8b949e",
        "accent": "#58a6ff",
        "accent_hover": "#6fb3ff",
        "accent_active": "#4a95e8",
        "entry_bg": "#0d1117",
        "entry_focus": "#161b22",
        "select_bg": "#264f78",
        "select_fg": "#f0f6fc",
        "border": "#30363d",
        "border_focus": "#4a5568",
        "success": "#3fb950",
        "warning": "#d29922",
        "danger": "#f85149",
        "danger_hover": "#ff6b61",
        "danger_active": "#da3633",
    }


def run_app() -> None:
    project_root = Path(__file__).resolve().parents[1]
    config_path = project_root / "config.json"
    app = PluginTesterApp(project_root, config_path)
    app.mainloop()
