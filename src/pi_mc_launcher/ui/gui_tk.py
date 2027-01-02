"""Ultra-light dark-themed Tkinter GUI for Raspberry Pi Minecraft Launcher."""

from __future__ import annotations

import queue
import re
import subprocess
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Dict, List, Optional

from ..game import after_game
from ..core.accounts import ensure_fresh_account, login_with_token, make_offline_account, offline_uuid
from ..core.browser_login import APP_ID_HELP, CLIENT_ID_RE, Cancelled, sign_in
from ..core.bundle import launch_command
from ..core.config import (
    LauncherConfig,
    LauncherPaths,
    Profile,
    detect_arch,
    detect_total_ram_mb,
    find_java_binaries,
    is_raspberry_pi,
    load_config,
    recommended_ram_mb,
    save_config,
    unique_profile_id,
)
from ..game.loaders import extract_loader_version, install_loader_version, is_loader_installed, list_loader_versions
from ..content.mods import (
    SUPPORTED_MOD_LOADERS,
    InstalledMod,
    ModSearchHit,
    ModSearchResult,
    ModUpdateInfo,
    add_local_mod,
    check_mod_updates,
    delete_mod,
    get_installed_mod_identifiers,
    install_curseforge_mod,
    install_modrinth_mod,
    install_pi_performance_pack,
    is_mod_hit_installed,
    list_installed_mods,
    search_curseforge_paged,
    search_modrinth_paged,
    toggle_mod,
    update_all_mods,
)
from ..game.mojang import VersionEntry, get_version_manifest, install_and_prepare, list_installed_versions
from ..content.prism_import import import_prism_accounts, import_prism_instance
from ..game.runner import launch_minecraft, start_game

BG = "#12151c"
CARD = "#1b202b"
INPUT = "#252c3b"
FG = "#e8edf5"
MUTED = "#94a3b8"
ACCENT = "#34c759"
ACCENT_DARK = "#249b42"
BORDER = "#2d3548"
DANGER = "#e05252"


LAUNCHER_PY = Path(__file__).resolve().parents[3] / "launcher.py"

class PiMcLauncherApp:
    """Main Tkinter application window."""

    def __init__(self, root: tk.Tk, data_dir: Optional[Path] = None) -> None:
        self.root = root
        self.paths = LauncherPaths(data_dir)
        self.cfg: LauncherConfig = load_config(self.paths)
        self.total_ram_mb = detect_total_ram_mb()
        self.os_name, self.arch, _ = detect_arch()

        self.manifest_versions: List[VersionEntry] = []
        self.modrinth_hits: List[ModSearchHit] = []
        self.mod_search_page = 1
        self.mod_search_total_pages = 1
        self.mod_search_total_hits = 0
        self.installed_mods_cache: List[InstalledMod] = []
        self.mod_updates: Dict[Path, ModUpdateInfo] = {}
        self.game_process: Optional[subprocess.Popen[str]] = None
        self.is_busy = False

        # Thread-safe UI event queue
        self.ui_queue: queue.Queue[tuple] = queue.Queue()

        self._setup_window()
        self._apply_theme()
        self._build_ui()
        self._refresh_all()

        # Poll background messages smoothly without blocking Tk loop
        self.root.after(80, self._drain_queue)
        # Fetch version manifest asynchronously on startup
        self._run_bg(self._task_load_manifest, False)

    def _setup_window(self) -> None:
        self.root.title("PiMC Launcher — Offline Raspberry Pi Edition")
        self.root.geometry("860x580")
        self.root.minsize(680, 460)
        self.root.configure(bg=BG)

    def _apply_theme(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", background=BG, foreground=FG, fieldbackground=INPUT, bordercolor=BORDER)
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD, relief="flat")
        style.configure("TLabel", background=BG, foreground=FG, font=("TkDefaultFont", 10))
        style.configure("Card.TLabel", background=CARD, foreground=FG, font=("TkDefaultFont", 10))
        style.configure("Muted.TLabel", background=BG, foreground=MUTED, font=("TkDefaultFont", 9))
        style.configure("CardMuted.TLabel", background=CARD, foreground=MUTED, font=("TkDefaultFont", 9))
        style.configure("Header.TLabel", background=BG, foreground=FG, font=("TkDefaultFont", 14, "bold"))
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background=CARD, foreground=MUTED, padding=(12, 6))
        style.map("TNotebook.Tab", background=[("selected", INPUT)], foreground=[("selected", FG)])
        style.configure("TButton", background=INPUT, foreground=FG, borderwidth=0, padding=(10, 5))
        style.map("TButton", background=[("active", "#323b4f")])
        style.configure("Play.TButton", background=ACCENT, foreground="#08140b", font=("TkDefaultFont", 11, "bold"), padding=(20, 8))
        style.map("Play.TButton", background=[("active", ACCENT_DARK), ("disabled", "#384252")])
        style.configure("Danger.TButton", background=DANGER, foreground="#ffffff", padding=(10, 5))
        style.configure("TCheckbutton", background=CARD, foreground=FG)
        style.map("TCheckbutton", background=[("active", CARD)], foreground=[("active", FG)])
        style.configure("TCombobox", fieldbackground=INPUT, background=INPUT, foreground=FG, arrowcolor=FG)
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", INPUT), ("disabled", CARD)],
            foreground=[("disabled", MUTED)],
            selectbackground=[("readonly", INPUT)],
            selectforeground=[("readonly", FG)],
        )
        for opt, color in (("background", INPUT), ("foreground", FG), ("selectBackground", "#2e4b73")):
            self.root.option_add(f"*TCombobox*Listbox.{opt}", color)
        style.configure("TEntry", fieldbackground=INPUT, foreground=FG, insertcolor=FG)
        style.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=FG, rowheight=24, borderwidth=0)
        style.configure("Treeview.Heading", background=INPUT, foreground=FG, relief="flat")
        style.map("Treeview", background=[("selected", "#2e4b73")], foreground=[("selected", FG)])
        style.configure("Horizontal.TProgressbar", troughcolor=INPUT, background=ACCENT, thickness=10)

    def _build_ui(self) -> None:
        # Top header
        top = ttk.Frame(self.root, padding=(12, 10, 12, 6))
        top.pack(fill="x")
        ttk.Label(top, text="PiMC Launcher", style="Header.TLabel").pack(side="left")

        hw_tag = "Raspberry Pi" if is_raspberry_pi() else self.os_name.capitalize()
        ram_gb = round(self.total_ram_mb / 1024, 1)
        ttk.Label(
            top,
            text=f"  {hw_tag} ({self.arch}) • {ram_gb} GB RAM",
            style="Muted.TLabel",
        ).pack(side="left", padx=(6, 0))

        # Quick selectors on top right
        self.account_var = tk.StringVar()
        self.profile_var = tk.StringVar()

        acc_combo = ttk.Combobox(top, textvariable=self.account_var, state="readonly", width=15)
        acc_combo.pack(side="right", padx=(6, 0))
        acc_combo.bind("<<ComboboxSelected>>", self._on_top_account_changed)
        self.top_acc_combo = acc_combo
        ttk.Label(top, text="Player:", style="Muted.TLabel").pack(side="right", padx=(10, 4))

        prof_combo = ttk.Combobox(top, textvariable=self.profile_var, state="readonly", width=22)
        prof_combo.pack(side="right", padx=(6, 0))
        prof_combo.bind("<<ComboboxSelected>>", self._on_top_profile_changed)
        self.top_prof_combo = prof_combo
        ttk.Label(top, text="Profile:", style="Muted.TLabel").pack(side="right", padx=(0, 4))

        # Notebook tabs
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=12, pady=(2, 6))

        self.tab_profiles = ttk.Frame(self.notebook, padding=8)
        self.tab_mods = ttk.Frame(self.notebook, padding=8)
        self.tab_versions = ttk.Frame(self.notebook, padding=8)
        self.tab_accounts = ttk.Frame(self.notebook, padding=8)

        self.notebook.add(self.tab_profiles, text="Play & Profiles")
        self.notebook.add(self.tab_mods, text="Mods")
        self.notebook.add(self.tab_versions, text="Versions")
        self.notebook.add(self.tab_accounts, text="Accounts & Console")

        self._build_profiles_tab()
        self._build_mods_tab()
        self._build_versions_tab()
        self._build_accounts_console_tab()

        # Bottom launch bar
        bottom = ttk.Frame(self.root, padding=(12, 6, 12, 12))
        bottom.pack(side="bottom", fill="x", before=self.notebook)  # keep PLAY visible in small windows

        status_col = ttk.Frame(bottom)
        status_col.pack(side="left", fill="x", expand=True, padx=(0, 12))
        self.status_var = tk.StringVar(value="Ready.")
        ttk.Label(status_col, textvariable=self.status_var, style="Muted.TLabel").pack(anchor="w")
        self.progress_bar = ttk.Progressbar(status_col, mode="determinate", maximum=100)
        self.progress_bar.pack(fill="x", pady=(4, 0))

        self.play_btn = ttk.Button(bottom, text="PLAY", style="Play.TButton", command=self._on_play_clicked)
        self.play_btn.pack(side="right")

    def _build_profiles_tab(self) -> None:
        pane = ttk.PanedWindow(self.tab_profiles, orient="horizontal")
        pane.pack(fill="both", expand=True)

        # Left: profile list
        left = ttk.Frame(pane, style="Card.TFrame", padding=8)
        pane.add(left, weight=1)
        ttk.Label(left, text="Profiles", style="Card.TLabel", font=("TkDefaultFont", 10, "bold")).pack(anchor="w", pady=(0, 6))

        self.prof_listbox = tk.Listbox(
            left, bg=INPUT, fg=FG, selectbackground="#2e4b73", selectforeground=FG, borderwidth=0, highlightthickness=0, exportselection=False
        )
        self.prof_listbox.pack(fill="both", expand=True)
        self.prof_listbox.bind("<<ListboxSelect>>", self._on_profile_list_select)

        btn_row = ttk.Frame(left, style="Card.TFrame")
        btn_row.pack(fill="x", pady=(8, 0))
        ttk.Button(btn_row, text="+ New", command=self._new_profile).pack(side="left", expand=True, fill="x", padx=(0, 4))
        ttk.Button(btn_row, text="Delete", command=self._delete_profile).pack(side="left", expand=True, fill="x")

        # Right: profile settings
        right = ttk.Frame(pane, style="Card.TFrame", padding=12)
        pane.add(right, weight=2)
        right.columnconfigure(1, weight=1)

        self.ed_name = tk.StringVar()
        self.ed_mc_ver = tk.StringVar()
        self.ed_loader = tk.StringVar()
        self.ed_loader_ver = tk.StringVar()
        self.ed_ram = tk.IntVar(value=recommended_ram_mb(self.total_ram_mb))
        self.ed_res = tk.StringVar(value="854x480")
        self.ed_java = tk.StringVar()
        self.ed_jvm_args = tk.StringVar()
        self.ed_mesa = tk.BooleanVar(value=True)
        self.auto_close_var = tk.BooleanVar(value=self.cfg.auto_close)
        self.show_snapshots_var = tk.BooleanVar(value=self.cfg.show_snapshots)

        row = 0
        ttk.Label(right, text="Profile Name:", style="Card.TLabel").grid(row=row, column=0, sticky="w", pady=4)
        ttk.Entry(right, textvariable=self.ed_name).grid(row=row, column=1, columnspan=2, sticky="ew", pady=4, padx=(8, 0))

        row += 1
        ttk.Label(right, text="Minecraft Version:", style="Card.TLabel").grid(row=row, column=0, sticky="w", pady=4)
        self.mc_ver_combo = ttk.Combobox(right, textvariable=self.ed_mc_ver)
        self.mc_ver_combo.grid(row=row, column=1, sticky="ew", pady=4, padx=(8, 4))
        ttk.Checkbutton(
            right, text="Snapshots", variable=self.show_snapshots_var, command=self._refresh_mc_version_dropdown
        ).grid(row=row, column=2, sticky="w")

        row += 1
        ttk.Label(right, text="Modloader:", style="Card.TLabel").grid(row=row, column=0, sticky="w", pady=4)
        self.loader_combo = ttk.Combobox(
            right, textvariable=self.ed_loader, values=["vanilla", "fabric", "quilt", "neoforge", "forge", "custom"], state="readonly"
        )
        self.loader_combo.grid(row=row, column=1, sticky="ew", pady=4, padx=(8, 4))
        self.loader_combo.bind("<<ComboboxSelected>>", lambda _e: self._fetch_loader_versions_async())

        self.loader_ver_combo = ttk.Combobox(right, textvariable=self.ed_loader_ver, width=16)
        self.loader_ver_combo.grid(row=row, column=2, sticky="ew", pady=4)

        row += 1
        ttk.Label(right, text="Memory (-Xmx):", style="Card.TLabel").grid(row=row, column=0, sticky="w", pady=4)
        max_ram = max(1024, self.total_ram_mb)
        self.ram_scale = ttk.Scale(
            right, from_=512, to=max_ram, variable=self.ed_ram, command=self._on_ram_slide
        )
        self.ram_scale.grid(row=row, column=1, sticky="ew", pady=4, padx=(8, 4))
        self.ram_lbl = ttk.Label(right, text="2048 MB", style="Card.TLabel", width=10)
        self.ram_lbl.grid(row=row, column=2, sticky="w")

        row += 1
        ttk.Label(right, text="Window Size:", style="Card.TLabel").grid(row=row, column=0, sticky="w", pady=4)
        ttk.Combobox(
            right, textvariable=self.ed_res, values=["854x480", "1280x720", "1600x900", "1920x1080"]
        ).grid(row=row, column=1, columnspan=2, sticky="ew", pady=4, padx=(8, 0))

        row += 1
        ttk.Label(right, text="Java Binary:", style="Card.TLabel").grid(row=row, column=0, sticky="w", pady=4)
        javas = [j[0] for j in find_java_binaries()]
        ttk.Combobox(right, textvariable=self.ed_java, values=[""] + javas).grid(
            row=row, column=1, sticky="ew", pady=4, padx=(8, 4)
        )
        ttk.Button(right, text="Browse", command=self._browse_java).grid(row=row, column=2, sticky="ew", pady=4)

        row += 1
        ttk.Label(right, text="JVM Flags:", style="Card.TLabel").grid(row=row, column=0, sticky="w", pady=4)
        ttk.Entry(right, textvariable=self.ed_jvm_args).grid(row=row, column=1, columnspan=2, sticky="ew", pady=4, padx=(8, 0))

        row += 1
        ttk.Checkbutton(
            right,
            text="Raspberry Pi Mesa OpenGL 4.5 Override (recommended for Pi 4/5)",
            variable=self.ed_mesa,
        ).grid(row=row, column=0, columnspan=3, sticky="w", pady=(8, 4))

        row += 1
        ttk.Checkbutton(
            right,
            text="Auto-Close Launcher on Start",
            variable=self.auto_close_var,
        ).grid(row=row, column=0, columnspan=3, sticky="w", pady=(2, 4))

        row += 1
        save_row = ttk.Frame(right, style="Card.TFrame")
        save_row.grid(row=row, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        ttk.Button(save_row, text="Save Profile", command=self._save_current_profile).pack(side="left")
        self.prof_dir_lbl = ttk.Label(save_row, text="", style="CardMuted.TLabel")
        self.prof_dir_lbl.pack(side="right")

    def _build_mods_tab(self) -> None:
        pane = ttk.PanedWindow(self.tab_mods, orient="horizontal")
        pane.pack(fill="both", expand=True)

        # Left: Installed mods
        left = ttk.Frame(pane, style="Card.TFrame", padding=8)
        pane.add(left, weight=1)
        hdr = ttk.Frame(left, style="Card.TFrame")
        hdr.pack(fill="x", pady=(0, 6))
        ttk.Label(hdr, text="Installed Mods", style="Card.TLabel", font=("TkDefaultFont", 10, "bold")).pack(side="left")
        ttk.Button(hdr, text="Pi FPS Pack", command=self._install_pi_pack).pack(side="right")
        ttk.Button(hdr, text="Update All", command=self._update_mods_async).pack(side="right", padx=(0, 4))
        ttk.Button(hdr, text="Check Updates", command=self._check_mod_updates_async).pack(side="right", padx=(0, 4))

        self.installed_mods_tree = ttk.Treeview(left, columns=("state", "name", "size"), show="headings")
        self.installed_mods_tree.heading("state", text="State")
        self.installed_mods_tree.heading("name", text="Mod File")
        self.installed_mods_tree.heading("size", text="Size")
        self.installed_mods_tree.column("state", width=55, anchor="center")
        self.installed_mods_tree.column("name", width=210)
        self.installed_mods_tree.column("size", width=70, anchor="e")
        self.installed_mods_tree.pack(fill="both", expand=True)

        mbtns = ttk.Frame(left, style="Card.TFrame")
        mbtns.pack(fill="x", pady=(8, 0))
        ttk.Button(mbtns, text="Toggle ON/OFF", command=self._toggle_selected_mod).pack(side="left", padx=(0, 4))
        ttk.Button(mbtns, text="Add .jar", command=self._add_local_mod_dialog).pack(side="left", padx=(0, 4))
        ttk.Button(mbtns, text="Delete", style="Danger.TButton", command=self._delete_selected_mod).pack(side="right")

        # Right: Modrinth / CurseForge browser with pagination
        right = ttk.Frame(pane, style="Card.TFrame", padding=8)
        pane.add(right, weight=1)
        rhdr = ttk.Frame(right, style="Card.TFrame")
        rhdr.pack(fill="x", pady=(0, 6))
        ttk.Label(rhdr, text="Mod Browser", style="Card.TLabel", font=("TkDefaultFont", 10, "bold")).pack(side="left")
        self.mod_source_var = tk.StringVar(value="Modrinth")
        src_cb = ttk.Combobox(rhdr, textvariable=self.mod_source_var, values=["Modrinth", "CurseForge"], state="readonly", width=12)
        src_cb.pack(side="right")
        src_cb.bind("<<ComboboxSelected>>", lambda _e: self._search_mods_async(page=1))

        search_row = ttk.Frame(right, style="Card.TFrame")
        search_row.pack(fill="x", pady=(0, 6))
        self.mod_search_var = tk.StringVar()
        ent = ttk.Entry(search_row, textvariable=self.mod_search_var)
        ent.pack(side="left", fill="x", expand=True, padx=(0, 6))
        ent.bind("<Return>", lambda _e: self._search_mods_async(page=1))
        ttk.Button(search_row, text="Search", command=lambda: self._search_mods_async(page=1)).pack(side="right")

        self.modrinth_tree = ttk.Treeview(right, columns=("title", "downloads", "desc"), show="headings")
        self.modrinth_tree.heading("title", text="Mod")
        self.modrinth_tree.heading("downloads", text="Downloads")
        self.modrinth_tree.heading("desc", text="Summary")
        self.modrinth_tree.column("title", width=130)
        self.modrinth_tree.column("downloads", width=80, anchor="e")
        self.modrinth_tree.column("desc", width=190)
        self.modrinth_tree.pack(fill="both", expand=True)

        pag_row = ttk.Frame(right, style="Card.TFrame")
        pag_row.pack(fill="x", pady=(6, 0))
        self.mod_prev_btn = ttk.Button(pag_row, text="< Prev", state="disabled", command=lambda: self._search_mods_async(page=self.mod_search_page - 1))
        self.mod_prev_btn.pack(side="left")
        self.mod_page_lbl = ttk.Label(pag_row, text="Page 1 / 1", style="CardMuted.TLabel")
        self.mod_page_lbl.pack(side="left", expand=True)
        self.mod_next_btn = ttk.Button(pag_row, text="Next >", state="disabled", command=lambda: self._search_mods_async(page=self.mod_search_page + 1))
        self.mod_next_btn.pack(side="right")

        rbtns = ttk.Frame(right, style="Card.TFrame")
        rbtns.pack(fill="x", pady=(6, 0))
        ttk.Button(rbtns, text="Install Selected (+ Dependencies)", command=self._install_selected_modrinth).pack(
            side="left", fill="x", expand=True
        )

    def _build_versions_tab(self) -> None:
        pane = ttk.PanedWindow(self.tab_versions, orient="horizontal")
        pane.pack(fill="both", expand=True)

        # Left: installed versions
        left = ttk.Frame(pane, style="Card.TFrame", padding=8)
        pane.add(left, weight=1)
        ttk.Label(left, text="Installed Versions", style="Card.TLabel", font=("TkDefaultFont", 10, "bold")).pack(
            anchor="w", pady=(0, 6)
        )
        self.installed_vers_list = tk.Listbox(
            left, bg=INPUT, fg=FG, selectbackground="#2e4b73", selectforeground=FG, borderwidth=0, highlightthickness=0
        )
        self.installed_vers_list.pack(fill="both", expand=True)
        ttk.Button(left, text="Refresh Local", command=self._refresh_installed_versions).pack(fill="x", pady=(8, 0))

        # Right: available Mojang versions + quick installer
        right = ttk.Frame(pane, style="Card.TFrame", padding=8)
        pane.add(right, weight=2)
        top_r = ttk.Frame(right, style="Card.TFrame")
        top_r.pack(fill="x", pady=(0, 6))
        ttk.Label(top_r, text="Available Minecraft Versions", style="Card.TLabel", font=("TkDefaultFont", 10, "bold")).pack(
            side="left"
        )
        ttk.Button(top_r, text="Refresh Manifest", command=lambda: self._run_bg(self._task_load_manifest, True)).pack(
            side="right"
        )

        self.ver_filter_var = tk.StringVar()
        fent = ttk.Entry(right, textvariable=self.ver_filter_var)
        fent.pack(fill="x", pady=(0, 6))
        self.ver_filter_var.trace_add("write", lambda *_: self._populate_versions_tree())

        self.versions_tree = ttk.Treeview(right, columns=("id", "type", "date"), show="headings")
        self.versions_tree.heading("id", text="Version")
        self.versions_tree.heading("type", text="Type")
        self.versions_tree.heading("date", text="Released")
        self.versions_tree.column("id", width=120)
        self.versions_tree.column("type", width=90)
        self.versions_tree.column("date", width=160)
        self.versions_tree.pack(fill="both", expand=True)

        ibtn_row = ttk.Frame(right, style="Card.TFrame")
        ibtn_row.pack(fill="x", pady=(8, 0))
        ttk.Button(ibtn_row, text="Install Vanilla", command=lambda: self._install_selected_version("vanilla")).pack(
            side="left", expand=True, fill="x", padx=(0, 4)
        )
        ttk.Button(ibtn_row, text="Install Fabric", command=lambda: self._install_selected_version("fabric")).pack(
            side="left", expand=True, fill="x", padx=(0, 4)
        )
        ttk.Button(ibtn_row, text="Install Quilt", command=lambda: self._install_selected_version("quilt")).pack(
            side="left", expand=True, fill="x", padx=(0, 4)
        )
        ttk.Button(ibtn_row, text="Install NeoForge", command=lambda: self._install_selected_version("neoforge")).pack(
            side="left", expand=True, fill="x", padx=(0, 4)
        )
        ttk.Button(ibtn_row, text="Install Forge", command=lambda: self._install_selected_version("forge")).pack(
            side="left", expand=True, fill="x"
        )

    def _build_accounts_console_tab(self) -> None:
        pane = ttk.PanedWindow(self.tab_accounts, orient="vertical")
        pane.pack(fill="both", expand=True)

        # Top: offline accounts
        acc_card = ttk.Frame(pane, style="Card.TFrame", padding=8)
        pane.add(acc_card, weight=1)
        ttk.Label(
            acc_card,
            text="Offline Accounts (No Microsoft Login Required)",
            style="Card.TLabel",
            font=("TkDefaultFont", 10, "bold"),
        ).pack(anchor="w", pady=(0, 6))

        self.accounts_tree = ttk.Treeview(acc_card, columns=("active", "username", "uuid"), show="headings", height=5)
        self.accounts_tree.heading("active", text="Active")
        self.accounts_tree.heading("username", text="Username")
        self.accounts_tree.heading("uuid", text="Offline UUID (v3)")
        self.accounts_tree.column("active", width=60, anchor="center")
        self.accounts_tree.column("username", width=160)
        self.accounts_tree.column("uuid", width=290)
        self.accounts_tree.pack(fill="both", expand=True)

        ab = ttk.Frame(acc_card, style="Card.TFrame")
        ab.pack(fill="x", pady=(6, 0))
        ttk.Button(ab, text="+ Offline", command=self._add_account_dialog).pack(side="left", padx=(0, 4))
        ttk.Button(ab, text="+ Microsoft", command=self._browser_login).pack(side="left", padx=(0, 4))
        ttk.Button(ab, text="+ MS Token", command=self._add_msa_token_dialog).pack(side="left", padx=(0, 4))
        ttk.Button(ab, text="Import Prism", command=self._import_prism_accounts_tk).pack(side="left", padx=(0, 4))
        ttk.Button(ab, text="Set Active", command=self._activate_selected_account).pack(side="left", padx=(0, 4))
        ttk.Button(ab, text="Remove", style="Danger.TButton", command=self._remove_selected_account).pack(side="right")

        # Bottom: console log
        log_card = ttk.Frame(pane, style="Card.TFrame", padding=8)
        pane.add(log_card, weight=2)
        lhdr = ttk.Frame(log_card, style="Card.TFrame")
        lhdr.pack(fill="x", pady=(0, 4))
        ttk.Label(lhdr, text="Launcher & Game Console", style="Card.TLabel", font=("TkDefaultFont", 10, "bold")).pack(
            side="left"
        )
        ttk.Button(lhdr, text="Clear", command=lambda: self.console_text.delete("1.0", "end")).pack(side="right")

        self.console_text = tk.Text(
            log_card, bg="#0c0e13", fg="#d2dae6", insertbackground=FG, borderwidth=0, height=10, font=("Monospace", 9)
        )
        self.console_text.pack(fill="both", expand=True)

    # ---------- Helpers & UI sync ----------

    def _log(self, msg: str) -> None:
        self.ui_queue.put(("log", msg))

    def _set_progress(self, done: int, total: int, msg: str) -> None:
        self.ui_queue.put(("progress", done, total, msg))

    def _run_bg(self, fn, *args) -> None:
        threading.Thread(target=fn, args=args, daemon=True).start()

    def _drain_queue(self) -> None:
        try:
            while True:
                item = self.ui_queue.get_nowait()
                kind = item[0]
                if kind == "log":
                    self.console_text.insert("end", item[1] + "\n")
                    self.console_text.see("end")
                elif kind == "progress":
                    _, done, total, msg = item
                    self.status_var.set(msg)
                    pct = (done / total * 100.0) if total > 0 else 0.0
                    self.progress_bar["value"] = pct
                elif kind == "manifest":
                    self.manifest_versions = item[1]
                    self._refresh_mc_version_dropdown()
                    self._populate_versions_tree()
                    self.status_var.set(f"Loaded {len(self.manifest_versions)} Minecraft versions.")
                elif kind == "loader_versions":
                    mc_ver, loader, vers = item[1], item[2], item[3]
                    prof = self.cfg.active_profile()
                    if prof.mc_version == mc_ver and prof.loader == loader:
                        self.loader_ver_combo["values"] = [""] + vers
                elif kind == "modrinth_hits":
                    res: ModSearchResult = item[1]
                    self.modrinth_hits = res.hits
                    self.mod_search_page = res.page
                    self.mod_search_total_pages = res.total_pages
                    self.mod_search_total_hits = res.total_hits
                    self._populate_modrinth_tree()
                    self.status_var.set(f"Page {res.page}/{res.total_pages} ({res.total_hits:,} mods).")
                elif kind == "mods_changed":
                    self._refresh_installed_mods()
                elif kind == "versions_changed":
                    self._refresh_installed_versions()
                elif kind == "busy":
                    self.is_busy = item[1]
                    self.play_btn.configure(state="disabled" if self.is_busy else "normal")
                    if not self.is_busy and self.game_process is None:
                        self.play_btn.configure(text="PLAY")
                elif kind == "game_started":
                    self.game_process = item[1]
                    self.play_btn.configure(text="RUNNING...", state="disabled")
                    self.status_var.set("Minecraft is running!")
                elif kind == "game_exited":
                    rc = item[1]
                    self.game_process = None
                    self.is_busy = False
                    self.play_btn.configure(text="PLAY", state="normal")
                    self.progress_bar["value"] = 0
                    self.status_var.set(f"Minecraft exited with code {rc}.")
                elif kind == "error":
                    self.is_busy = False
                    self.play_btn.configure(text="PLAY", state="normal")
                    self.status_var.set(f"Error: {item[1]}")
                    messagebox.showerror("PiMC Launcher Error", item[1])
        except queue.Empty:
            pass
        self.root.after(80, self._drain_queue)

    def _refresh_all(self) -> None:
        self._refresh_profiles_ui()
        self._refresh_accounts_ui()
        self._refresh_installed_mods()
        self._refresh_installed_versions()

    def _refresh_profiles_ui(self) -> None:
        names = [p.name for p in self.cfg.profiles]
        self.top_prof_combo["values"] = names
        active = self.cfg.active_profile()
        self.profile_var.set(active.name)

        self.prof_listbox.delete(0, "end")
        active_idx = 0
        for i, p in enumerate(self.cfg.profiles):
            self.prof_listbox.insert("end", f"{p.name} ({p.mc_version} {p.loader})")
            if p.id == active.id:
                active_idx = i
        self.prof_listbox.selection_clear(0, "end")
        self.prof_listbox.selection_set(active_idx)
        self._load_profile_into_editor(active)

    def _load_profile_into_editor(self, p: Profile) -> None:
        self.ed_name.set(p.name)
        self.ed_mc_ver.set(p.mc_version)
        self.ed_loader.set(p.loader)
        self.ed_loader_ver.set(p.loader_version)
        self.ed_ram.set(p.ram_mb)
        self.ram_lbl.configure(text=f"{p.ram_mb} MB")
        self.ed_res.set(f"{p.width}x{p.height}")
        self.ed_java.set(p.java_path)
        self.ed_jvm_args.set(p.jvm_args)
        self.ed_mesa.set(p.mesa_gl_override)
        self.prof_dir_lbl.configure(text=f"Instance: instances/{p.id}")

    def _refresh_accounts_ui(self) -> None:
        self.top_acc_combo["values"] = self.cfg.accounts
        self.account_var.set(self.cfg.active_account)
        for row in self.accounts_tree.get_children():
            self.accounts_tree.delete(row)
        for u in self.cfg.accounts:
            mark = "✓" if u == self.cfg.active_account else ""
            acc = self.cfg.resolve_account(u)
            label = f"{u} [MSA]" if acc.is_microsoft else u
            self.accounts_tree.insert("", "end", iid=u, values=(mark, label, acc.uuid_str))

    def _refresh_mc_version_dropdown(self) -> None:
        show_snap = self.show_snapshots_var.get()
        self.cfg.show_snapshots = show_snap
        vals = [v.id for v in self.manifest_versions if show_snap or v.type == "release"]
        if vals:
            self.mc_ver_combo["values"] = vals
        self._populate_versions_tree()

    def _populate_versions_tree(self) -> None:
        for row in self.versions_tree.get_children():
            self.versions_tree.delete(row)
        filt = self.ver_filter_var.get().strip().lower()
        show_snap = self.show_snapshots_var.get()
        count = 0
        for v in self.manifest_versions:
            if not show_snap and v.type != "release":
                continue
            if filt and filt not in v.id.lower():
                continue
            self.versions_tree.insert("", "end", iid=v.id, values=(v.id, v.type, v.release_time[:10]))
            count += 1
            if count >= 250:
                break

    def _refresh_installed_versions(self) -> None:
        self.installed_vers_list.delete(0, "end")
        for v in list_installed_versions(self.paths):
            self.installed_vers_list.insert("end", v)

    def _refresh_installed_mods(self) -> None:
        for row in self.installed_mods_tree.get_children():
            self.installed_mods_tree.delete(row)
        mods_dir = self.paths.game_dir(self.cfg.active_profile()) / "mods"
        self.installed_mods_cache = list_installed_mods(mods_dir)
        for idx, m in enumerate(self.installed_mods_cache):
            state = "UPD" if m.path in self.mod_updates else ("ON" if m.enabled else "OFF")
            self.installed_mods_tree.insert("", "end", iid=str(idx), values=(state, m.filename, f"{m.size_bytes // 1024} KB"))
        if self.modrinth_hits:
            self._populate_modrinth_tree()

    def _populate_modrinth_tree(self) -> None:
        for row in self.modrinth_tree.get_children():
            self.modrinth_tree.delete(row)
        self.mod_page_lbl.configure(
            text=f"Page {self.mod_search_page} / {self.mod_search_total_pages} ({self.mod_search_total_hits:,})"
        )
        self.mod_prev_btn.configure(state="normal" if self.mod_search_page > 1 else "disabled")
        self.mod_next_btn.configure(state="normal" if self.mod_search_page < self.mod_search_total_pages else "disabled")
        mods_dir = self.paths.game_dir(self.cfg.active_profile()) / "mods"
        identifiers = get_installed_mod_identifiers(mods_dir)
        for idx, hit in enumerate(self.modrinth_hits):
            title = f"[Installed] {hit.title}" if is_mod_hit_installed(hit, mods_dir, identifiers=identifiers) else hit.title
            self.modrinth_tree.insert(
                "", "end", iid=str(idx), values=(title, f"{hit.downloads:,}", hit.description[:80])
            )

    # ---------- Event handlers ----------

    def _on_ram_slide(self, val: str) -> None:
        snapped = max(512, int(round(float(val) / 128.0) * 128))
        self.ed_ram.set(snapped)
        self.ram_lbl.configure(text=f"{snapped} MB")

    def _on_top_account_changed(self, _e) -> None:
        self.cfg.active_account = self.account_var.get()
        save_config(self.paths, self.cfg)
        self._refresh_accounts_ui()

    def _on_top_profile_changed(self, _e) -> None:
        name = self.profile_var.get()
        for p in self.cfg.profiles:
            if p.name == name:
                self.cfg.active_profile_id = p.id
                save_config(self.paths, self.cfg)
                self._refresh_profiles_ui()
                self._refresh_installed_mods()
                break

    def _on_profile_list_select(self, _e) -> None:
        sel = self.prof_listbox.curselection()
        if not sel:
            return
        prof = self.cfg.profiles[sel[0]]
        self.cfg.active_profile_id = prof.id
        save_config(self.paths, self.cfg)
        self.profile_var.set(prof.name)
        self._load_profile_into_editor(prof)
        self._refresh_installed_mods()

    def _save_current_profile(self) -> None:
        prof = self.cfg.active_profile()
        prof.name = self.ed_name.get().strip() or prof.name
        prof.mc_version = self.ed_mc_ver.get().strip() or prof.mc_version
        prof.loader = self.ed_loader.get().strip() or "vanilla"
        prof.loader_version = self.ed_loader_ver.get().strip()
        prof.ram_mb = max(512, int(self.ed_ram.get()))
        prof.java_path = self.ed_java.get().strip()
        prof.jvm_args = self.ed_jvm_args.get().strip()
        prof.mesa_gl_override = bool(self.ed_mesa.get())
        self.cfg.auto_close = bool(self.auto_close_var.get())
        m = re.match(r"^(\d+)\s*[xX]\s*(\d+)$", self.ed_res.get().strip())
        if m:
            prof.width, prof.height = int(m.group(1)), int(m.group(2))
        save_config(self.paths, self.cfg)
        self._refresh_profiles_ui()
        self.status_var.set(f"Saved profile '{prof.name}'.")

    def _new_profile(self) -> None:
        name = simpledialog.askstring("New Profile", "Profile name:", parent=self.root)
        if not name or not name.strip():
            return
        pid = unique_profile_id(self.paths, self.cfg, name.strip())
        mc_ver = self.ed_mc_ver.get().strip() or "1.21.4"
        prof = Profile(id=pid, name=name.strip(), mc_version=mc_ver, loader="fabric")
        self.cfg.profiles.append(prof)
        self.cfg.active_profile_id = prof.id
        save_config(self.paths, self.cfg)
        self._refresh_profiles_ui()
        self._refresh_installed_mods()

    def _delete_profile(self) -> None:
        if len(self.cfg.profiles) <= 1:
            messagebox.showinfo("PiMC Launcher", "At least one profile is required.")
            return
        prof = self.cfg.active_profile()
        if not messagebox.askyesno("Delete Profile", f"Remove profile '{prof.name}' from launcher?"):
            return
        self.cfg.profiles = [p for p in self.cfg.profiles if p.id != prof.id]
        self.cfg.active_profile_id = self.cfg.profiles[0].id
        save_config(self.paths, self.cfg)
        self._refresh_profiles_ui()
        self._refresh_installed_mods()

    def _browse_java(self) -> None:
        path = filedialog.askopenfilename(title="Select Java Executable")
        if path:
            self.ed_java.set(path)

    def _fetch_loader_versions_async(self) -> None:
        loader = self.ed_loader.get().strip()
        mc_ver = self.ed_mc_ver.get().strip()
        if loader not in SUPPORTED_MOD_LOADERS or not mc_ver:
            self.loader_ver_combo["values"] = []
            return

        def _work() -> None:
            try:
                vers = [str(v["version"]) for v in list_loader_versions(loader, mc_ver)]
                self.ui_queue.put(("loader_versions", mc_ver, loader, vers))
            except Exception:
                pass

        self._run_bg(_work)

    # ---------- Accounts ----------

    def _add_account_dialog(self) -> None:
        name = simpledialog.askstring(
            "Add Offline Account", "Enter Minecraft username (3-16 chars, letters/numbers/_):", parent=self.root
        )
        if not name:
            return
        try:
            acc = make_offline_account(name)
        except ValueError as exc:
            messagebox.showerror("Invalid Username", str(exc))
            return
        if acc.username not in self.cfg.accounts:
            self.cfg.accounts.append(acc.username)
        self.cfg.active_account = acc.username
        save_config(self.paths, self.cfg)
        self._refresh_accounts_ui()

    def _add_msa_token_dialog(self) -> None:
        tok = simpledialog.askstring(
            "Microsoft Token Login", "Paste Access Token (leave blank to use Refresh Token only):", show="*", parent=self.root
        )
        rt = simpledialog.askstring(
            "Microsoft Refresh Token", "Paste optional Refresh Token (keeps login alive):", show="*", parent=self.root
        )
        if not (tok or "").strip() and not (rt or "").strip():
            return
        try:
            acc = login_with_token(token=tok or "", refresh_token=rt or "")
        except Exception as exc:
            messagebox.showerror("Token Login Failed", str(exc))
            return
        self._signed_in(acc)

    def _browser_login(self) -> None:
        app_id = simpledialog.askstring(
            "Your Microsoft App ID",
            f"Application (client) ID of your own app at Microsoft.\nHow to get one: {APP_ID_HELP}",
            initialvalue=self.cfg.microsoft_app_id,
            parent=self.root,
        )
        if not app_id:
            return
        if not CLIENT_ID_RE.fullmatch(app_id.strip()):
            messagebox.showerror("Sign-in", "That is not an app ID.")
            return
        self.cfg.microsoft_app_id = app_id.strip()
        save_config(self.paths, self.cfg)
        result: list = []

        def _work() -> None:
            try:
                result.append(sign_in(self.cfg.microsoft_app_id, webbrowser.open))
            except Exception as exc:
                result.append(exc)

        def _look() -> None:
            if not result:
                self.root.after(300, _look)
            elif isinstance(result[0], Exception):
                if not isinstance(result[0], Cancelled):
                    messagebox.showerror("Sign-in", str(result[0]))
            else:
                self._signed_in(result[0])

        threading.Thread(target=_work, daemon=True).start()
        _look()

    def _signed_in(self, acc) -> None:
        if acc.username not in self.cfg.accounts:
            self.cfg.accounts.append(acc.username)
        self.cfg.msa_accounts[acc.username] = {
            "uuid": acc.uuid_str,
            "access_token": acc.access_token,
            "refresh_token": acc.refresh_token,
            "client_id": acc.client_id,
            "expires_at": acc.expires_at,
        }
        self.cfg.active_account = acc.username
        save_config(self.paths, self.cfg)
        self._refresh_accounts_ui()

    def _import_prism_accounts_tk(self) -> None:
        try:
            imported = import_prism_accounts(self.paths, self.cfg)
            self._refresh_accounts_ui()
            messagebox.showinfo("Prism Import", f"Imported {len(imported)} account(s) from Prism Launcher.")
        except Exception as exc:
            messagebox.showerror("Prism Import Error", str(exc))

    def _activate_selected_account(self) -> None:
        sel = self.accounts_tree.selection()
        if not sel:
            return
        self.cfg.active_account = sel[0]
        save_config(self.paths, self.cfg)
        self._refresh_accounts_ui()

    def _remove_selected_account(self) -> None:
        if len(self.cfg.accounts) <= 1:
            messagebox.showinfo("PiMC Launcher", "At least one offline account is required.")
            return
        sel = self.accounts_tree.selection()
        if not sel:
            return
        target = sel[0]
        self.cfg.accounts = [a for a in self.cfg.accounts if a != target]
        self.cfg.msa_accounts.pop(target, None)
        if self.cfg.active_account == target:
            self.cfg.active_account = self.cfg.accounts[0]
        save_config(self.paths, self.cfg)
        self._refresh_accounts_ui()

    # ---------- Mods ----------

    def _toggle_selected_mod(self) -> None:
        sel = self.installed_mods_tree.selection()
        if not sel:
            return
        mod = self.installed_mods_cache[int(sel[0])]
        toggle_mod(mod.path)
        self._refresh_installed_mods()

    def _delete_selected_mod(self) -> None:
        sel = self.installed_mods_tree.selection()
        if not sel:
            return
        mod = self.installed_mods_cache[int(sel[0])]
        if messagebox.askyesno("Delete Mod", f"Delete {mod.filename}?"):
            delete_mod(mod.path)
            self._refresh_installed_mods()

    def _add_local_mod_dialog(self) -> None:
        path = filedialog.askopenfilename(title="Select Mod .jar", filetypes=[("Java Archive", "*.jar")])
        if not path:
            return
        mods_dir = self.paths.game_dir(self.cfg.active_profile()) / "mods"
        try:
            add_local_mod(Path(path), mods_dir)
            self._refresh_installed_mods()
        except Exception as exc:
            messagebox.showerror("Error", str(exc))

    def _search_mods_async(self, page: int = 1) -> None:
        prof = self.cfg.active_profile()
        query = self.mod_search_var.get()
        page = max(1, page)
        use_cf = self.mod_source_var.get() == "CurseForge"
        src_name = "CurseForge" if use_cf else "Modrinth"
        self.status_var.set(f"Searching {src_name} (page {page})...")

        def _work() -> None:
            try:
                if use_cf:
                    res = search_curseforge_paged(query, prof.mc_version, prof.loader, page=page, page_size=20)
                else:
                    res = search_modrinth_paged(query, prof.mc_version, prof.loader, page=page, page_size=20)
                self.ui_queue.put(("modrinth_hits", res))
            except Exception as exc:
                self.ui_queue.put(("error", str(exc)))

        self._run_bg(_work)

    def _install_selected_modrinth(self) -> None:
        sel = self.modrinth_tree.selection()
        if not sel:
            return
        hit = self.modrinth_hits[int(sel[0])]
        prof = self.cfg.active_profile()
        if prof.loader not in SUPPORTED_MOD_LOADERS:
            messagebox.showwarning("Modloader Required", "Switch profile loader to Fabric, Quilt, or NeoForge to install mods.")
            return
        mods_dir = self.paths.game_dir(prof) / "mods"
        self.ui_queue.put(("busy", True))

        def _work() -> None:
            try:
                if hit.source == "curseforge":
                    files = install_curseforge_mod(
                        hit.project_id, mods_dir, prof.mc_version, prof.loader, resolve_deps=True, log=self._log
                    )
                else:
                    files = install_modrinth_mod(
                        hit.project_id, mods_dir, prof.mc_version, prof.loader, resolve_deps=True, log=self._log
                    )
                self._set_progress(1, 1, f"Installed {hit.title} ({len(files)} file(s)).")
                self.ui_queue.put(("mods_changed",))
            except Exception as exc:
                self.ui_queue.put(("error", str(exc)))
            finally:
                self.ui_queue.put(("busy", False))

        self._run_bg(_work)

    def _install_pi_pack(self) -> None:
        prof = self.cfg.active_profile()
        if prof.loader not in SUPPORTED_MOD_LOADERS:
            messagebox.showwarning("Modloader Required", "Pi FPS Pack requires Fabric, Quilt, or NeoForge loader.")
            return
        mods_dir = self.paths.game_dir(prof) / "mods"
        self.ui_queue.put(("busy", True))
        self.status_var.set("Installing Raspberry Pi FPS Optimization Pack...")

        def _work() -> None:
            try:
                files = install_pi_performance_pack(mods_dir, prof.mc_version, prof.loader, log=self._log)
                self._set_progress(1, 1, f"Pi FPS Pack ready ({len(files)} file(s)).")
                self.ui_queue.put(("mods_changed",))
            except Exception as exc:
                self.ui_queue.put(("error", str(exc)))
            finally:
                self.ui_queue.put(("busy", False))

        self._run_bg(_work)

    def _check_mod_updates_async(self) -> None:
        prof = self.cfg.active_profile()
        if prof.loader not in SUPPORTED_MOD_LOADERS:
            return
        mods_dir = self.paths.game_dir(prof) / "mods"
        self.status_var.set("Checking Modrinth for mod updates...")

        def _work() -> None:
            try:
                self.mod_updates = check_mod_updates(mods_dir, prof.mc_version, prof.loader)
                self._set_progress(1, 1, f"{len(self.mod_updates)} mod update(s) available.")
                self.ui_queue.put(("mods_changed",))
            except Exception as exc:
                self.ui_queue.put(("error", str(exc)))

        self._run_bg(_work)

    def _update_mods_async(self) -> None:
        prof = self.cfg.active_profile()
        if prof.loader not in SUPPORTED_MOD_LOADERS:
            return
        mods_dir = self.paths.game_dir(prof) / "mods"
        self.ui_queue.put(("busy", True))

        def _work() -> None:
            try:
                updated = update_all_mods(mods_dir, prof.mc_version, prof.loader, log=self._log)
                self.mod_updates.clear()
                self._set_progress(1, 1, f"Updated {len(updated)} mod(s).")
                self.ui_queue.put(("mods_changed",))
            except Exception as exc:
                self.ui_queue.put(("error", str(exc)))
            finally:
                self.ui_queue.put(("busy", False))

        self._run_bg(_work)

    # ---------- Versions & Launch ----------

    def _task_load_manifest(self, force: bool) -> None:
        try:
            vers = get_version_manifest(self.paths, force_refresh=force)
            self.ui_queue.put(("manifest", vers))
        except Exception as exc:
            self._log(f"Manifest fetch failed (offline?): {exc}")

    def _install_selected_version(self, loader: str) -> None:
        sel = self.versions_tree.selection()
        if not sel:
            messagebox.showinfo("Select Version", "Select a Minecraft version from the list first.")
            return
        mc_ver = sel[0]
        self.ui_queue.put(("busy", True))

        def _work() -> None:
            try:
                vid = mc_ver
                if loader in SUPPORTED_MOD_LOADERS:
                    self._set_progress(0, 1, f"Installing {loader} for {mc_ver}...")
                    vid = install_loader_version(self.paths, loader, mc_ver, log=self._log)
                install_and_prepare(self.paths, vid, on_progress=self._set_progress, log=self._log)
                self._set_progress(1, 1, f"Installed {vid}.")
                self.ui_queue.put(("versions_changed",))
            except Exception as exc:
                self.ui_queue.put(("error", str(exc)))
            finally:
                self.ui_queue.put(("busy", False))

        self._run_bg(_work)

    def _on_play_clicked(self) -> None:
        if self.is_busy or self.game_process is not None:
            return
        self._save_current_profile()
        prof = self.cfg.active_profile()
        acc = self.cfg.resolve_account()
        self.ui_queue.put(("busy", True))
        self.notebook.select(self.tab_accounts)
        self._log(f"--- Launching {prof.name} as {acc.username} (UUID {acc.uuid_str}) ---")

        def _work() -> None:
            try:
                nonlocal acc
                if acc.can_refresh and acc.is_expired():
                    acc = ensure_fresh_account(self.paths, self.cfg, username=acc.username, log=self._log)
                vid = prof.version_id
                if prof.loader in SUPPORTED_MOD_LOADERS:
                    if not prof.loader_version or not is_loader_installed(self.paths, vid):
                        self._set_progress(0, 1, f"Resolving {prof.loader} for {prof.mc_version}...")
                        vid = install_loader_version(self.paths, prof.loader, prof.mc_version, prof.loader_version, log=self._log)
                        extracted = extract_loader_version(prof.loader, prof.mc_version, vid)
                        if extracted:
                            prof.loader_version = extracted
                            save_config(self.paths, self.cfg)

                prepared = install_and_prepare(self.paths, vid, on_progress=self._set_progress, log=self._log)
                if self.cfg.auto_close:
                    after_game.run_hooks(self.paths, prof, "start", self._log)
                    game = launch_minecraft(self.paths, prof, acc, prepared, detach=True)
                    if after_game.wanted(self.paths, self.cfg, prof):
                        after_game.start_helper(launch_command(LAUNCHER_PY), game.pid, prof, time.time(), self.paths.root)
                    self.root.after(0, self.root.destroy)
                    return

                after_game.run_hooks(self.paths, prof, "start", self._log)
                began_at = time.time()
                proc = start_game(self.paths, prof, acc, prepared)
                self._log(f"Java: {proc.args[0]} | Main: {prepared.resolved_json.get('mainClass')}")
                self.ui_queue.put(("game_started", proc))
                if proc.stdout is not None:
                    for line in proc.stdout:
                        self._log(line.rstrip("\n"))
                rc = proc.wait()
                self.ui_queue.put(("game_exited", rc))
                if after_game.wanted(self.paths, self.cfg, prof):
                    after_game.start_helper(launch_command(LAUNCHER_PY), 0, prof, began_at, self.paths.root, rc)
            except Exception as exc:
                self.ui_queue.put(("error", str(exc)))

        self._run_bg(_work)


def launch_gui(data_dir: Optional[Path] = None, launch_profile: str = "") -> int:
    """Start the Tkinter GUI mainloop."""
    root = tk.Tk(className="dev.local.PiMcLauncher")
    app = PiMcLauncherApp(root, data_dir=data_dir)
    if any(p.id == launch_profile for p in app.cfg.profiles):
        app.cfg.active_profile_id = launch_profile
        app._refresh_profiles_ui()
        root.after(200, app._on_play_clicked)
    root.mainloop()
    return 0
