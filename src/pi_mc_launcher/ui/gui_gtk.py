"""Native Ubuntu/GNOME GTK4 + Libadwaita UI for PiMC Launcher."""

from __future__ import annotations

import shutil
import subprocess
import sys
import threading
import time
import urllib.error
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, GObject, Gtk, Pango  # noqa: E402

from ..core.accounts import (
    ensure_fresh_account,
    fetch_owned_capes,
    login_with_token,
    make_offline_account,
    offline_uuid,
    set_active_cape,
    upload_minecraft_skin,
)
from .. import __version__
from ..game import after_game, pi_client
from ..social import discord_status
from ..core import priority
from . import status_icon
from ..multimedia import webcam
from ..content import world_mods
from ..core.browser_login import APP_ID_HELP, CLIENT_ID_RE, Cancelled, sign_in
from ..core.bundle import child_env, launch_command
from ..core.config import (
    X86_WRAPPERS,
    LauncherConfig,
    LauncherPaths,
    Profile,
    detect_arch,
    detect_total_ram_mb,
    detect_x86_wrappers,
    find_java_binaries,
    find_x86_java_binaries,
    is_raspberry_pi,
    java_major_of,
    load_config,
    pick_best_java,
    required_java_for_mc,
    save_config,
    unique_profile_id,
    write_text_atomic,
)
from ..game.diagnostics import (
    ModScanReport,
    analyze_crash_text,
    auto_fix_mod_report,
    scan_mods_folder,
    tune_jvm_for_profile,
)
from ..content.extras import (
    PackFile,
    add_local_pack,
    backup_profile,
    backup_world,
    clear_cache,
    copy_instance_files,
    create_desktop_shortcut,
    delete_installed_version,
    export_mrpack,
    format_last_played,
    format_playtime,
    format_size,
    import_mrpack,
    import_world,
    install_modrinth_modpack,
    modpack_facts,
    install_modrinth_pack,
    install_native_java,
    install_x86_java,
    list_pack_files,
    list_screenshots,
    list_world_backups,
    list_worlds,
    storage_report,
    versions_in_use,
    search_modrinth_content_paged,
    toggle_pack_file,
)
from ..social.friends import launch_flags
from .friends_page import FriendsPage
from .music_button import MusicButton
from .notifications import KINDS, Notifier
from ..core.running import Doorbell, start_at_login, starts_at_login
from ..game.loading_art import STYLES, choose, chosen
from .loading_view import Painter, Picker
from .loading_window import LoadingWindow
from ..game.loaders import extract_loader_version, install_loader_version, is_loader_installed, list_loader_versions
from ..content.mods import (
    SUPPORTED_MOD_LOADERS,
    InstalledMod,
    ModSearchHit,
    ModSearchResult,
    ModUpdateInfo,
    add_local_mod,
    check_mod_updates,
    extract_mod_icon,
    fetch_remote_icon,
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
    update_mod,
)
from ..game.mojang import VersionEntry, get_version_manifest, install_and_prepare, list_installed_versions
from ..content.prism_import import (
    find_prism_dir,
    import_prism_accounts,
    import_prism_instance,
    list_prism_instances,
)
from ..content.mod_universe import ModUniverseWidget
from ..game.runner import launch_minecraft, start_game, supports_quick_play
from ..game.servers import SERVER_CATEGORIES, BrowserServer, ServerStatus, filter_browser_servers, ping_minecraft_server
from .skin3d import SkinViewer3D, fetch_player_textures
from ..core.system import ask_to_close, open_path
from ..core.updates import Update, UpdateCancelled, check_for_update, install_kind, install_update, restart_command
from .world3d import WorldPreview3D
from ..content.snapshots import (
    create_snapshot,
    disable_shared_assets,
    enable_shared_assets,
    is_shared_assets_enabled,
    list_snapshots,
    prune_auto_snapshots,
    restore_snapshot,
)

APP_ID = "dev.local.PiMcLauncher"
LONG_DOWNLOAD = 15  # seconds; after that the player may be doing something else
CONTENT_MODES = ("mod", "resourcepack", "shader", "modpack")
CONTENT_LABELS = {"mod": "mods", "resourcepack": "resource packs", "shader": "shader packs", "modpack": "modpacks"}
MAX_CONSOLE_LINES = 5000
LAUNCHER_PY = Path(__file__).resolve().parents[3] / "launcher.py"
LOADERS = ["vanilla", "fabric", "quilt", "neoforge", "forge", "custom"]
X86_WRAPPER_LABELS = [
    "Off (Native ARM64)",
    "Auto (Box64 / FEX-Emu)",
    "Box64 (x86_64 JVM)",
    "FEX-Emu (x86_64 JVM)",
]
RESOLUTIONS = ["854x480", "1280x720", "1600x900", "1920x1080"]
MOD_SORT_KEYS = ["relevance", "downloads", "updated", "newest"]
MOD_SORT_LABELS = ["Relevance", "Downloads", "Updated", "Newest"]
MOD_CAT_KEYS = ["all", "optimization", "technology", "magic", "worldgen", "utility", "library"]
MOD_CAT_LABELS = ["All Categories", "Optimization", "Technology", "Magic", "Worldgen", "Utility", "Library"]


def _esc(text: str) -> str:
    """Escape text safely for Libadwaita Pango markup labels."""
    return GLib.markup_escape_text(text or "")


def _set_image_from_file(img: Gtk.Image, path: str, size: int = 32) -> None:
    """Load PNG/WebP/JPEG/GIF into a Gtk.Image via GdkPixbuf so WebP icons render in GTK4."""
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, size, size, True)
        ok, buf = pb.save_to_bufferv("png", [], [])
        if ok and buf:
            tex = Gdk.Texture.new_from_bytes(GLib.Bytes.new(buf))
            img.set_from_paintable(tex)
            return
    except Exception:
        pass
    img.set_from_file(path)


def _icon_file() -> str:
    """The launcher's icon, if the desktop may not know it (AppImage, Windows)."""
    if sys.platform == "win32":
        file = LAUNCHER_PY.parent / "icon.ico"
        return str(file) if file.is_file() else ""
    theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
    if not theme.has_icon(APP_ID):
        return ""
    file = theme.lookup_icon(APP_ID, None, 64, 1, Gtk.TextDirection.NONE, Gtk.IconLookupFlags(0)).get_file()
    return (file.get_path() or "") if file else ""


class PiMcLauncherWindow(Adw.ApplicationWindow):
    """Main native Libadwaita launcher window."""

    def __init__(self, app: Adw.Application, data_dir: Optional[Path] = None, hidden: bool = False) -> None:
        super().__init__(application=app, title="PiMC Launcher")
        self.starts_hidden = hidden
        self.discord: Optional[discord_status.DiscordStatus] = None
        self.discord_since = time.time()
        self.game_place = discord_status.Place()
        self.left_alone = ""  # the version of a game that runs without the launcher's window
        self.left_alone_pid = 0
        self._told_hidden = hidden
        self.set_default_size(1100, 700)
        self.set_size_request(760, 480)

        self.paths = LauncherPaths(data_dir)
        self.cfg: LauncherConfig = load_config(self.paths)
        self.total_ram_mb = detect_total_ram_mb()
        self.os_name, self.arch, _ = detect_arch()

        self.manifest_versions: List[VersionEntry] = []
        self.mc_dropdown_values: List[str] = []
        self.loader_dropdown_values: List[str] = [""]
        self.java_options: List[Tuple[str, str]] = []  # (path, display_label)
        self.modrinth_hits: List[ModSearchHit] = []
        self.mod_search_page = 1
        self.mod_search_total_pages = 1
        self.mod_search_total_hits = 0
        self._browser_generation = 0
        self._skin_generation = 0
        self.content_mode = "mod"  # "mod" | "resourcepack" | "shader"
        self.installed_mods_cache: List[InstalledMod] = []
        self.installed_packs_cache: List[PackFile] = []
        self.mod_updates: dict[Path, ModUpdateInfo] = {}
        self.game_process: Optional[subprocess.Popen[str]] = None
        self.played: Optional[Profile] = None  # the profile of the running game
        self.visiting: Dict[str, str] = {}  # mods it only has this time, and their versions
        self.booster: Optional[priority.Booster] = None
        priority.put_back()  # in case it was killed while a game had Hyper Drive
        self.listener: Optional[world_mods.Listener] = None
        self._session_start_ts: float = 0.0
        self._last_run_logs: List[str] = []
        self._servers_generation = 0
        self._server_statuses: dict[str, ServerStatus] = {}
        self.is_busy = False
        self.notifier = Notifier(APP_ID, _icon_file())
        self.emote_window: Optional[Any] = None  # EmoteWindow
        self.status_icon = status_icon.make(APP_ID, _icon_file(), [("Open PiMC Launcher", self.come_back), ("Quit", lambda _token: self.quit_launcher())])
        self._updating_ui = False
        self._stop_requested = False
        self._loader_generation = 0
        self._loader_cache: dict[Tuple[str, str], List[str]] = {}
        self._search_generation = 0
        self._worlds_generation = 0
        self._log_queue: deque[str] = deque(maxlen=MAX_CONSOLE_LINES)
        self._log_scheduled = False
        self._progress_latest: Optional[Tuple[int, int, str]] = None
        self._progress_scheduled = False
        self._launcher_update: Optional[Update] = None

        self._build_ui()
        self._install_shortcuts()
        self.connect("close-request", self._on_close_request)
        self.stack.connect("notify::visible-child-name", self._on_tab_changed)
        self._apply_feature_toggles()
        self._refresh_all()
        self._run_bg(self._task_load_manifest, False)
        self._check_mod_updates_async(silent=True)
        self._refresh_servers_async()
        if self.cfg.check_updates:
            self._check_launcher_update(silent=True)

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        self.toast_overlay = Adw.ToastOverlay()
        self.set_content(self.toast_overlay)

        toolbar_view = Adw.ToolbarView()
        self.toast_overlay.set_child(toolbar_view)

        # HeaderBar with ViewSwitcher
        header = Adw.HeaderBar()
        toolbar_view.add_top_bar(header)

        self.update_banner = Adw.Banner(button_label="Update…")
        self.update_banner.connect("button-clicked", lambda _b: self._open_update_dialog())
        toolbar_view.add_top_bar(self.update_banner)

        self.stack = Adw.ViewStack()
        toolbar_view.set_content(self.stack)

        switcher = Adw.ViewSwitcher(stack=self.stack, policy=Adw.ViewSwitcherPolicy.NARROW)
        header.set_title_widget(switcher)

        # Left header: quick Profile dropdown
        self.top_prof_model = Gtk.StringList()
        self.top_prof_dd = Gtk.DropDown(model=self.top_prof_model, tooltip_text="Active Profile")
        self.top_prof_dd.connect("notify::selected", self._on_top_profile_changed)
        header.pack_start(self.top_prof_dd)

        # Right header: Settings button + quick Player dropdown
        settings_btn = Gtk.Button(
            icon_name="emblem-system-symbolic",
            tooltip_text="Launcher Settings & Feature Toggles",
        )
        settings_btn.connect("clicked", lambda _b: self._open_settings_dialog())
        header.pack_end(settings_btn)

        self.top_acc_model = Gtk.StringList()
        self.top_acc_dd = Gtk.DropDown(model=self.top_acc_model, tooltip_text="Active Player")
        self.top_acc_dd.connect("notify::selected", self._on_top_account_changed)
        header.pack_end(self.top_acc_dd)
        self.music = MusicButton()
        header.pack_end(self.music)

        # Pages
        page_play = self._build_play_page()
        page_mods = self._build_mods_page()
        page_servers = self._build_servers_page()
        page_versions = self._build_versions_page()
        page_accounts = self._build_accounts_console_page()
        page_worlds = self._build_worlds_page()
        self.friends_page = FriendsPage(self)

        self.stack.add_titled_with_icon(page_play, "play", "Play", "media-playback-start-symbolic")
        self.mods_stack_page = self.stack.add_titled_with_icon(
            page_mods, "mods", "Mods", "application-x-addon-symbolic"
        )
        self.stack.add_titled_with_icon(page_worlds, "worlds", "Worlds", "applications-games-symbolic")
        self.stack.add_titled_with_icon(page_servers, "servers", "Servers", "network-server-symbolic")
        self.friends_page.tab = self.stack.add_titled_with_icon(
            self.friends_page, "friends", "Friends", "system-users-symbolic"
        )
        self.stack.add_titled_with_icon(page_versions, "versions", "Versions", "system-software-install-symbolic")
        self.stack.add_titled_with_icon(page_accounts, "accounts", "Accounts", "avatar-default-symbolic")

        # Bottom action bar
        bottom_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        bottom_box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        bar.set_margin_top(10)
        bar.set_margin_bottom(10)
        bar.set_margin_start(16)
        bar.set_margin_end(16)

        hw_tag = "Raspberry Pi" if is_raspberry_pi() else self.os_name.capitalize()
        ram_gb = round(self.total_ram_mb / 1024, 1)
        status_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        self.status_lbl = Gtk.Label(
            label=f"Ready • {hw_tag} ({self.arch}) • {ram_gb} GB RAM",
            xalign=0.0,
            ellipsize=Pango.EllipsizeMode.END,
        )
        self.status_lbl.add_css_class("dim-label")
        self.status_lbl.add_css_class("caption")
        status_col.append(self.status_lbl)

        self.progress_bar = Gtk.ProgressBar()
        self.progress_bar.set_fraction(0.0)
        status_col.append(self.progress_bar)
        bar.append(status_col)

        self.stop_btn = Gtk.Button(label="Stop")
        self.stop_btn.add_css_class("destructive-action")
        self.stop_btn.add_css_class("pill")
        self.stop_btn.set_visible(False)
        self.stop_btn.connect("clicked", lambda _b: self._kill_game())
        bar.append(self.stop_btn)

        self.play_btn = Gtk.Button(label="Play", tooltip_text="Start Minecraft (Ctrl+Enter)")
        self.play_btn.add_css_class("suggested-action")
        self.play_btn.add_css_class("pill")
        self.play_btn.set_size_request(130, 38)
        self.play_btn.connect("clicked", lambda _b: self._on_play_clicked())
        bar.append(self.play_btn)

        bottom_box.append(bar)
        toolbar_view.add_bottom_bar(bottom_box)

    def _build_play_page(self) -> Gtk.Widget:
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, wide_handle=True)
        paned.set_shrink_start_child(False)
        paned.set_shrink_end_child(False)
        paned.set_position(275)

        # Left sidebar: Profiles list
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        left.set_size_request(240, -1)
        left.set_margin_top(14)
        left.set_margin_bottom(14)
        left.set_margin_start(14)
        left.set_margin_end(10)

        lbl = Gtk.Label(label="Profiles", xalign=0.0)
        lbl.add_css_class("heading")
        left.append(lbl)

        sw = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.prof_listbox = Gtk.ListBox()
        self.prof_listbox.add_css_class("boxed-list")
        self.prof_listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.prof_listbox.connect("row-selected", self._on_profile_row_selected)
        sw.set_child(self.prof_listbox)
        left.append(sw)

        pbtns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        new_btn = Gtk.Button(label="New", hexpand=True, tooltip_text="Create new profile")
        new_btn.add_css_class("suggested-action")
        new_btn.connect("clicked", lambda _b: self._new_profile_dialog())
        dup_btn = Gtk.Button(icon_name="edit-copy-symbolic", tooltip_text="Duplicate active profile")
        dup_btn.connect("clicked", lambda _b: self._duplicate_profile())
        del_btn = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text="Delete active profile")
        del_btn.add_css_class("destructive-action")
        del_btn.connect("clicked", lambda _b: self._delete_profile())
        pbtns.append(new_btn)
        pbtns.append(dup_btn)
        pbtns.append(del_btn)
        left.append(pbtns)

        imp_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        imp_prism_btn = Gtk.Button(label="Prism…", hexpand=True)
        imp_prism_btn.set_tooltip_text("Import a Prism Launcher instance (version, loader, mods, saves, config)")
        imp_prism_btn.connect("clicked", lambda _b: self._import_prism_instance_dialog())
        imp_mrpack_btn = Gtk.Button(label=".mrpack…", hexpand=True)
        imp_mrpack_btn.set_tooltip_text("Import a Modrinth .mrpack modpack into a new profile")
        imp_mrpack_btn.connect("clicked", lambda _b: self._import_mrpack_dialog())
        imp_row.append(imp_prism_btn)
        imp_row.append(imp_mrpack_btn)
        left.append(imp_row)

        paned.set_start_child(left)

        # Right: PreferencesPage for selected profile
        prefs = Adw.PreferencesPage()

        grp_ver = Adw.PreferencesGroup(title=_esc("Profile & Version"))
        self.ed_name_row = Adw.EntryRow(title="Profile Name")
        grp_ver.add(self.ed_name_row)

        self.mc_ver_model = Gtk.StringList()
        self.ed_mc_ver_row = Adw.ComboRow(title="Minecraft Version", model=self.mc_ver_model, enable_search=True)
        self.ed_mc_ver_row.connect("notify::selected", lambda _r, _p: self._fetch_loader_versions_async())
        grp_ver.add(self.ed_mc_ver_row)

        self.show_snap_row = Adw.SwitchRow(title=_esc("Show Snapshots & Pre-releases"))
        self.show_snap_row.set_active(self.cfg.show_snapshots)
        self.show_snap_row.connect("notify::active", lambda _r, _p: self._refresh_mc_version_dropdown())
        grp_ver.add(self.show_snap_row)

        self.loader_model = Gtk.StringList.new(LOADERS)
        self.ed_loader_row = Adw.ComboRow(title="Modloader", model=self.loader_model)
        self.ed_loader_row.connect("notify::selected", lambda _r, _p: self._fetch_loader_versions_async())
        grp_ver.add(self.ed_loader_row)

        self.loader_ver_model = Gtk.StringList.new(["Latest Stable"])
        self.ed_loader_ver_row = Adw.ComboRow(title="Loader Version", model=self.loader_ver_model)
        grp_ver.add(self.ed_loader_ver_row)

        self.ed_client_row = Adw.SwitchRow(title="Pi Client")
        grp_ver.add(self.ed_client_row)
        self.emotes_row = Adw.ActionRow(title="Emotes", subtitle="See yours move, change them frame by frame, and add new ones to Pi Client")
        emotes_btn = Gtk.Button(label="Open", valign=Gtk.Align.CENTER)
        emotes_btn.connect("clicked", lambda _b: self._open_emotes())
        self.emotes_row.add_suffix(emotes_btn)
        self.emotes_row.set_activatable_widget(emotes_btn)
        grp_ver.add(self.emotes_row)
        for row in (self.ed_loader_row, self.ed_mc_ver_row):
            row.connect("notify::selected", lambda _r, _p: self._refresh_client_row())

        prefs.add(grp_ver)

        grp_perf = Adw.PreferencesGroup(title=_esc("Performance & Java"))

        max_ram = max(1024, self.total_ram_mb)
        adj = Gtk.Adjustment(value=2048, lower=512, upper=max_ram, step_increment=128, page_increment=512)
        self.ed_ram_row = Adw.SpinRow(title="Memory Allocation (-Xmx MB)", adjustment=adj, climb_rate=128)
        grp_perf.add(self.ed_ram_row)

        self.resolutions = list(RESOLUTIONS)
        self.res_model = Gtk.StringList.new(self.resolutions)
        self.ed_res_row = Adw.ComboRow(title="Window Size", model=self.res_model)
        grp_perf.add(self.ed_res_row)

        self.ed_fullscreen_row = Adw.SwitchRow(title="Start in Fullscreen")
        grp_perf.add(self.ed_fullscreen_row)

        self._rebuild_java_options()
        self.java_model = Gtk.StringList.new([lbl for _, lbl in self.java_options])
        self.ed_java_row = Adw.ComboRow(title="Java Runtime", model=self.java_model)
        inst_java_btn = Gtk.Button(label="Install Java…", valign=Gtk.Align.CENTER)
        inst_java_btn.set_tooltip_text("Download another Java version. No admin password needed.")
        inst_java_btn.connect("clicked", lambda _b: self._install_native_java_dialog())
        self.ed_java_row.add_suffix(inst_java_btn)
        grp_perf.add(self.ed_java_row)

        self.ed_jvm_row = Adw.EntryRow(title="Extra JVM Flags")
        grp_perf.add(self.ed_jvm_row)

        tune_row = Adw.ActionRow(
            title=_esc("Dynamic RAM & JVM Flag Tuner"),
            subtitle=_esc("Analyze hardware RAM, Java version & mod count to apply optimal GC flags"),
        )
        tune_btn = Gtk.Button(label="Auto-Tune", valign=Gtk.Align.CENTER)
        tune_btn.add_css_class("suggested-action")
        tune_btn.connect("clicked", lambda _b: self._auto_tune_jvm_action())
        tune_row.add_suffix(tune_btn)
        grp_perf.add(tune_row)

        self.ed_priority_row = Adw.ComboRow(title="System Priority", model=Gtk.StringList.new(list(priority.names())))
        self.ed_priority_row.connect("notify::selected", lambda *_a: self._on_priority_changed())
        grp_perf.add(self.ed_priority_row)
        self.ed_gamemode_row = Adw.SwitchRow(
            title="GameMode",
            subtitle=_esc("Ask GameMode to run the processor at full speed while you play. Uses more power"),
            visible=priority.has_gamemode(),
        )
        grp_perf.add(self.ed_gamemode_row)

        self.ed_gpu_row = Adw.SwitchRow(
            title="Fast Graphics Chip",
            subtitle=_esc("For laptops with two graphics chips: Windows gives Minecraft the faster one. Uses more battery"),
            visible=sys.platform == "win32",
        )
        grp_perf.add(self.ed_gpu_row)

        self.ed_mesa_row = Adw.SwitchRow(
            title="Mesa OpenGL 4.5 Override",
            subtitle=_esc("Recommended on Raspberry Pi 4/5 for modern Minecraft & Sodium"),
            visible=self.os_name == "linux",
        )
        grp_perf.add(self.ed_mesa_row)

        detected_w = detect_x86_wrappers()
        found_names = [k.upper() for k, v in detected_w.items() if v]
        w_sub = (
            f"Detected: {', '.join(found_names)} • Run x86_64 JVM for x86-only native mods"
            if found_names
            else "No Box64/FEX-Emu detected • Install box64 or FEX-Emu for x86-only mods"
        )
        self.x86_wrapper_model = Gtk.StringList.new(X86_WRAPPER_LABELS)
        self.ed_x86_wrapper_row = Adw.ComboRow(
            title=_esc("Box64 / FEX-Emu Wrapper"),
            subtitle=_esc(w_sub),
            model=self.x86_wrapper_model,
            visible=self.arch.startswith("arm"),
        )
        inst_x86_btn = Gtk.Button(label="Install x86 Java…", valign=Gtk.Align.CENTER)
        inst_x86_btn.set_tooltip_text("Download & install Eclipse Temurin Linux x86_64 JRE for Box64 / FEX-Emu")
        inst_x86_btn.connect("clicked", lambda _b: self._install_x86_java_dialog())
        self.ed_x86_wrapper_row.add_suffix(inst_x86_btn)
        grp_perf.add(self.ed_x86_wrapper_row)

        adv_row = Adw.ExpanderRow(title="Advanced", subtitle=_esc("Wrapper command and environment variables"))
        self.ed_wrapper_row = Adw.EntryRow(title="Wrapper Command (e.g. gamemoderun, mangohud)")
        adv_row.add_row(self.ed_wrapper_row)
        self.ed_env_row = Adw.EntryRow(title="Environment Variables (NAME=value NAME2=value)")
        adv_row.add_row(self.ed_env_row)
        grp_perf.add(adv_row)

        self.auto_close_row = Adw.SwitchRow(
            title="Auto-Close Launcher on Start",
            subtitle="Automatically close the launcher once Minecraft starts",
        )
        self.auto_close_row.set_active(self.cfg.auto_close)
        self.auto_close_row.connect("notify::active", self._on_auto_close_toggled)
        grp_perf.add(self.auto_close_row)

        self.loading_row = Adw.SwitchRow(title="Loading Window", subtitle="Shows what Minecraft does until its own window opens")
        self.loading_row.set_active(self.cfg.loading_window)
        self.loading_row.connect("notify::active", self._on_loading_toggled)
        grp_perf.add(self.loading_row)

        save_row = Adw.ActionRow(title="Instance Directory", subtitle="instances/default")
        open_inst_btn = Gtk.Button(icon_name="folder-open-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Open instance folder")
        open_inst_btn.connect("clicked", lambda _b: self._open_instance_subdir(""))
        save_row.add_suffix(open_inst_btn)
        save_btn = Gtk.Button(label="Save Profile", valign=Gtk.Align.CENTER)
        save_btn.add_css_class("suggested-action")
        save_btn.connect("clicked", lambda _b: self._save_current_profile(show_toast=True))
        save_row.add_suffix(save_btn)
        self.instance_info_row = save_row
        grp_perf.add(save_row)

        prefs.add(grp_perf)

        grp_folders = Adw.PreferencesGroup(title=_esc("Quick Folders & Backups"))
        qrow = Adw.ActionRow(
            title="Instance Subfolders",
            subtitle="Open resource packs, shaders, screenshots, or crash reports",
        )
        qbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, valign=Gtk.Align.CENTER)
        for lbl_txt, sub in (
            ("Resources", "resourcepacks"),
            ("Shaders", "shaderpacks"),
            ("Screenshots", "screenshots"),
            ("Crashes", "crash-reports"),
        ):
            b = Gtk.Button(label=lbl_txt)
            b.connect("clicked", lambda _b, s=sub: self._open_instance_subdir(s))
            qbox.append(b)
        qrow.add_suffix(qbox)
        grp_folders.add(qrow)

        self.shared_assets_row = Adw.SwitchRow(
            title="Cross-Instance Shared Assets",
            subtitle=_esc("Symlink resource packs, shaders, options.txt & servers.dat across profiles"),
        )
        self.shared_assets_row.connect("notify::active", self._on_shared_assets_toggled)
        grp_folders.add(self.shared_assets_row)

        srow = Adw.ActionRow(
            title="Instant Snapshot Backups",
            subtitle=_esc("Deduplicated snapshots of saves & configs (auto-saved before mod updates/launch)"),
        )
        sbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, valign=Gtk.Align.CENTER)
        b_snap = Gtk.Button(label="Snapshot")
        b_snap.connect("clicked", lambda _b: self._create_snapshot_action())
        b_roll = Gtk.Button(label="Rollback…")
        b_roll.connect("clicked", lambda _b: self._rollback_snapshot_dialog())
        sbox.append(b_snap)
        sbox.append(b_roll)
        srow.add_suffix(sbox)
        grp_folders.add(srow)

        brow = Adw.ActionRow(
            title="Full .zip Backups",
            subtitle="Export profile mods/config or back up a Minecraft world save to .zip",
        )
        bbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, valign=Gtk.Align.CENTER)
        b_prof = Gtk.Button(label="Backup Profile")
        b_prof.connect("clicked", lambda _b: self._backup_profile_action())
        b_world = Gtk.Button(label="Backup World…")
        b_world.connect("clicked", lambda _b: self._backup_world_dialog())
        bbox.append(b_prof)
        bbox.append(b_world)
        brow.add_suffix(bbox)
        grp_folders.add(brow)

        trow = Adw.ActionRow(
            title="Profile Tools",
            subtitle="Share as a modpack, add to the app menu, or re-check every game file",
        )
        tbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, valign=Gtk.Align.CENTER)
        for lbl_txt, handler in (
            ("Export .mrpack…", self._export_mrpack_dialog),
            ("Add Shortcut", self._create_shortcut_action),
            ("Repair", self._repair_action),
        ):
            b = Gtk.Button(label=lbl_txt)
            b.connect("clicked", lambda _b, h=handler: h())
            tbox.append(b)
        trow.add_suffix(tbox)
        grp_folders.add(trow)
        prefs.add(grp_folders)

        self.world_preview_group = Adw.PreferencesGroup(title="3D World Preview")
        self.world_preview = WorldPreview3D()
        self.world_preview_group.add(self.world_preview)
        prefs.add(self.world_preview_group)

        paned.set_end_child(prefs)
        return paned

    def _build_mods_page(self) -> Gtk.Widget:
        self.mods_view_stack = Gtk.Stack()
        self.mods_view_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)

        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, wide_handle=True)
        paned.set_shrink_start_child(False)
        paned.set_shrink_end_child(False)
        paned.set_position(480)

        # Left: Installed Mods
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        left.set_size_request(380, -1)
        left.set_margin_top(14)
        left.set_margin_bottom(14)
        left.set_margin_start(14)
        left.set_margin_end(10)

        lhdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.content_mode_model = Gtk.StringList.new(["Mods", "Resource Packs", "Shader Packs", "Modpacks"])
        self.content_mode_dd = Gtk.DropDown(model=self.content_mode_model, tooltip_text="Content Type")
        self.content_mode_dd.connect("notify::selected", self._on_content_mode_changed)
        lhdr.append(self.content_mode_dd)

        spacer = Gtk.Box(hexpand=True)
        lhdr.append(spacer)

        self.universe_btn = Gtk.Button(label="Universe", tooltip_text="Open interactive Mod Universe galaxy view")
        self.universe_btn.connect("clicked", lambda _b: self._open_mod_universe())
        lhdr.append(self.universe_btn)

        self.check_updates_btn = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Check for mod updates")
        self.check_updates_btn.connect("clicked", lambda _b: self._check_mod_updates_async(silent=False))
        lhdr.append(self.check_updates_btn)

        self.update_all_btn = Gtk.Button(label="Update All")
        self.update_all_btn.add_css_class("suggested-action")
        self.update_all_btn.set_sensitive(False)
        self.update_all_btn.connect("clicked", lambda _b: self._update_all_mods_async())
        lhdr.append(self.update_all_btn)
        left.append(lhdr)

        self.installed_filter_entry = Gtk.SearchEntry(placeholder_text="Filter installed…")
        self.installed_filter_entry.connect(
            "search-changed", lambda _e: self.installed_mods_listbox.invalidate_filter()
        )
        left.append(self.installed_filter_entry)

        sw_l = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.installed_mods_listbox = Gtk.ListBox()
        self.installed_mods_listbox.set_filter_func(self._installed_row_matches)
        self.installed_mods_listbox.add_css_class("boxed-list")
        self.installed_mods_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        sw_l.set_child(self.installed_mods_listbox)
        left.append(sw_l)

        lbtns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        add_jar_btn = Gtk.Button(label="Add File…", tooltip_text="Add a local .jar, pack .zip or .mrpack file")
        add_jar_btn.connect("clicked", lambda _b: self._add_local_mod_dialog())
        open_dir_btn = Gtk.Button(icon_name="folder-open-symbolic", tooltip_text="Open Mods Folder")
        open_dir_btn.connect("clicked", lambda _b: self._open_mods_folder())
        self.scan_mods_btn = Gtk.Button(label="Scan & Fix")
        self.scan_mods_btn.set_tooltip_text("Scan for duplicate mods, missing dependencies, and MC version mismatches")
        self.scan_mods_btn.connect("clicked", lambda _b: self._scan_mods_action())
        self.pi_pack_btn = Gtk.Button(label="Pi FPS Pack")
        self.pi_pack_btn.set_tooltip_text("Install Sodium, Lithium, FerriteCore, ImmediatelyFast, EntityCulling & Mod Menu")
        self.pi_pack_btn.connect("clicked", lambda _b: self._install_pi_pack())
        lbtns.append(add_jar_btn)
        lbtns.append(open_dir_btn)
        lbtns.append(Gtk.Box(hexpand=True))
        lbtns.append(self.scan_mods_btn)
        lbtns.append(self.pi_pack_btn)
        left.append(lbtns)

        paned.set_start_child(left)

        # Right: Modrinth / CurseForge Browser with pagination
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        right.set_margin_top(14)
        right.set_margin_bottom(14)
        right.set_margin_start(10)
        right.set_margin_end(14)

        rhdr_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        rhdr = Gtk.Label(label="Browser", xalign=0.0, hexpand=True)
        rhdr.add_css_class("heading")
        rhdr_box.append(rhdr)

        self.mod_source_model = Gtk.StringList.new(["Modrinth", "CurseForge"])
        self.mod_source_dd = Gtk.DropDown(model=self.mod_source_model, tooltip_text="Mod Source")
        self.mod_source_dd.connect("notify::selected", lambda _d, _p: self._search_mods_async(page=1))
        rhdr_box.append(self.mod_source_dd)
        right.append(rhdr_box)

        srow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.mod_search_entry = Gtk.SearchEntry(placeholder_text="Search mods (e.g. sodium, iris, jei)…", hexpand=True)
        self.mod_search_entry.connect("activate", lambda _e: self._search_mods_async(page=1))
        sbtn = Gtk.Button(label="Search")
        sbtn.add_css_class("suggested-action")
        sbtn.connect("clicked", lambda _b: self._search_mods_async(page=1))
        srow.append(self.mod_search_entry)
        srow.append(sbtn)
        right.append(srow)

        frow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.mod_sort_model = Gtk.StringList.new(MOD_SORT_LABELS)
        self.mod_sort_dd = Gtk.DropDown(model=self.mod_sort_model, tooltip_text="Sort order", hexpand=True)
        self.mod_sort_dd.connect("notify::selected", lambda _d, _p: self._search_mods_async(page=1))
        self.mod_cat_model = Gtk.StringList.new(MOD_CAT_LABELS)
        self.mod_cat_dd = Gtk.DropDown(model=self.mod_cat_model, tooltip_text="Modrinth category filter", hexpand=True)
        self.mod_cat_dd.connect("notify::selected", lambda _d, _p: self._search_mods_async(page=1))
        frow.append(self.mod_sort_dd)
        frow.append(self.mod_cat_dd)
        right.append(frow)

        sw_r = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.modrinth_listbox = Gtk.ListBox()
        self.modrinth_listbox.add_css_class("boxed-list")
        self.modrinth_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        sw_r.set_child(self.modrinth_listbox)
        right.append(sw_r)

        # Pagination bar
        pag_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.mod_prev_btn = Gtk.Button(icon_name="go-previous-symbolic", label="Prev")
        self.mod_prev_btn.set_sensitive(False)
        self.mod_prev_btn.connect("clicked", lambda _b: self._search_mods_async(page=self.mod_search_page - 1))

        self.mod_page_lbl = Gtk.Label(label="Page 1 / 1", hexpand=True)
        self.mod_page_lbl.add_css_class("dim-label")
        self.mod_page_lbl.add_css_class("caption")

        self.mod_next_btn = Gtk.Button(icon_name="go-next-symbolic", label="Next")
        self.mod_next_btn.set_sensitive(False)
        self.mod_next_btn.connect("clicked", lambda _b: self._search_mods_async(page=self.mod_search_page + 1))

        pag_box.append(self.mod_prev_btn)
        pag_box.append(self.mod_page_lbl)
        pag_box.append(self.mod_next_btn)
        right.append(pag_box)

        paned.set_end_child(right)
        self.mods_view_stack.add_named(paned, "list")

        # Mod Universe Galaxy View
        uni_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        uni_wrap.set_margin_top(14)
        uni_wrap.set_margin_bottom(14)
        uni_wrap.set_margin_start(14)
        uni_wrap.set_margin_end(14)
        uni_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        back_btn = Gtk.Button(icon_name="go-previous-symbolic", label="Back to Mod List")
        back_btn.connect("clicked", lambda _b: self.mods_view_stack.set_visible_child_name("list"))
        uni_top.append(back_btn)
        uni_wrap.append(uni_top)
        self.mod_universe = ModUniverseWidget(on_mod_toggled=self._refresh_installed_mods)
        uni_wrap.append(self.mod_universe)
        self.mods_view_stack.add_named(uni_wrap, "universe")
        self.mods_view_stack.set_visible_child_name("list")
        return self.mods_view_stack

    def _build_versions_page(self) -> Gtk.Widget:
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, wide_handle=True)
        paned.set_shrink_start_child(False)
        paned.set_shrink_end_child(False)
        paned.set_position(320)

        # Left: Installed local versions
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        left.set_margin_top(14)
        left.set_margin_bottom(14)
        left.set_margin_start(14)
        left.set_margin_end(10)

        lhdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ltitle = Gtk.Label(label="Installed Versions", xalign=0.0, hexpand=True)
        ltitle.add_css_class("heading")
        lhdr.append(ltitle)
        ref_local_btn = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Refresh local versions")
        ref_local_btn.connect("clicked", lambda _b: self._refresh_installed_versions())
        lhdr.append(ref_local_btn)
        left.append(lhdr)

        sw_l = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.installed_vers_listbox = Gtk.ListBox()
        self.installed_vers_listbox.add_css_class("boxed-list")
        self.installed_vers_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        sw_l.set_child(self.installed_vers_listbox)
        left.append(sw_l)
        paned.set_start_child(left)

        # Right: Available Mojang versions
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        right.set_margin_top(14)
        right.set_margin_bottom(14)
        right.set_margin_start(10)
        right.set_margin_end(14)

        rhdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        rtitle = Gtk.Label(label="Available Minecraft Versions", xalign=0.0, hexpand=True)
        rtitle.add_css_class("heading")
        rhdr.append(rtitle)
        ref_btn = Gtk.Button(label="Refresh Manifest")
        ref_btn.connect("clicked", lambda _b: self._run_bg(self._task_load_manifest, True))
        rhdr.append(ref_btn)
        right.append(rhdr)

        self.ver_filter_entry = Gtk.SearchEntry(placeholder_text="Filter versions (e.g. 1.21, 1.20.1)…")
        self.ver_filter_entry.connect("search-changed", lambda _e: self._populate_versions_list())
        right.append(self.ver_filter_entry)

        sw_r = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.versions_listbox = Gtk.ListBox()
        self.versions_listbox.add_css_class("boxed-list")
        self.versions_listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        sw_r.set_child(self.versions_listbox)
        right.append(sw_r)

        ibtns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        b_van = Gtk.Button(label="Vanilla", hexpand=True)
        b_fab = Gtk.Button(label="Fabric", hexpand=True)
        b_fab.add_css_class("suggested-action")
        b_qui = Gtk.Button(label="Quilt", hexpand=True)
        b_neo = Gtk.Button(label="NeoForge", hexpand=True)
        b_frg = Gtk.Button(label="Forge", hexpand=True)
        b_van.connect("clicked", lambda _b: self._install_selected_version("vanilla"))
        b_fab.connect("clicked", lambda _b: self._install_selected_version("fabric"))
        b_qui.connect("clicked", lambda _b: self._install_selected_version("quilt"))
        b_neo.connect("clicked", lambda _b: self._install_selected_version("neoforge"))
        b_frg.connect("clicked", lambda _b: self._install_selected_version("forge"))
        ibtns.append(b_van)
        ibtns.append(b_fab)
        ibtns.append(b_qui)
        ibtns.append(b_neo)
        ibtns.append(b_frg)
        right.append(ibtns)

        paned.set_end_child(right)
        return paned

    def _build_accounts_console_page(self) -> Gtk.Widget:
        paned = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL, wide_handle=True)
        paned.set_shrink_start_child(False)
        paned.set_shrink_end_child(False)
        paned.set_position(280)

        # Top: Accounts list + Mini 3D Player Viewer
        top_split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        top_split.set_margin_top(14)
        top_split.set_margin_bottom(10)
        top_split.set_margin_start(14)
        top_split.set_margin_end(14)

        top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, hexpand=True)

        ahdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        atitle = Gtk.Label(label="Accounts (Offline & Microsoft Token)", xalign=0.0, hexpand=True)
        atitle.add_css_class("heading")
        ahdr.append(atitle)
        imp_acc_btn = Gtk.Button(label="Import Prism")
        imp_acc_btn.set_tooltip_text("Import Microsoft (with refresh token) & Offline accounts from Prism Launcher")
        imp_acc_btn.connect("clicked", lambda _b: self._import_prism_accounts_action())
        ahdr.append(imp_acc_btn)
        browser_btn = Gtk.Button(label="Sign In With Microsoft")
        browser_btn.add_css_class("suggested-action")
        browser_btn.set_tooltip_text("Opens Microsoft's sign-in page in your browser")
        browser_btn.connect("clicked", lambda _b: self._browser_login())
        ahdr.append(browser_btn)
        add_msa_btn = Gtk.Button(label="Microsoft Token")
        add_msa_btn.set_tooltip_text("Sign in using a Microsoft/Minecraft access token and/or refresh token")
        add_msa_btn.connect("clicked", lambda _b: self._add_msa_token_dialog())
        ahdr.append(add_msa_btn)
        add_acc_btn = Gtk.Button(label="Add Offline")
        add_acc_btn.connect("clicked", lambda _b: self._add_account_dialog())
        ahdr.append(add_acc_btn)
        top.append(ahdr)

        sw_a = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.accounts_listbox = Gtk.ListBox()
        self.accounts_listbox.add_css_class("boxed-list")
        self.accounts_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        sw_a.set_child(self.accounts_listbox)
        top.append(sw_a)

        self.skin_viewer = SkinViewer3D()
        sc_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, halign=Gtk.Align.CENTER)
        sc_row.set_margin_bottom(8)
        sc_row.set_margin_start(6)
        sc_row.set_margin_end(6)
        self.change_skin_btn = Gtk.Button(label="Skin…", tooltip_text="Upload a new PNG skin to your Microsoft account")
        self.change_skin_btn.connect("clicked", lambda _b: self._change_skin_dialog())
        self.change_cape_btn = Gtk.Button(label="Cape…", tooltip_text="Equip or hide a Mojang cape on your Microsoft account")
        self.change_cape_btn.connect("clicked", lambda _b: self._change_cape_dialog())
        sc_row.append(self.change_skin_btn)
        sc_row.append(self.change_cape_btn)
        self.skin_viewer.append(sc_row)

        top_split.append(top)
        top_split.append(self.skin_viewer)
        paned.set_start_child(top_split)

        # Bottom: Console Log
        bot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        bot.set_margin_top(10)
        bot.set_margin_bottom(14)
        bot.set_margin_start(14)
        bot.set_margin_end(14)

        chdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ctitle = Gtk.Label(label="Console", xalign=0.0, hexpand=True)
        ctitle.add_css_class("heading")
        chdr.append(ctitle)
        diag_btn = Gtk.Button(label="Diagnose Crash")
        diag_btn.add_css_class("suggested-action")
        diag_btn.set_tooltip_text("Translate the latest crash log into plain English and disable offending mods")
        diag_btn.connect("clicked", lambda _b: self._diagnose_crash_action())
        chdr.append(diag_btn)
        crash_btn = Gtk.Button(label="Latest Crash")
        crash_btn.connect("clicked", lambda _b: self._open_latest_crash())
        chdr.append(crash_btn)
        self.console_search = Gtk.SearchEntry(placeholder_text="Find in log…")
        self.console_search.set_tooltip_text("Press Enter for the next match")
        self.console_search.connect("search-changed", lambda _e: self._find_in_console(restart=True))
        self.console_search.connect("activate", lambda _e: self._find_in_console(restart=False))
        chdr.append(self.console_search)
        copy_btn = Gtk.Button(label="Copy Log")
        copy_btn.connect("clicked", lambda _b: self._copy_console())
        chdr.append(copy_btn)
        clr_btn = Gtk.Button(label="Clear")
        clr_btn.connect("clicked", lambda _b: self.console_buf.set_text(""))
        chdr.append(clr_btn)
        bot.append(chdr)

        sw_c = Gtk.ScrolledWindow(vexpand=True)
        sw_c.add_css_class("card")
        self.console_buf = Gtk.TextBuffer()
        self.console_view = Gtk.TextView(buffer=self.console_buf, editable=False, cursor_visible=False, monospace=True)
        self.console_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.console_view.set_top_margin(8)
        self.console_view.set_bottom_margin(8)
        self.console_view.set_left_margin(10)
        self.console_view.set_right_margin(10)
        sw_c.set_child(self.console_view)
        self.console_scroll = sw_c
        self.console_end_mark = self.console_buf.create_mark("end", self.console_buf.get_end_iter(), False)
        bot.append(sw_c)

        paned.set_end_child(bot)
        return paned

    # ------------------------------------------------------------------
    # State & UI sync helpers
    # ------------------------------------------------------------------

    def _toast(self, msg: str) -> Adw.Toast:
        toast = Adw.Toast(title=GLib.markup_escape_text(msg), timeout=3)
        self.toast_overlay.add_toast(toast)
        return toast

    show_toast = _toast

    def tell(
        self,
        kind: str,
        key: str,
        title: str,
        body: str = "",
        click: Optional[Callable[[str], None]] = None,
        buttons: Tuple[Tuple[str, str], ...] = (),
        sound: str = "",
        urgent: bool = False,
        brief: bool = False,
        toast: bool = True,
    ) -> None:
        """Something happened that the player may want to know: always on the desktop, and in the window too.

        click("default") is a click on the notification itself, the others are the names of its buttons.
        """
        if kind in self.cfg.notify_off:
            return
        if toast and self.get_visible():
            text = f"{title}: {body}" if body else title
            self.friends_page.notice(text, "Show", (lambda: click("default")) if click else None)

        def _clicked(button: str, token: str) -> None:
            if button != "no":
                self.come_back(token)
            if click:
                click(button)

        self.notifier.show(key, title, body, _clicked, buttons, sound, urgent, brief)

    def _downloaded(self, msg: str) -> None:
        self._toast(msg)
        self.tell("downloads", "download", msg, sound="complete", toast=False)

    def _download_failed(self, why: str) -> None:
        self._toast(why)
        self.tell("downloads", "download", "The download failed", why, sound="dialog-warning", toast=False)

    def _log(self, msg: str) -> None:
        """Queue a console line from any thread. Lines are drawn in batches so mod spam can't freeze the UI."""
        self._log_queue.append(msg)
        if not self._log_scheduled:
            self._log_scheduled = True
            GLib.timeout_add(80, self._flush_log)

    def _flush_log(self) -> bool:
        self._log_scheduled = False
        lines: List[str] = []
        while self._log_queue:
            lines.append(self._log_queue.popleft())
        if not lines:
            return False
        adj = self.console_scroll.get_vadjustment()
        follow = adj.get_value() + adj.get_page_size() >= adj.get_upper() - 40
        # GTK text is NUL-terminated, so a stray NUL from the game would cut the line short
        self.console_buf.insert(self.console_buf.get_end_iter(), "\n".join(lines).replace("\0", "") + "\n")
        excess = self.console_buf.get_line_count() - MAX_CONSOLE_LINES
        if excess > 0:
            _ok, cut = self.console_buf.get_iter_at_line(excess)
            self.console_buf.delete(self.console_buf.get_start_iter(), cut)
        if follow:
            self.console_view.scroll_to_mark(self.console_end_mark, 0.0, True, 0.0, 1.0)
        return False

    def _find_in_console(self, restart: bool) -> None:
        text = self.console_search.get_text()
        if not text:
            return
        start = self.console_buf.get_start_iter()
        if not restart:
            sel = self.console_buf.get_selection_bounds()
            if sel:
                start = sel[1]
        flags = Gtk.TextSearchFlags.CASE_INSENSITIVE
        found = start.forward_search(text, flags, None) or self.console_buf.get_start_iter().forward_search(
            text, flags, None
        )
        if found:
            self.console_buf.select_range(found[0], found[1])
            self.console_view.scroll_to_iter(found[0], 0.1, False, 0.0, 0.5)

    def _set_progress(self, done: int, total: int, msg: str) -> None:
        """Show progress from any thread; only the newest update is drawn."""
        self._progress_latest = (done, total, msg)
        if self._progress_scheduled:
            return
        self._progress_scheduled = True

        def _upd() -> bool:
            self._progress_scheduled = False
            if self._progress_latest is not None:
                d, t, m = self._progress_latest
                self.status_lbl.set_text(m)
                self.progress_bar.set_fraction(min(1.0, d / t) if t > 0 else 0.0)
            return False

        GLib.idle_add(_upd)

    def _set_busy(self, busy: bool) -> None:
        self.is_busy = busy
        self.play_btn.set_sensitive(not busy and self.game_process is None)
        self.update_all_btn.set_sensitive(not busy and bool(self.mod_updates))

    def _start_task(self, message: str, work: Callable[[], object], done: Callable[..., None], download: bool = False) -> None:
        """Run work() in the background with the busy state on, then done(result) on the UI thread."""
        if self.is_busy:
            self._toast("Please wait for the current task to finish.")
            return
        self._set_busy(True)
        self._set_progress(0, 1, message)

        def _finish(result: object, error: Optional[Exception]) -> bool:
            self._set_busy(False)
            self.progress_bar.set_fraction(0.0)
            if error is not None:
                self.status_lbl.set_text(f"Error: {error}")
                (self._download_failed if download else self._toast)(str(error))
            else:
                self.status_lbl.set_text("Ready")
                done(result)
            return False

        def _run() -> None:
            try:
                result = work()
            except Exception as exc:
                self._log(f"Error: {exc}")
                GLib.idle_add(_finish, None, exc)
            else:
                GLib.idle_add(_finish, result, None)

        self._run_bg(_run)

    def _done_msg(self, msg: str, download: bool = False) -> None:
        self.status_lbl.set_text(msg)
        (self._downloaded if download else self._toast)(msg)

    def _block_while_running(self) -> bool:
        """Return True (and explain) if Minecraft is using the files we are about to change."""
        if self.game_process is not None:
            self._toast("Close Minecraft first.")
            return True
        return False

    def _xdg_open(self, target: object) -> None:
        try:
            open_path(target, child_env())
        except OSError as exc:
            self._toast(f"Could not open it: {exc}")

    def _trash(self, path: Path) -> bool:
        try:
            Gio.File.new_for_path(str(path)).trash(None)
            return True
        except GLib.Error as exc:
            self._toast(f"Could not move '{path.name}' to the trash: {exc.message}")
            return False

    def _install_shortcuts(self) -> None:
        ctrl = Gtk.ShortcutController(scope=Gtk.ShortcutScope.MANAGED)

        def _add(accel: str, fn: Callable[[], object]) -> None:
            action = Gtk.CallbackAction.new(lambda _w, _a: (fn(), True)[1])
            ctrl.add_shortcut(Gtk.Shortcut.new(Gtk.ShortcutTrigger.parse_string(accel), action))

        _add("<Control>Return", self._on_play_clicked)
        _add("<Control>comma", self._open_settings_dialog)
        _add("F5", self._refresh_all)
        _add("<Control>q", self.quit_launcher)
        for i, name in enumerate(("play", "mods", "worlds", "servers", "friends", "versions", "accounts"), start=1):
            _add(f"<Control>{i}", lambda n=name: self.stack.set_visible_child_name(n))
        self.add_controller(ctrl)

    def _on_close_request(self, _w: Gtk.Window) -> bool:
        if self.cfg.background:
            self._hide()
            return True
        if self.game_process is None:
            self.friends_page.close()
            return False
        self._ask_to_quit()
        return True

    def _hide(self) -> None:
        """The launcher goes on without its window."""
        if self.friends_page.call.line is not None:
            self.friends_page.call.hang_up()  # no microphone or webcam without a window that shows it
        self.set_visible(False)
        if not self._told_hidden:
            self._told_hidden = True

            def _click(button: str, token: str) -> None:
                self.quit_launcher() if button == "quit" else self.come_back(token)

            text = "It tells you about friends and downloads. Its icon in the bar opens and quits it."
            self.notifier.show("hidden", "PiMC Launcher keeps running", text, _click, (("quit", "Quit"),), brief=True)

    def come_back(self, token: str = "") -> None:
        if token:
            self.set_startup_id(token)  # without it the desktop only says that the window is ready
        self.present()

    def quit_launcher(self) -> None:
        if self.game_process is None:
            self.friends_page.close()
            self.get_application().quit()
        else:
            self.present()
            self._ask_to_quit()

    def start_discord(self) -> None:
        def _show() -> bool:
            if not self.cfg.discord:
                if self.discord:
                    self.discord.close()
                    self.discord = None
                return True
            if self.discord is None:
                self.discord = discord_status.DiscordStatus()
            game = self.game_process
            version = self.played.mc_version if game is not None and self.played else self.left_alone
            pid = (game.pid if game is not None else self.left_alone_pid) if version else 0
            if version or self.get_visible():
                busy = self.is_busy or self.is_active()
                self.discord.show(discord_status.activity(self.discord_since, version, self.game_place.now, busy, self.friends_page.public_party()), pid)
            else:
                self.discord.show(None)  # in the background all day is not playing
            return True

        _show()
        GLib.timeout_add_seconds(1, _show)

    def stop_discord(self) -> None:
        if self.discord:
            self.discord.close()

    def handle_links(self) -> None:
        """So that "Ask to Join" on Discord opens this launcher."""
        try:
            name, text = discord_status.handle_links(launch_command(LAUNCHER_PY))
            if not name:
                return
            handler = Gio.AppInfo.get_default_for_uri_scheme("pimc")
            if handler is not None and handler.get_id() != name:
                return  # the installed package does it
            file = Path(GLib.get_user_data_dir()) / "applications" / name
            if handler is None or not file.is_file() or file.read_text(encoding="utf-8") != text:
                write_text_atomic(file, text)
                Gio.DesktopAppInfo.new_from_filename(str(file)).set_as_default_for_type("x-scheme-handler/pimc")
        except (OSError, GLib.Error, TypeError, AttributeError) as exc:
            self._log(f"Links to parties won't open here: {exc}")

    def on_order(self, order: Dict[str, object]) -> None:
        """The launcher was started again while this one runs."""
        what = order.get("do")
        if what == "quit":
            self.quit_launcher()
        elif what in ("show", "launch", "join", "server", "party", "world", "modpack"):
            self.come_back(str(order.get("token") or ""))
            if what == "join":
                self.friends_page.join_soon(str(order.get("player")))
            elif what == "party":
                self.friends_page.join_party(str(order.get("code")))
            elif what == "world":
                self.friends_page.join_party(str(order.get("code")), world=True)
            elif what == "modpack":
                self._ask_for_modpack(str(order.get("project")))
            elif what == "server":
                ids = [i for i in str(order.get("mods")).split(",") if world_mods.MOD_ID.fullmatch(i)]
                address = str(order.get("address"))
                if self.listener and self.listener.address == address:  # the game's text only has the first few
                    ids += [i for i in self.listener.ids if i not in ids]
                self._run_bg(self._server_needs_mods, self.played or self.cfg.active_profile(), address, ids, True)
            if what == "launch":
                if self.is_busy or self.game_process is not None:
                    self._toast("Something is already running. Try again when it is done.")
                else:
                    self.launch_profile_by_id(str(order.get("profile")))

    def _ask_to_quit(self) -> None:
        dlg = Adw.AlertDialog(
            heading="Minecraft Is Still Running",
            body="The game keeps running if you close the launcher, but this session's playtime and crash help are lost.",
        )
        dlg.add_response("cancel", "Keep Open")
        dlg.add_response("quit", "Close Launcher")
        dlg.connect("response", lambda _d, resp: (self.friends_page.close(), self.destroy()) if resp == "quit" else None)
        dlg.present(self)

    def _on_tab_changed(self, _s: Adw.ViewStack, _pspec) -> None:
        if self.stack.get_visible_child_name() == "worlds":
            self._refresh_worlds_page()
        elif self.stack.get_visible_child_name() == "friends":
            self.friends_page.shown()

    def _run_bg(self, fn, *args) -> None:
        threading.Thread(target=fn, args=args, daemon=True).start()

    def _rebuild_java_options(self) -> None:
        self.java_options = [("", "Auto-select best Java for MC version")]
        seen: set[str] = set()
        for path, major in find_java_binaries():
            seen.add(path)
            tag = f"Java {major}" if major else "Java"
            self.java_options.append((path, f"{tag} — {path}"))
        for path, major in [] if not self.arch.startswith("arm") else find_x86_java_binaries(extra_roots=[self.paths.root / "x86_jdk"]):
            if path in seen:
                continue
            tag = f"Java {major} [x86_64]" if major else "Java [x86_64]"
            self.java_options.append((path, f"{tag} — {path}"))

    def _reload_java_list(self) -> None:
        self._rebuild_java_options()
        was_updating, self._updating_ui = self._updating_ui, True
        try:
            sel = self.cfg.active_profile().java_path
            self.java_model.splice(0, self.java_model.get_n_items(), [lbl for _, lbl in self.java_options])
            paths = [p for p, _ in self.java_options]
            self.ed_java_row.set_selected(paths.index(sel) if sel in paths else 0)
        finally:
            self._updating_ui = was_updating

    def _clear_listbox(self, lb: Gtk.ListBox) -> None:
        while True:
            row = lb.get_row_at_index(0)
            if row is None:
                break
            lb.remove(row)

    def _refresh_all(self) -> None:
        self._refresh_profiles_ui()
        self._refresh_accounts_ui()
        self._refresh_installed_mods()
        self._refresh_installed_versions()
        self._populate_servers_list()
        self._populate_server_browser()
        if self.stack.get_visible_child_name() == "worlds":
            self._refresh_worlds_page()

    def _refresh_profiles_ui(self) -> None:
        self._updating_ui = True
        try:
            active = self.cfg.active_profile()

            # Header dropdown
            self.top_prof_model.splice(0, self.top_prof_model.get_n_items(), [p.name for p in self.cfg.profiles])
            active_idx = next((i for i, p in enumerate(self.cfg.profiles) if p.id == active.id), 0)
            self.top_prof_dd.set_selected(active_idx)

            # Sidebar ListBox
            self._clear_listbox(self.prof_listbox)
            selected_row: Optional[Gtk.ListBoxRow] = None
            for p in self.cfg.profiles:
                pt = format_playtime(p.playtime_seconds)
                pt_part = f" • {pt}" if p.playtime_seconds >= 60 else ""
                row = Adw.ActionRow(
                    title=_esc(p.name),
                    subtitle=_esc(f"MC {p.mc_version} • {p.loader.capitalize()} • {p.ram_mb} MB{pt_part}"),
                )
                if p.last_played:
                    row.set_tooltip_text(f"Last played {format_last_played(p.last_played)}")
                row._profile_id = p.id  # type: ignore[attr-defined]
                self.prof_listbox.append(row)
                if p.id == active.id:
                    selected_row = row
            if selected_row is not None:
                self.prof_listbox.select_row(selected_row)

            self._load_profile_into_editor(active)
        finally:
            self._updating_ui = False

    def _load_profile_into_editor(self, p: Profile) -> None:
        self.ed_name_row.set_text(p.name)

        # Ensure current profile version exists in dropdown
        if p.mc_version not in self.mc_dropdown_values:
            self.mc_dropdown_values = [p.mc_version] + [v for v in self.mc_dropdown_values if v != p.mc_version]
            self.mc_ver_model.splice(0, self.mc_ver_model.get_n_items(), self.mc_dropdown_values)
        if p.mc_version in self.mc_dropdown_values:
            self.ed_mc_ver_row.set_selected(self.mc_dropdown_values.index(p.mc_version))

        ldr_idx = LOADERS.index(p.loader) if p.loader in LOADERS else 0
        self.ed_loader_row.set_selected(ldr_idx)

        self._show_loader_versions(p.loader, p.mc_version, p.loader_version)

        self.ed_ram_row.set_value(float(p.ram_mb))

        res_str = f"{p.width}x{p.height}"
        if res_str not in self.resolutions:  # e.g. imported from Prism
            self.resolutions.append(res_str)
            self.res_model.append(res_str)
        self.ed_res_row.set_selected(self.resolutions.index(res_str))
        self.ed_fullscreen_row.set_active(p.fullscreen)
        self.ed_wrapper_row.set_text(p.wrapper_command)
        self.ed_priority_row.set_selected(min(priority.LEVELS.index(p.priority), len(priority.names()) - 1))
        self.ed_gamemode_row.set_active(p.gamemode)
        self.ed_gpu_row.set_active(p.fast_gpu)
        self._show_priority()
        self.ed_client_row.set_active(p.pi_client)
        self._refresh_client_row()
        self.ed_env_row.set_text(p.env_vars)

        java_paths = [jp for jp, _ in self.java_options]
        if p.java_path and p.java_path not in java_paths:
            self.java_options.append((p.java_path, p.java_path))
            self.java_model.append(p.java_path)
            java_paths.append(p.java_path)
        self.ed_java_row.set_selected(java_paths.index(p.java_path) if p.java_path in java_paths else 0)

        self.ed_jvm_row.set_text(p.jvm_args)
        self.ed_mesa_row.set_active(p.mesa_gl_override)
        w_idx = X86_WRAPPERS.index(p.x86_wrapper) if p.x86_wrapper in X86_WRAPPERS else 0
        self.ed_x86_wrapper_row.set_selected(w_idx)
        self.shared_assets_row.set_active(is_shared_assets_enabled(self.paths, p))
        self.instance_info_row.set_subtitle(_esc(f"instances/{p.id}"))
        # Sync 3D World Preview with active profile's saves/ and official MC client.jar block textures
        worlds = list_worlds(self.paths.game_dir(p), with_size=False)
        client_jar = self.paths.versions_dir / p.mc_version / f"{p.mc_version}.jar"
        if not client_jar.is_file():
            # Fallback to any locally installed vanilla client jar so real MC textures always show
            for cand in sorted(self.paths.versions_dir.glob("*/*.jar")):
                if cand.stem == cand.parent.name and not cand.stem.startswith(("fabric-", "quilt-", "neoforge-")):
                    client_jar = cand
                    break
        self.world_preview.set_worlds([w.path for w in worlds], client_jar=client_jar if client_jar.is_file() else None)

    def _refresh_accounts_ui(self) -> None:
        self._updating_ui = True
        try:
            self.top_acc_model.splice(0, self.top_acc_model.get_n_items(), self.cfg.accounts)
            acc_idx = self.cfg.accounts.index(self.cfg.active_account) if self.cfg.active_account in self.cfg.accounts else 0
            self.top_acc_dd.set_selected(acc_idx)

            self._clear_listbox(self.accounts_listbox)
            for username in self.cfg.accounts:
                is_active = username == self.cfg.active_account
                acc = self.cfg.resolve_account(username)
                if acc.is_microsoft:
                    kind = "Microsoft • Auto-Refresh" if acc.can_refresh else "Microsoft Token"
                else:
                    kind = "Offline"
                row = Adw.ActionRow(
                    title=_esc(username),
                    subtitle=_esc(f"{kind} • UUID: {acc.uuid_str}"),
                )
                if acc.can_refresh:
                    ref_btn = Gtk.Button(
                        icon_name="view-refresh-symbolic",
                        valign=Gtk.Align.CENTER,
                        tooltip_text="Refresh Microsoft access token now",
                    )
                    ref_btn.add_css_class("flat")
                    ref_btn.connect("clicked", lambda _b, u=username: self._refresh_account_async(u))
                    row.add_suffix(ref_btn)
                if is_active:
                    badge = Gtk.Label(label="Active", valign=Gtk.Align.CENTER)
                    badge.add_css_class("accent")
                    badge.add_css_class("heading")
                    row.add_suffix(badge)
                else:
                    use_btn = Gtk.Button(label="Use", valign=Gtk.Align.CENTER)
                    use_btn.connect("clicked", lambda _b, u=username: self._set_active_account(u))
                    row.add_suffix(use_btn)

                if len(self.cfg.accounts) > 1:
                    del_btn = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Remove account")
                    del_btn.add_css_class("flat")
                    del_btn.connect("clicked", lambda _b, u=username: self._remove_account(u))
                    row.add_suffix(del_btn)

                self.accounts_listbox.append(row)
        finally:
            self._updating_ui = False
        self._refresh_skin_viewer_async()
        self.friends_page.refresh()

    def _refresh_skin_viewer_async(self, force: bool = False) -> None:
        self._skin_generation += 1
        gen = self._skin_generation
        acc = self.cfg.resolve_account()
        self.change_skin_btn.set_sensitive(acc.is_microsoft)
        self.change_cape_btn.set_sensitive(acc.is_microsoft)
        if not acc.is_microsoft:
            self.skin_viewer.set_textures(None, None, False, f"{acc.username} (Offline)")
            return

        self.skin_viewer.name_lbl.set_text(f"{acc.username}…")

        def _work() -> None:
            tex = fetch_player_textures(acc.uuid_str, self.paths.cache_dir, force=force)

            def _apply() -> bool:
                if gen == self._skin_generation:
                    self.skin_viewer.set_textures(tex.skin_path, tex.cape_path, tex.slim, acc.username)
                return False

            GLib.idle_add(_apply)

        self._run_bg(_work)

    def _change_skin_dialog(self) -> None:
        acc = self.cfg.resolve_account()
        if not acc.is_microsoft:
            self._toast("Sign in with a Microsoft account to change your skin.")
            return
        fd = Gtk.FileDialog(title="Select Minecraft Skin PNG (64x64 or 64x32)")
        flt = Gtk.FileFilter()
        flt.set_name("PNG Image (*.png)")
        flt.add_pattern("*.png")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(flt)
        fd.set_filters(filters)

        def _on_picked(dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                gfile = dialog.open_finish(res)
                if not gfile or not gfile.get_path():
                    return
                png_path = Path(gfile.get_path())
            except GLib.Error:
                return

            dlg = Adw.AlertDialog(
                heading="Choose Skin Model",
                body=f"Upload '{png_path.name}' to your Microsoft Minecraft profile:",
            )
            dd = Gtk.DropDown(model=Gtk.StringList.new(["Classic (Steve, 4px arms)", "Slim (Alex, 3px arms)"]))
            dlg.set_extra_child(dd)
            dlg.add_response("cancel", "Cancel")
            dlg.add_response("upload", "Upload Skin")
            dlg.set_response_appearance("upload", Adw.ResponseAppearance.SUGGESTED)
            dlg.set_default_response("upload")

            def _on_resp(_d, resp: str) -> None:
                if resp != "upload":
                    return
                variant = "slim" if dd.get_selected() == 1 else "classic"
                self.status_lbl.set_text("Uploading skin to Mojang…")

                def _work() -> None:
                    try:
                        fresh = ensure_fresh_account(self.paths, self.cfg, log=self._log)
                        upload_minecraft_skin(fresh.access_token, png_path, variant=variant)
                        GLib.idle_add(
                            lambda: (
                                self.status_lbl.set_text("Skin updated! Refreshing 3D preview…"),
                                self._toast("Skin updated!"),
                                self._refresh_skin_viewer_async(force=True),
                                False,
                            )[3]
                        )
                    except Exception as exc:
                        GLib.idle_add(lambda e=str(exc): (self.status_lbl.set_text(f"Skin error: {e}"), self._toast(e), False)[2])

                self._run_bg(_work)

            dlg.connect("response", _on_resp)
            dlg.present(self)

        fd.open(self, None, _on_picked)

    def _change_cape_dialog(self) -> None:
        acc = self.cfg.resolve_account()
        if not acc.is_microsoft:
            self._toast("Sign in with a Microsoft account to change your cape.")
            return
        self.status_lbl.set_text("Loading owned capes from Mojang…")

        def _fetch() -> None:
            try:
                fresh = ensure_fresh_account(self.paths, self.cfg, log=self._log)
                capes = fetch_owned_capes(fresh.access_token)

                def _show_picker() -> bool:
                    self.status_lbl.set_text(f"Found {len(capes)} owned cape(s).")
                    labels = ["None (Hide Cape)"] + [f"{c.alias}{' (Active)' if c.active else ''}" for c in capes]
                    active_idx = next((i + 1 for i, c in enumerate(capes) if c.active), 0)
                    dlg = Adw.AlertDialog(
                        heading="Change Active Cape",
                        body="Choose which cape to wear on your Microsoft Minecraft profile:",
                    )
                    dd = Gtk.DropDown(model=Gtk.StringList.new(labels))
                    dd.set_selected(active_idx)
                    dlg.set_extra_child(dd)
                    dlg.add_response("cancel", "Cancel")
                    dlg.add_response("apply", "Apply Cape")
                    dlg.set_response_appearance("apply", Adw.ResponseAppearance.SUGGESTED)
                    dlg.set_default_response("apply")

                    def _on_resp(_d, resp: str) -> None:
                        if resp != "apply":
                            return
                        sel = dd.get_selected()
                        cape_id = capes[sel - 1].cape_id if sel > 0 and sel - 1 < len(capes) else None
                        cape_name = capes[sel - 1].alias if cape_id else "None"
                        self.status_lbl.set_text(f"Updating cape to {cape_name}…")

                        def _apply_work() -> None:
                            try:
                                fresh2 = ensure_fresh_account(self.paths, self.cfg, log=self._log)
                                set_active_cape(fresh2.access_token, cape_id)
                                GLib.idle_add(
                                    lambda: (
                                        self.status_lbl.set_text(f"Cape set to {cape_name}!"),
                                        self._toast(f"Cape set to {cape_name}"),
                                        self._refresh_skin_viewer_async(force=True),
                                        False,
                                    )[3]
                                )
                            except Exception as exc:
                                GLib.idle_add(lambda e=str(exc): (self.status_lbl.set_text(f"Cape error: {e}"), self._toast(e), False)[2])

                        self._run_bg(_apply_work)

                    dlg.connect("response", _on_resp)
                    dlg.present(self)
                    return False

                GLib.idle_add(_show_picker)
            except Exception as exc:
                GLib.idle_add(lambda e=str(exc): (self.status_lbl.set_text(f"Cape error: {e}"), self._toast(e), False)[2])

        self._run_bg(_fetch)

    def _refresh_mc_version_dropdown(self) -> None:
        show_snap = self.show_snap_row.get_active()
        self.cfg.show_snapshots = show_snap
        vals = [v.id for v in self.manifest_versions if show_snap or v.type == "release"]
        # Keep a version the user picked but hasn't saved yet
        sel = self.ed_mc_ver_row.get_selected()
        current = (
            self.mc_dropdown_values[sel]
            if 0 <= sel < len(self.mc_dropdown_values)
            else self.cfg.active_profile().mc_version
        )
        if current and current not in vals:
            vals = [current] + vals
        if vals:
            self._updating_ui = True
            try:
                self.mc_dropdown_values = vals
                self.mc_ver_model.splice(0, self.mc_ver_model.get_n_items(), vals)
                if current in vals:
                    self.ed_mc_ver_row.set_selected(vals.index(current))
            finally:
                self._updating_ui = False
        self._populate_versions_list()

    def _populate_versions_list(self) -> None:
        self._clear_listbox(self.versions_listbox)
        filt = self.ver_filter_entry.get_text().strip().lower()
        show_snap = self.show_snap_row.get_active()
        count = 0
        for v in self.manifest_versions:
            if not show_snap and v.type != "release":
                continue
            if filt and filt not in v.id.lower():
                continue
            row = Adw.ActionRow(
                title=_esc(v.id),
                subtitle=_esc(f"{v.type} • {v.release_time[:10]}"),
            )
            row._version_id = v.id  # type: ignore[attr-defined]
            self.versions_listbox.append(row)
            count += 1
            if count >= 200:
                break

    def _refresh_installed_versions(self) -> None:
        self._clear_listbox(self.installed_vers_listbox)
        installed = list_installed_versions(self.paths)
        if not installed:
            self.installed_vers_listbox.append(
                Adw.ActionRow(title="No versions installed yet", subtitle="Select a version on the right or press Play")
            )
            return
        used = versions_in_use(self.paths, self.cfg)
        for vid in installed:
            row = Adw.ActionRow(title=_esc(vid), subtitle="" if vid in used else "Not used by any profile")
            del_btn = Gtk.Button(
                icon_name="user-trash-symbolic",
                valign=Gtk.Align.CENTER,
                tooltip_text=f"Delete local version {vid}",
            )
            del_btn.add_css_class("flat")
            del_btn.connect("clicked", lambda _b, v=vid: self._confirm_delete_version(v))
            row.add_suffix(del_btn)
            self.installed_vers_listbox.append(row)

    def _active_content_dir(self) -> Path:
        gdir = self.paths.game_dir(self.cfg.active_profile())
        if self.content_mode == "resourcepack":
            d = gdir / "resourcepacks"
        elif self.content_mode == "shader":
            d = gdir / "shaderpacks"
        else:
            d = gdir / "mods"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _on_content_mode_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        idx = dd.get_selected()
        self.content_mode = CONTENT_MODES[idx if 0 <= idx < len(CONTENT_MODES) else 0]
        self._search_generation += 1  # drop results still loading for the old type
        is_mod = self.content_mode == "mod"
        self.check_updates_btn.set_visible(is_mod)
        self.update_all_btn.set_visible(is_mod)
        self.universe_btn.set_visible(is_mod and self.cfg.enable_mod_universe)
        self.scan_mods_btn.set_visible(is_mod)
        self.pi_pack_btn.set_visible(is_mod)
        self.mod_source_dd.set_sensitive(is_mod)
        self.mod_cat_dd.set_sensitive(is_mod)
        if not is_mod:
            self.mod_source_dd.set_selected(0)  # Modrinth for resource/shader packs
        self.modrinth_hits = []
        self.mod_search_page = self.mod_search_total_pages = 1
        self.mod_search_total_hits = 0
        self.mod_search_entry.set_property("placeholder-text", f"Search {CONTENT_LABELS[self.content_mode]}…")
        self._refresh_installed_mods()
        self._populate_modrinth_list()
        if not is_mod:
            self._search_mods_async(page=1)

    def _installed_row_matches(self, row: Gtk.ListBoxRow) -> bool:
        text = self.installed_filter_entry.get_text().strip().lower()
        return not text or text in getattr(row, "_filter_text", text)

    def _refresh_installed_mods(self) -> None:
        self._clear_listbox(self.installed_mods_listbox)
        if self.content_mode == "modpack":
            self.installed_mods_listbox.append(
                Adw.ActionRow(
                    title="Modpacks become new profiles",
                    subtitle=_esc("Pick one on the right and press Install. Your existing profiles are not changed."),
                )
            )
            if self.modrinth_hits:
                self._populate_modrinth_list()
            return
        if self.content_mode != "mod":
            pack_dir = self._active_content_dir()
            self.installed_packs_cache = list_pack_files(pack_dir)
            kind_lbl = "resource packs" if self.content_mode == "resourcepack" else "shader packs"
            if not self.installed_packs_cache:
                self.installed_mods_listbox.append(
                    Adw.ActionRow(title=f"No {kind_lbl} installed", subtitle="Search Modrinth on the right or add a .zip")
                )
            else:
                for p in self.installed_packs_cache:
                    row = Adw.ActionRow(
                        title=_esc(p.display_name),
                        subtitle=_esc(f"{p.size_bytes // 1024} KB • {'Enabled' if p.enabled else 'Disabled'}"),
                    )
                    row._filter_text = p.filename.lower()  # type: ignore[attr-defined]
                    sw = Gtk.Switch(active=p.enabled, valign=Gtk.Align.CENTER)
                    sw.connect("state-set", lambda _sw, _s, path=p.path: (toggle_pack_file(path), GLib.idle_add(lambda: (self._refresh_installed_mods(), False)[1]), False)[2])
                    row.add_suffix(sw)
                    del_btn = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Delete pack")
                    del_btn.add_css_class("flat")
                    del_btn.connect("clicked", lambda _b, path=p.path: (self._trash(path), self._refresh_installed_mods()))
                    row.add_suffix(del_btn)
                    self.installed_mods_listbox.append(row)
            if self.modrinth_hits:
                self._populate_modrinth_list()
            return

        mods_dir = self.paths.game_dir(self.cfg.active_profile()) / "mods"
        self.installed_mods_cache = list_installed_mods(mods_dir)

        # Prune stale update entries that are no longer on disk
        existing_paths = {m.path for m in self.installed_mods_cache}
        self.mod_updates = {p: u for p, u in self.mod_updates.items() if p in existing_paths}

        upd_count = len(self.mod_updates)
        self.mods_stack_page.set_badge_number(upd_count)
        self.mods_stack_page.set_needs_attention(upd_count > 0)
        self.update_all_btn.set_label(f"Update All ({upd_count})" if upd_count else "Update All")
        self.update_all_btn.set_sensitive(upd_count > 0 and not self.is_busy)

        if not self.installed_mods_cache:
            self.installed_mods_listbox.append(
                Adw.ActionRow(
                    title="No mods installed",
                    subtitle="Use Modrinth Browser or 'Pi FPS Pack'",
                )
            )
            if self.modrinth_hits:
                self._populate_modrinth_list()
            return

        for m in self.installed_mods_cache:
            upd = self.mod_updates.get(m.path)
            state_txt = "Enabled" if m.enabled else "Disabled"
            sub = f"{m.size_bytes // 1024} KB • {state_txt}"
            if upd:
                sub += f" • Update available: {upd.new_version_number}"
            row = Adw.ActionRow(
                title=_esc(m.display_name),
                subtitle=_esc(sub),
            )
            row._filter_text = m.filename.lower()  # type: ignore[attr-defined]
            icon_path = extract_mod_icon(m.path, self.paths.cache_dir)
            icon_img = Gtk.Image.new_from_icon_name("application-x-addon-symbolic")
            icon_img.set_pixel_size(32)
            if icon_path is not None:
                _set_image_from_file(icon_img, str(icon_path), 32)
            row.add_prefix(icon_img)

            if upd:
                upd_btn = Gtk.Button(
                    label="Update",
                    valign=Gtk.Align.CENTER,
                    tooltip_text=f"Update to {upd.new_version_number}",
                )
                upd_btn.add_css_class("suggested-action")
                upd_btn.add_css_class("pill")
                upd_btn.connect("clicked", lambda _b, info=upd: self._update_single_mod_async(info))
                row.add_suffix(upd_btn)

            sw = Gtk.Switch(active=m.enabled, valign=Gtk.Align.CENTER)
            sw.connect("state-set", lambda _sw, _state, p=m.path: self._on_mod_toggled(p))
            row.add_suffix(sw)

            del_btn = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Delete mod")
            del_btn.add_css_class("flat")
            del_btn.connect("clicked", lambda _b, mod=m: self._confirm_delete_mod(mod))
            row.add_suffix(del_btn)
            self.installed_mods_listbox.append(row)

        if self.modrinth_hits:
            self._populate_modrinth_list()

    def _populate_modrinth_list(self) -> None:
        self._browser_generation += 1
        gen = self._browser_generation
        self._clear_listbox(self.modrinth_listbox)
        self.mod_page_lbl.set_text(
            f"Page {self.mod_search_page} / {self.mod_search_total_pages} ({self.mod_search_total_hits:,} {CONTENT_LABELS[self.content_mode]})"
        )
        self.mod_prev_btn.set_sensitive(self.mod_search_page > 1)
        self.mod_next_btn.set_sensitive(self.mod_search_page < self.mod_search_total_pages)

        if not self.modrinth_hits:
            searched = self.mod_search_total_hits == 0 and bool(self.mod_search_entry.get_text().strip())
            self.modrinth_listbox.append(
                Adw.ActionRow(
                    title="No results" if searched else f"Search for {CONTENT_LABELS[self.content_mode]}",
                    subtitle="Try another search query" if searched else "Leave the box empty to see the most popular",
                )
            )
            return

        mods_dir = self.paths.game_dir(self.cfg.active_profile()) / "mods"
        identifiers = get_installed_mod_identifiers(mods_dir)
        icon_tasks: List[Tuple[str, Gtk.Image]] = []

        for hit in self.modrinth_hits:
            src_tag = "CF" if hit.source == "curseforge" else "MR"
            row = Adw.ActionRow(
                title=_esc(hit.title),
                subtitle=_esc(f"[{src_tag}] {hit.downloads:,} downloads • {hit.description[:85]}"),
            )
            icon_img = Gtk.Image.new_from_icon_name("application-x-addon-symbolic")
            icon_img.set_pixel_size(32)
            row.add_prefix(icon_img)
            if hit.icon_url:
                icon_tasks.append((hit.icon_url, icon_img))

            if self.content_mode == "mod" and is_mod_hit_installed(hit, mods_dir, identifiers=identifiers):
                inst_btn = Gtk.Button(label="Installed", valign=Gtk.Align.CENTER)
                inst_btn.set_sensitive(False)
            else:
                inst_btn = Gtk.Button(label="Install", valign=Gtk.Align.CENTER)
                inst_btn.add_css_class("suggested-action")
                inst_btn.connect("clicked", lambda _b, h=hit: self._install_modrinth_hit(h))
            web_btn = Gtk.Button(
                icon_name="adw-external-link-symbolic",
                valign=Gtk.Align.CENTER,
                tooltip_text="Open mod page in browser",
            )
            web_btn.add_css_class("flat")
            web_btn.connect("clicked", lambda _b, h=hit: self._open_mod_webpage(h))
            if self.content_mode == "modpack" and hit.source != "curseforge":
                link_btn = Gtk.Button(icon_name="edit-copy-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Copy a link that installs this modpack")
                link_btn.add_css_class("flat")
                link_btn.connect("clicked", lambda _b, h=hit: self._copy_modpack_link(h))
                row.add_suffix(link_btn)
            row.add_suffix(web_btn)
            row.add_suffix(inst_btn)
            self.modrinth_listbox.append(row)

        if icon_tasks:
            def _load_icons() -> None:
                def _fetch_one(item: Tuple[str, Gtk.Image]) -> None:
                    url, img = item
                    if gen != self._browser_generation:
                        return
                    p = fetch_remote_icon(url, self.paths.cache_dir)
                    if p is not None and gen == self._browser_generation:
                        GLib.idle_add(
                            lambda path=str(p), widget=img: (
                                _set_image_from_file(widget, path, 32) if gen == self._browser_generation else None,
                                False,
                            )[1]
                        )

                with ThreadPoolExecutor(max_workers=4) as pool:
                    list(pool.map(_fetch_one, icon_tasks))

            self._run_bg(_load_icons)

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    def _on_top_profile_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        if self._updating_ui:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(self.cfg.profiles):
            self._switch_profile(self.cfg.profiles[idx].id)

    def _on_top_account_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        if self._updating_ui:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(self.cfg.accounts):
            self.cfg.active_account = self.cfg.accounts[idx]
            save_config(self.paths, self.cfg)
            self._refresh_accounts_ui()

    def _on_profile_row_selected(self, _lb: Gtk.ListBox, row: Optional[Gtk.ListBoxRow]) -> None:
        if self._updating_ui or row is None:
            return
        pid = getattr(row, "_profile_id", None)
        if not pid:
            return
        self._switch_profile(pid)

    def _on_auto_close_toggled(self, row: Adw.SwitchRow, _pspec) -> None:
        if self._updating_ui:
            return
        self.cfg.auto_close = row.get_active()
        save_config(self.paths, self.cfg)

    def _on_loading_toggled(self, row: Adw.SwitchRow, _pspec) -> None:
        self.cfg.loading_window = row.get_active()
        save_config(self.paths, self.cfg)

    def _refresh_client_row(self) -> None:
        """Pi Client only works with some versions: say so instead of letting the switch do nothing."""
        ldr_idx, mc_idx = self.ed_loader_row.get_selected(), self.ed_mc_ver_row.get_selected()
        loader = LOADERS[ldr_idx] if 0 <= ldr_idx < len(LOADERS) else ""
        mc = self.mc_dropdown_values[mc_idx] if 0 <= mc_idx < len(self.mc_dropdown_values) else ""
        reason = pi_client.unavailable_reason(loader, mc)
        self.ed_client_row.set_subtitle(reason or pi_client.MENU_HELP)
        self.ed_client_row.set_sensitive(not reason)
        self.emotes_row.set_visible(not reason)

    def _open_emotes(self) -> None:
        from .emote_window import EmoteWindow

        if self.emote_window is not None and not self.emote_window.closed:
            self.emote_window.present()
            return
        prof = self.cfg.active_profile()
        window = self.emote_window = EmoteWindow(self, self.paths.game_dir(prof), prof.name, self.paths.cache_dir)
        window.present()
        acc = self.cfg.resolve_account()
        if acc.is_microsoft:

            def _work() -> None:
                tex = fetch_player_textures(acc.uuid_str, self.paths.cache_dir)
                GLib.idle_add(lambda: window.preview.wear(tex.skin_path, tex.slim))

            self._run_bg(_work)

    def _save_current_profile(self, show_toast: bool = False) -> None:
        prof = self.cfg.active_profile()
        name = self.ed_name_row.get_text().strip()
        if name:
            prof.name = name

        mc_idx = self.ed_mc_ver_row.get_selected()
        if 0 <= mc_idx < len(self.mc_dropdown_values):
            prof.mc_version = self.mc_dropdown_values[mc_idx]

        ldr_idx = self.ed_loader_row.get_selected()
        if 0 <= ldr_idx < len(LOADERS):
            prof.loader = LOADERS[ldr_idx]

        lv_idx = self.ed_loader_ver_row.get_selected()
        if 0 <= lv_idx < len(self.loader_dropdown_values):
            prof.loader_version = self.loader_dropdown_values[lv_idx]

        prof.ram_mb = max(512, int(self.ed_ram_row.get_value()))

        res_idx = self.ed_res_row.get_selected()
        if 0 <= res_idx < len(self.resolutions):
            w, h = self.resolutions[res_idx].split("x")
            prof.width, prof.height = int(w), int(h)
        prof.fullscreen = self.ed_fullscreen_row.get_active()
        prof.wrapper_command = self.ed_wrapper_row.get_text().strip()
        prof.priority = priority.LEVELS[self.ed_priority_row.get_selected()]
        prof.gamemode = self.ed_gamemode_row.get_active()
        prof.fast_gpu = self.ed_gpu_row.get_active()
        prof.pi_client = self.ed_client_row.get_active()
        prof.env_vars = self.ed_env_row.get_text().strip()

        java_idx = self.ed_java_row.get_selected()
        if 0 <= java_idx < len(self.java_options):
            prof.java_path = self.java_options[java_idx][0]

        prof.jvm_args = self.ed_jvm_row.get_text().strip()
        prof.mesa_gl_override = self.ed_mesa_row.get_active()
        w_idx = self.ed_x86_wrapper_row.get_selected()
        if 0 <= w_idx < len(X86_WRAPPERS):
            prof.x86_wrapper = X86_WRAPPERS[w_idx]
        self.cfg.auto_close = self.auto_close_row.get_active()
        self.cfg.show_snapshots = self.show_snap_row.get_active()
        save_config(self.paths, self.cfg)
        self._refresh_profiles_ui()
        if show_toast:
            self._toast(f"Saved profile '{prof.name}'")

    def _new_profile_dialog(self) -> None:
        dlg = Adw.AlertDialog(heading="New Profile", body="Enter a name for the new Minecraft instance:")
        entry = Gtk.Entry(placeholder_text="e.g. Pi Creative 1.21.4")
        dlg.set_extra_child(entry)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("create", "Create")
        dlg.set_response_appearance("create", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("create")

        def _on_resp(_d, resp: str) -> None:
            if resp != "create":
                return
            name = entry.get_text().strip()
            if not name:
                return
            pid = unique_profile_id(self.paths, self.cfg, name)
            mc_ver = self.cfg.active_profile().mc_version or "1.21.4"
            prof = Profile(id=pid, name=name, mc_version=mc_ver, loader="fabric")
            self.cfg.profiles.append(prof)
            self.cfg.active_profile_id = prof.id
            save_config(self.paths, self.cfg)
            self._refresh_profiles_ui()
            self._refresh_installed_mods()

        dlg.connect("response", _on_resp)
        dlg.present(self)

    def _duplicate_profile(self) -> None:
        src = self.cfg.active_profile()
        dlg = Adw.AlertDialog(heading="Duplicate Profile", body=f"What should the copy of '{src.name}' include?")
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("settings", "Settings Only")
        dlg.add_response("mods", "Settings and Mods")
        dlg.add_response("all", "Everything, With Worlds")
        dlg.set_response_appearance("mods", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("mods")
        dlg.set_prefer_wide_layout(True)

        def _on_resp(_d, resp: str) -> None:
            if resp not in ("settings", "mods", "all"):  # Escape sends "close"
                return
            clone = replace(
                src,
                id=unique_profile_id(self.paths, self.cfg, f"{src.id}-copy"),
                name=f"{src.name} (Copy)",
                playtime_seconds=0,
                last_played=0,
            )

            def _copy() -> None:
                if resp == "settings":
                    return
                try:
                    copy_instance_files(self.paths, src, clone, include_worlds=resp == "all")
                except BaseException:
                    shutil.rmtree(self.paths.instance_path(clone.id), ignore_errors=True)
                    raise

            def _done(_r: object) -> None:
                self.cfg.profiles.append(clone)
                self._switch_profile(clone.id)
                self._done_msg(f"Duplicated profile as '{clone.name}'")

            self._start_task(f"Duplicating '{src.name}'…", _copy, _done)

        dlg.connect("response", _on_resp)
        dlg.present(self)

    def _switch_profile(self, profile_id: str) -> None:
        self.cfg.active_profile_id = profile_id
        save_config(self.paths, self.cfg)
        self.mod_updates.clear()
        self._refresh_profiles_ui()
        self._refresh_installed_mods()
        if self.stack.get_visible_child_name() == "worlds":
            self._refresh_worlds_page()
        self._check_mod_updates_async(silent=True)

    def _open_instance_subdir(self, subdir: str) -> None:
        base = self.paths.game_dir(self.cfg.active_profile())
        target = (base / subdir) if subdir else base
        target.mkdir(parents=True, exist_ok=True)
        self._xdg_open(target)

    def _open_mod_webpage(self, hit: ModSearchHit) -> None:
        if hit.source == "curseforge":
            url = f"https://www.curseforge.com/minecraft/mc-mods/{hit.slug}"
        elif self.content_mode == "resourcepack":
            url = f"https://modrinth.com/resourcepack/{hit.slug}"
        elif self.content_mode == "modpack":
            url = f"https://modrinth.com/modpack/{hit.slug}"
        elif self.content_mode == "shader":
            url = f"https://modrinth.com/shader/{hit.slug}"
        else:
            url = f"https://modrinth.com/mod/{hit.slug}"
        self._xdg_open(url)

    def _import_mrpack_dialog(self) -> None:
        fd = Gtk.FileDialog(title="Select Modrinth Modpack (.mrpack)")
        flt = Gtk.FileFilter()
        flt.set_name("Modrinth Modpack (*.mrpack)")
        flt.add_pattern("*.mrpack")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(flt)
        fd.set_filters(filters)

        def _on_done(dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                gfile = dialog.open_finish(res)
                if not gfile or not gfile.get_path():
                    return
                mrpack_path = Path(gfile.get_path())
            except GLib.Error:
                return
            self._set_busy(True)
            self._set_progress(0, 1, f"Importing {mrpack_path.name}…")

            def _work() -> None:
                try:
                    prof = import_mrpack(
                        mrpack_path,
                        self.paths,
                        self.cfg,
                        on_progress=self._set_progress,
                        log=self._log,
                    )

                    def _ok() -> bool:
                        self._refresh_profiles_ui()
                        self._refresh_installed_mods()
                        self._set_progress(1, 1, f"Imported modpack '{prof.name}' (MC {prof.mc_version} {prof.loader}).")
                        self._downloaded(f"Imported modpack '{prof.name}'")
                        return False

                    GLib.idle_add(_ok)
                except Exception as exc:
                    GLib.idle_add(lambda e=str(exc): (self._download_failed(e), self.status_lbl.set_text(f"Import failed: {e}"), False)[2])
                finally:
                    GLib.idle_add(lambda: (self._set_busy(False), False)[1])

            self._run_bg(_work)

        fd.open(self, None, _on_done)

    def _backup_profile_action(self) -> None:
        prof = self.cfg.active_profile()
        self.status_lbl.set_text(f"Backing up profile '{prof.name}'…")

        def _work() -> None:
            try:
                out_zip = backup_profile(self.paths, prof)
                GLib.idle_add(
                    lambda p=out_zip: (
                        self.status_lbl.set_text(f"Profile backup saved: {p.name}"),
                        self._toast(f"Backup saved: {p.name}"),
                        False,
                    )[2]
                )
            except Exception as exc:
                GLib.idle_add(lambda e=str(exc): (self._toast(e), False)[1])

        self._run_bg(_work)

    def _backup_world_dialog(self) -> None:
        prof = self.cfg.active_profile()
        worlds = list_worlds(self.paths.game_dir(prof))
        if not worlds:
            self._toast("No saved worlds found for this profile.")
            return
        dlg = Adw.AlertDialog(heading="Backup World", body="Select a world to archive into a timestamped .zip backup:")
        dd = Gtk.DropDown(model=Gtk.StringList.new([f"{w.name} ({w.size_mb} MB)" for w in worlds]))
        dlg.set_extra_child(dd)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("backup", "Backup World")
        dlg.set_response_appearance("backup", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("backup")

        def _on_resp(_d, resp: str) -> None:
            if resp != "backup":
                return
            idx = dd.get_selected()
            if not (0 <= idx < len(worlds)):
                return
            world = worlds[idx]
            self.status_lbl.set_text(f"Backing up world '{world.name}'…")

            def _work() -> None:
                try:
                    out_zip = backup_world(world.path, self.paths.root / "backups")
                    GLib.idle_add(
                        lambda p=out_zip: (
                            self.status_lbl.set_text(f"World backup saved: {p.name}"),
                            self._toast(f"World backed up: {p.name}"),
                            False,
                        )[2]
                    )
                except Exception as exc:
                    GLib.idle_add(lambda e=str(exc): (self._toast(e), False)[1])

            self._run_bg(_work)

        dlg.connect("response", _on_resp)
        dlg.present(self)

    def _confirm_delete_version(self, version_id: str) -> None:
        dlg = Adw.AlertDialog(
            heading="Delete Installed Version?",
            body=f"Remove local version folder '{version_id}' to free disk space?",
        )
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("delete", "Delete")
        dlg.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)

        def _on_resp(_d, resp: str) -> None:
            if resp == "delete":
                delete_installed_version(self.paths, version_id)
                self._refresh_installed_versions()
                self._toast(f"Deleted version '{version_id}'")

        dlg.connect("response", _on_resp)
        dlg.present(self)

    def _copy_console(self) -> None:
        start, end = self.console_buf.get_bounds()
        text = self.console_buf.get_text(start, end, False)
        disp = Gdk.Display.get_default()
        if disp is not None:
            disp.get_clipboard().set(text)
            self._toast("Console log copied to clipboard.")

    def _open_latest_crash(self) -> None:
        cdir = self.paths.game_dir(self.cfg.active_profile()) / "crash-reports"
        reports = sorted(cdir.glob("*.txt"), key=lambda p: p.stat().st_mtime, reverse=True) if cdir.is_dir() else []
        if not reports:
            self._toast("No crash reports found for this profile.")
            return
        self._xdg_open(reports[0])

    def when_game_is_over(self, then: Callable[[], None]) -> None:
        """Ends a running game first."""
        if self.game_process is None:
            then()
            return
        self._kill_game()

        def _look() -> bool:
            if self.game_process is not None or self.is_busy:
                return True
            then()
            return False

        GLib.timeout_add(300, _look)

    def ask_about_mods(
        self, heading: str, body: str, found: List[world_mods.Found], unknown: List[str], yes: str, then: Callable[[], None]
    ) -> None:
        dlg = Adw.AlertDialog(heading=heading, body=body)
        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        rows.add_css_class("boxed-list")
        for mod in found:
            row = Adw.ActionRow(title=mod.title, subtitle=f"{mod.version} • {format_size(mod.size)}", use_markup=False)
            page = Gtk.LinkButton(uri=mod.page, label="Modrinth", valign=Gtk.Align.CENTER)
            row.add_suffix(page)
            rows.append(row)
        for name in unknown:
            row = Adw.ActionRow(title=name, subtitle="Not found on Modrinth. Ask for it and add it on the Mods page", use_markup=False)
            row.add_prefix(Gtk.Image(icon_name="dialog-warning-symbolic"))
            rows.append(row)
        dlg.set_extra_child(
            Gtk.ScrolledWindow(child=rows, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, max_content_height=320)
        )
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("yes", yes)
        dlg.set_response_appearance("yes", Adw.ResponseAppearance.SUGGESTED)
        dlg.connect("response", lambda _d, answer: then() if answer == "yes" else None)
        dlg.present(self)

    def _server_needs_mods(self, profile: Profile, address: str, ids: List[str], sure: bool = False) -> None:
        """A server sent the player away because of these mods. On a background thread. `sure`: the player wants them."""
        try:
            plan = world_mods.plan_for_server(ids, profile.mc_version, world_mods.installed(self.paths.game_dir(profile) / "mods"))
        except (OSError, ValueError, KeyError) as exc:
            text = f"Could not look for the mods of {address}: {exc}"
            GLib.idle_add(lambda: (self._toast(text), False)[1])
            return
        names = ", ".join([m.title for m in plan.get] + plan.unknown)
        self._log(f"{address} needs mods: {names}")

        def _get() -> None:
            def _download() -> None:
                try:
                    flags = world_mods.prepare(self.paths, profile, plan, self._set_progress)
                    world_mods.remember(self.paths, address, profile.mc_version, ids)
                except (OSError, RuntimeError, ValueError) as exc:
                    text = f"Could not get the mods: {exc}"
                    GLib.idle_add(lambda: (self._toast(text), False)[1])
                    return
                GLib.idle_add(lambda: (self.when_game_is_over(lambda: _again(flags)), False)[1])

            self._run_bg(_download)

        def _again(flags: List[str]) -> None:
            self._switch_profile(profile.id)
            self._on_play_clicked(quick_play_server=address, flags=flags)

        def _show() -> bool:
            if sure and plan.get and not plan.unknown:
                _get()
                return False
            self.tell("downloads", "server-mods", f"{address} needs mods", names, toast=False)
            self.ask_about_mods(
                f"{address} Needs Mods",
                "The server only says what is missing, not which version, so these are the newest ones for Minecraft "
                f"{profile.mc_version}. They are loaded for this visit only, your mods folder stays as it is.",
                plan.get,
                plan.unknown,
                "Get Mods and Join Again" if plan.get else "Join Again",
                _get,
            )
            return False

        GLib.idle_add(_show)

    def _known_mods(self, profile: Profile, address: str) -> List[str]:
        """The mods that this server wanted before."""
        ids = world_mods.remembered(self.paths, address, profile.mc_version) if profile.loader in ("fabric", "quilt") else []
        if not ids:
            return []
        try:
            have = world_mods.installed(self.paths.game_dir(profile) / "mods")
            plan = world_mods.plan_for_server([i for i in ids if i not in have], profile.mc_version, have)
            self._log(f"{address} needed mods before: {', '.join(m.title for m in plan.get)}")
            return world_mods.prepare(self.paths, profile, plan, self._set_progress)
        except (OSError, RuntimeError, ValueError, KeyError) as exc:
            self._log(f"Warning: could not get the mods of {address}: {exc}")
            return []

    def _on_priority_changed(self) -> None:
        if self._updating_ui:
            return
        self._show_priority()
        if self.booster is not None and self.played is self.cfg.active_profile():
            self.booster.set(priority.LEVELS[self.ed_priority_row.get_selected()])
            for later in (800, 3000, 9000):  # a password takes a moment
                GLib.timeout_add(later, lambda: (self._show_priority(), False)[1])

    def _show_priority(self) -> None:
        mine = self.booster is not None and self.played is self.cfg.active_profile()
        about = self.booster.about() if mine and self.booster else ""
        text = "How much of the computer Minecraft gets when other apps want it too"
        if priority.LEVELS[self.ed_priority_row.get_selected()] == "hyper":
            text = "Everything for the game: the processor stays at full speed"
            text += ", which gets warmer and uses more power" if sys.platform == "win32" else ". Asks for your password at each start, and gets warmer"
        elif priority.LEVELS[self.ed_priority_row.get_selected()] == "low":
            text = "Other apps go first. Minecraft stutters whenever they are busy"
        self.ed_priority_row.set_subtitle(_esc(f"Now: {about}" if about else text))

    def _boost(self, profile: Profile, pid: int) -> None:
        """On a background thread, because it asks other programs."""
        booster = priority.Booster(pid, profile.priority, profile.gamemode)

        def _started() -> bool:
            self.booster = booster
            self._show_priority()
            return False

        def _again() -> bool:
            if self.booster is booster:
                self._show_priority()
            return self.booster is booster

        GLib.idle_add(_started)
        GLib.timeout_add_seconds(10, _again)

    def _kill_game(self) -> None:
        if self.game_process is not None and self.game_process.poll() is None:
            self._log("--- Stopping Minecraft process ---")
            self._stop_requested = True
            proc = self.game_process
            ask_to_close(proc)
            self._toast("Sent stop signal to Minecraft.")

            def _force() -> bool:
                if proc.poll() is None:
                    self._log("--- Minecraft did not stop, ending it now ---")
                    proc.kill()
                return False

            GLib.timeout_add_seconds(10, _force)

    def _delete_profile(self) -> None:
        if len(self.cfg.profiles) <= 1:
            self._toast("At least one profile is required.")
            return
        if self._block_while_running():
            return
        prof = self.cfg.active_profile()
        inst_dir = self.paths.instance_path(prof.id)
        worlds = list_worlds(inst_dir, with_size=False)
        note = f" It has {len(worlds)} world(s)." if worlds else ""
        dlg = Adw.AlertDialog(
            heading="Delete Profile?",
            body=f"Remove '{prof.name}' from the launcher?{note} You can keep its files on disk or move them to the trash.",
        )
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("keep", "Remove, Keep Files")
        dlg.add_response("trash", "Remove and Trash Files")
        dlg.set_response_appearance("trash", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_prefer_wide_layout(True)

        def _on_resp(_d, resp: str) -> None:
            if resp not in ("keep", "trash") or self._block_while_running():  # Escape sends "close"
                return
            if resp == "trash" and inst_dir.is_dir() and not self._trash(inst_dir):
                return
            self.cfg.profiles = [p for p in self.cfg.profiles if p.id != prof.id]
            self._switch_profile(self.cfg.profiles[0].id)
            self._refresh_installed_versions()

        dlg.connect("response", _on_resp)
        dlg.present(self)

    def _show_loader_versions(self, loader: str, mc_ver: str, selected: str) -> None:
        """Fill the Loader Version list, loading it in the background if it isn't known yet."""
        self._loader_generation += 1
        gen = self._loader_generation
        moddable = loader in SUPPORTED_MOD_LOADERS
        known = self._loader_cache.get((loader, mc_ver)) if moddable else []

        def _fill(versions: List[str], first: str) -> None:
            was_updating, self._updating_ui = self._updating_ui, True
            try:
                extra = [selected] if moddable and selected and selected not in versions else []
                self.loader_dropdown_values = ["", *extra, *versions]
                self.loader_ver_model.splice(
                    0, self.loader_ver_model.get_n_items(), [first, *self.loader_dropdown_values[1:]]
                )
                self.ed_loader_ver_row.set_selected(
                    self.loader_dropdown_values.index(selected) if moddable and selected else 0
                )
            finally:
                self._updating_ui = was_updating

        _fill(known or [], "Latest Stable" if moddable else "N/A")
        if known is not None:
            return

        def _work() -> None:
            try:
                vers = [str(v["version"]) for v in list_loader_versions(loader, mc_ver)]
            except Exception:
                return  # offline: "Latest Stable" still works with an installed loader

            def _apply() -> bool:
                self._loader_cache[(loader, mc_ver)] = vers
                if gen == self._loader_generation:
                    _fill(vers, "Latest Stable" if vers else f"No {loader} build for {mc_ver}")
                return False

            GLib.idle_add(_apply)

        self._run_bg(_work)

    def _fetch_loader_versions_async(self) -> None:
        """React to the user picking another Minecraft version or modloader."""
        if self._updating_ui:
            return
        mc_idx = self.ed_mc_ver_row.get_selected()
        ldr_idx = self.ed_loader_row.get_selected()
        if 0 <= mc_idx < len(self.mc_dropdown_values) and 0 <= ldr_idx < len(LOADERS):
            # The old loader version belongs to the old Minecraft version, so start from "Latest"
            self._show_loader_versions(LOADERS[ldr_idx], self.mc_dropdown_values[mc_idx], "")

    # ---------- Accounts ----------

    def _add_account_dialog(self) -> None:
        dlg = Adw.AlertDialog(
            heading="Add Offline Player",
            body="Username must be 3–16 characters (letters, numbers, underscores).",
        )
        entry = Gtk.Entry(placeholder_text="PiPlayer")
        dlg.set_extra_child(entry)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("add", "Add")
        dlg.set_response_appearance("add", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("add")

        def _on_resp(_d, resp: str) -> None:
            if resp != "add":
                return
            try:
                acc = make_offline_account(entry.get_text())
            except ValueError as exc:
                self._toast(str(exc))
                return
            if acc.username not in self.cfg.accounts:
                self.cfg.accounts.append(acc.username)
            self.cfg.active_account = acc.username
            save_config(self.paths, self.cfg)
            self._refresh_accounts_ui()
            self._toast(f"Active offline player: {acc.username}")

        dlg.connect("response", _on_resp)
        dlg.present(self)

    def _signed_in(self, acc) -> bool:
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
        suffix = " (auto-refresh enabled)" if acc.can_refresh else ""
        self.status_lbl.set_text(f"Signed in as {acc.username}{suffix}.")
        self._toast(f"Signed in as {acc.username}{suffix}")
        return False

    def _browser_login(self) -> None:
        """Asks for the app ID the first time, then opens Microsoft's page."""
        if CLIENT_ID_RE.fullmatch(self.cfg.microsoft_app_id):
            self._open_microsoft_page()
            return
        dlg = Adw.AlertDialog(
            heading="Your Microsoft App ID",
            body="Microsoft only lets registered apps show its sign-in page. Register one for free, and enter its Application (client) ID here. You only do this once.",
        )
        entry = Gtk.Entry(placeholder_text="01234567-89ab-cdef-0123-456789abcdef", text=self.cfg.microsoft_app_id)
        dlg.set_extra_child(entry)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("how", "Show Steps")
        dlg.add_response("next", "Continue")
        dlg.set_response_appearance("next", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("next")

        def _on_resp(_d, resp: str) -> None:
            if resp == "how":
                Gtk.UriLauncher.new(APP_ID_HELP).launch(self, None, None)
            elif resp == "next" and CLIENT_ID_RE.fullmatch(entry.get_text().strip()):
                self.cfg.microsoft_app_id = entry.get_text().strip()
                save_config(self.paths, self.cfg)
                self._open_microsoft_page()
            elif resp == "next":
                self._toast("That is not an app ID.")

        dlg.connect("response", _on_resp)
        dlg.present(self)

    def _open_microsoft_page(self) -> None:
        stop = threading.Event()
        dlg = Adw.AlertDialog(heading="Continue in Your Browser", body="Sign in on Microsoft's page, then come back here.")
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("other", "Change App ID")
        done = [False]

        def _on_resp(_d, resp: str) -> None:
            stop.set()
            if resp == "other" and not done[0]:
                self.cfg.microsoft_app_id = ""
                save_config(self.paths, self.cfg)
                self._browser_login()

        def _finish(acc, problem: str) -> bool:
            done[0] = True
            dlg.close()
            if acc:
                self._signed_in(acc)
            elif problem:
                self.status_lbl.set_text(problem)
                self._toast(problem)
            return False

        def _open(url: str) -> None:
            GLib.idle_add(lambda: (Gtk.UriLauncher.new(url).launch(self, None, None), False)[1])

        def _work() -> None:
            try:
                GLib.idle_add(_finish, sign_in(self.cfg.microsoft_app_id, _open, stop.is_set), "")
            except Cancelled:
                GLib.idle_add(_finish, None, "")
            except Exception as exc:
                GLib.idle_add(_finish, None, str(exc))

        dlg.connect("response", _on_resp)
        dlg.present(self)
        threading.Thread(target=_work, daemon=True).start()

    def _add_msa_token_dialog(self) -> None:
        dlg = Adw.AlertDialog(
            heading="Sign in with Microsoft Token",
            body="Provide an access token and/or a Microsoft refresh token (refresh token keeps your login alive automatically).",
        )
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        tok_entry = Gtk.PasswordEntry(show_peek_icon=True)
        tok_entry.set_property("placeholder-text", "Access Token (optional if Refresh Token provided)")
        rt_entry = Gtk.PasswordEntry(show_peek_icon=True)
        rt_entry.set_property("placeholder-text", "Refresh Token (optional — keeps token alive)")
        cid_entry = Gtk.Entry(placeholder_text="OAuth Client ID (optional — leave blank for default)")
        box.append(tok_entry)
        box.append(rt_entry)
        box.append(cid_entry)
        dlg.set_extra_child(box)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("login", "Sign In")
        dlg.set_response_appearance("login", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("login")

        def _on_resp(_d, resp: str) -> None:
            if resp != "login":
                return
            token = tok_entry.get_text().strip()
            rt = rt_entry.get_text().strip()
            cid = cid_entry.get_text().strip()
            if not token and not rt:
                self._toast("Enter an access token and/or a refresh token.")
                return
            self.status_lbl.set_text("Verifying Microsoft/Minecraft token…")

            def _work() -> None:
                try:
                    acc = login_with_token(token=token, refresh_token=rt, client_id=cid)

                    GLib.idle_add(self._signed_in, acc)
                except Exception as exc:
                    GLib.idle_add(lambda e=str(exc): (self.status_lbl.set_text(f"Auth error: {e}"), self._toast(e), False)[2])

            self._run_bg(_work)

        dlg.connect("response", _on_resp)
        dlg.present(self)

    def _refresh_account_async(self, username: str) -> None:
        self.status_lbl.set_text(f"Refreshing Microsoft token for {username}…")

        def _work() -> None:
            try:
                acc = ensure_fresh_account(self.paths, self.cfg, username=username, force=True, log=self._log)

                def _ok() -> bool:
                    self._refresh_accounts_ui()
                    self.status_lbl.set_text(f"Refreshed token for {acc.username}.")
                    self._toast(f"Token refreshed for {acc.username}")
                    return False

                GLib.idle_add(_ok)
            except Exception as exc:
                GLib.idle_add(lambda e=str(exc): (self.status_lbl.set_text(f"Refresh failed: {e}"), self._toast(e), False)[2])

        self._run_bg(_work)

    def _import_prism_accounts_action(self) -> None:
        try:
            imported = import_prism_accounts(self.paths, self.cfg)
        except Exception as exc:
            self._toast(str(exc))
            return
        if not imported:
            self._toast("No accounts found in Prism Launcher.")
            return
        self._refresh_accounts_ui()
        names = ", ".join(a.username for a in imported)
        self.status_lbl.set_text(f"Imported {len(imported)} account(s) from Prism Launcher: {names}")
        self._toast(f"Imported {len(imported)} Prism account(s)")

    def _import_prism_instance_dialog(self) -> None:
        instances = list_prism_instances()
        if instances:
            dlg = Adw.AlertDialog(
                heading="Import from Prism Launcher",
                body="Choose a Prism Launcher instance to import, or browse for a custom instance folder.",
            )
            labels = [f"{i.name} (MC {i.mc_version} • {i.loader})" for i in instances]
            dd = Gtk.DropDown(model=Gtk.StringList.new(labels))
            dlg.set_extra_child(dd)
            dlg.add_response("cancel", "Cancel")
            dlg.add_response("browse", "Browse Folder…")
            dlg.add_response("import", "Import Selected")
            dlg.set_response_appearance("import", Adw.ResponseAppearance.SUGGESTED)
            dlg.set_default_response("import")

            def _on_resp(_d, resp: str) -> None:
                if resp == "browse":
                    self._browse_prism_instance_folder()
                elif resp == "import":
                    idx = dd.get_selected()
                    if 0 <= idx < len(instances):
                        self._run_prism_instance_import(instances[idx].path)

            dlg.connect("response", _on_resp)
            dlg.present(self)
        else:
            self._browse_prism_instance_folder()

    def _browse_prism_instance_folder(self) -> None:
        fd = Gtk.FileDialog(title="Select Prism Launcher Instance Folder")
        prism_root = find_prism_dir()
        if prism_root and (prism_root / "instances").is_dir():
            fd.set_initial_folder(Gio.File.new_for_path(str(prism_root / "instances")))

        def _on_done(dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                gfile = dialog.select_folder_finish(res)
                if gfile and gfile.get_path():
                    self._run_prism_instance_import(Path(gfile.get_path()))
            except GLib.Error:
                pass

        fd.select_folder(self, None, _on_done)

    def _run_prism_instance_import(self, inst_dir: Path) -> None:
        self._set_busy(True)
        self._set_progress(0, 1, f"Importing Prism instance from {inst_dir.name}…")

        def _work() -> None:
            try:
                prof = import_prism_instance(inst_dir, self.paths, self.cfg, log=self._log)

                def _ok() -> bool:
                    self._refresh_profiles_ui()
                    self._refresh_installed_mods()
                    self._set_progress(1, 1, f"Imported Prism instance '{prof.name}' (MC {prof.mc_version} {prof.loader}).")
                    self._toast(f"Imported '{prof.name}' from Prism Launcher")
                    return False

                GLib.idle_add(_ok)
            except Exception as exc:
                GLib.idle_add(lambda e=str(exc): (self._toast(e), self.status_lbl.set_text(f"Import failed: {e}"), False)[2])
            finally:
                GLib.idle_add(lambda: (self._set_busy(False), False)[1])

        self._run_bg(_work)

    def _set_active_account(self, username: str) -> None:
        self.cfg.active_account = username
        save_config(self.paths, self.cfg)
        self._refresh_accounts_ui()

    def _remove_account(self, username: str) -> None:
        if len(self.cfg.accounts) <= 1:
            return
        self.cfg.accounts = [a for a in self.cfg.accounts if a != username]
        self.cfg.msa_accounts.pop(username, None)
        if self.cfg.active_account == username:
            self.cfg.active_account = self.cfg.accounts[0]
        save_config(self.paths, self.cfg)
        self._refresh_accounts_ui()

    # ---------- Mods ----------

    def _on_mod_toggled(self, mod_path: Path) -> bool:
        try:
            toggle_mod(mod_path)
            GLib.idle_add(lambda: (self._refresh_installed_mods(), False)[1])
        except Exception as exc:
            self._toast(str(exc))
        return False

    def _confirm_delete_mod(self, mod: InstalledMod) -> None:
        dlg = Adw.AlertDialog(heading="Delete Mod?", body=f"Move {mod.filename} to the trash?")
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("delete", "Delete")
        dlg.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)

        def _on_resp(_d, resp: str) -> None:
            if resp == "delete":
                self._trash(mod.path)
                self._refresh_installed_mods()

        dlg.connect("response", _on_resp)
        dlg.present(self)

    def _add_local_mod_dialog(self) -> None:
        if self.content_mode == "modpack":
            self._import_mrpack_dialog()
            return
        is_mod = self.content_mode == "mod"
        fd = Gtk.FileDialog(title="Select Mod .jar" if is_mod else "Select Pack .zip")
        flt = Gtk.FileFilter()
        flt.set_name("Minecraft Mod (*.jar)" if is_mod else "Minecraft Pack (*.zip)")
        flt.add_pattern("*.jar" if is_mod else "*.zip")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(flt)
        fd.set_filters(filters)

        def _on_done(dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                gfile = dialog.open_finish(res)
                if gfile and gfile.get_path():
                    dest_dir = self._active_content_dir()
                    if is_mod:
                        add_local_mod(Path(gfile.get_path()), dest_dir)
                    else:
                        add_local_pack(Path(gfile.get_path()), dest_dir)
                    self._refresh_installed_mods()
                    self._toast("Added local file.")
            except GLib.Error:
                pass
            except Exception as exc:
                self._toast(str(exc))

        fd.open(self, None, _on_done)

    def _open_mods_folder(self) -> None:
        if self.content_mode == "modpack":
            self._open_instance_subdir("")
            return
        self._xdg_open(self._active_content_dir())

    def _search_mods_async(self, page: int = 1) -> None:
        prof = self.cfg.active_profile()
        query = self.mod_search_entry.get_text()
        page = max(1, page)
        use_cf = self.content_mode == "mod" and self.mod_source_dd.get_selected() == 1
        sort_idx = self.mod_sort_dd.get_selected()
        sort_by = MOD_SORT_KEYS[sort_idx] if 0 <= sort_idx < len(MOD_SORT_KEYS) else "relevance"
        cat_idx = self.mod_cat_dd.get_selected()
        category = MOD_CAT_KEYS[cat_idx] if 0 <= cat_idx < len(MOD_CAT_KEYS) else "all"
        src_name = "CurseForge" if use_cf else "Modrinth"
        mode = self.content_mode
        mode_lbl = CONTENT_LABELS[mode]
        # Modpacks bring their own Minecraft version, so don't limit them to this profile's
        mc_filter = "" if mode == "modpack" else prof.mc_version
        self._search_generation += 1
        gen = self._search_generation
        self.status_lbl.set_text(f"Searching {src_name} {mode_lbl} (page {page})…")

        def _work() -> None:
            try:
                if mode != "mod":
                    res: ModSearchResult = search_modrinth_content_paged(
                        query, mc_filter, project_type=mode, page=page, page_size=20, sort_by=sort_by
                    )
                elif use_cf:
                    res = search_curseforge_paged(
                        query, prof.mc_version, prof.loader, page=page, page_size=20, sort_by=sort_by
                    )
                else:
                    res = search_modrinth_paged(
                        query, prof.mc_version, prof.loader, page=page, page_size=20, sort_by=sort_by, category=category
                    )

                def _apply() -> bool:
                    if gen != self._search_generation:
                        return False  # a newer search has started
                    self.modrinth_hits = res.hits
                    self.mod_search_page = res.page
                    self.mod_search_total_pages = res.total_pages
                    self.mod_search_total_hits = res.total_hits
                    self._populate_modrinth_list()
                    self.status_lbl.set_text(
                        f"{src_name}: page {res.page}/{res.total_pages} ({res.total_hits:,} {mode_lbl}){f' for MC {mc_filter}' if mc_filter else ''}."
                    )
                    return False

                GLib.idle_add(_apply)
            except Exception as exc:
                GLib.idle_add(
                    lambda e=str(exc): (self._toast(e), self.status_lbl.set_text(f"Search failed: {e}"), False)[2]
                )

        self._run_bg(_work)

    def _install_modpack(self, project: str, title: str) -> None:
        def _pack_done(new_prof: Profile) -> None:
            self._refresh_profiles_ui()
            self._refresh_installed_mods()
            self._done_msg(f"Installed '{new_prof.name}' as a new profile (MC {new_prof.mc_version}).", download=True)

        self._start_task(
            f"Installing {title}…",
            lambda: install_modrinth_modpack(project, self.paths, self.cfg, on_progress=self._set_progress, log=self._log),
            _pack_done,
            download=True,
        )

    def _copy_modpack_link(self, hit: ModSearchHit) -> None:
        self.get_clipboard().set(discord_status.modpack_link(self.cfg.friends_server, hit.slug))
        self._toast("Link copied. It opens PiMC Launcher and asks to install the modpack")

    def _ask_for_modpack(self, project: str) -> None:
        """From a link. Any web page can open one, so nothing happens without a yes."""

        def _ask(title: str, about: str) -> bool:
            dlg = Adw.AlertDialog(heading=f"Install {title}?", body=f"{about}\n\nThis modpack comes from Modrinth and gets a profile of its own.")
            dlg.add_response("cancel", "Cancel")
            dlg.add_response("install", "Install")
            dlg.set_response_appearance("install", Adw.ResponseAppearance.SUGGESTED)

            def _answered(_dlg: Any, response: str) -> None:
                if response == "install":
                    if self.is_busy:
                        self._toast("Something is already running. Open the link again when it is done.")
                    else:
                        self._install_modpack(project, title)

            dlg.connect("response", _answered)
            dlg.present(self)
            return False

        def _look() -> None:
            try:
                title, about = modpack_facts(project)
                GLib.idle_add(_ask, title, about)
            except Exception as exc:
                GLib.idle_add(lambda e=str(exc): (self._toast(f"That modpack can't be found: {e}"), False)[1])

        self._run_bg(_look)

    def _install_modrinth_hit(self, hit: ModSearchHit) -> None:
        if self.is_busy:
            self._toast("Please wait for the current task to finish.")
            return
        prof = self.cfg.active_profile()
        if self.content_mode == "modpack":

            self._install_modpack(hit.project_id, hit.title)
            return
        if self.content_mode != "mod":
            dest_dir = self._active_content_dir()
            self._set_busy(True)
            self._set_progress(0, 1, f"Installing {hit.title}…")

            def _work_pack() -> None:
                try:
                    install_modrinth_pack(hit.project_id, dest_dir, prof.mc_version, log=self._log)
                    self._set_progress(1, 1, f"Installed {hit.title}.")
                    GLib.idle_add(lambda: (self._refresh_installed_mods(), self._downloaded(f"Installed {hit.title}"), False)[2])
                except Exception as exc:
                    GLib.idle_add(lambda e=str(exc): (self._download_failed(e), self.status_lbl.set_text(f"Error: {e}"), False)[2])
                finally:
                    GLib.idle_add(lambda: (self._set_busy(False), False)[1])

            self._run_bg(_work_pack)
            return

        if prof.loader not in SUPPORTED_MOD_LOADERS:
            self._toast("Switch profile Modloader to Fabric, Quilt, NeoForge, or Forge to install mods.")
            return
        mods_dir = self.paths.game_dir(prof) / "mods"
        self._set_busy(True)
        self._set_progress(0, 1, f"Installing {hit.title}…")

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
                GLib.idle_add(lambda: (self._refresh_installed_mods(), self._downloaded(f"Installed {hit.title}"), False)[2])
            except Exception as exc:
                GLib.idle_add(lambda e=str(exc): (self._download_failed(e), self.status_lbl.set_text(f"Error: {e}"), False)[2])
            finally:
                GLib.idle_add(lambda: (self._set_busy(False), False)[1])

        self._run_bg(_work)

    def _install_pi_pack(self) -> None:
        prof = self.cfg.active_profile()
        if prof.loader not in SUPPORTED_MOD_LOADERS:
            self._toast("Pi FPS Pack requires Fabric, Quilt, or NeoForge modloader.")
            return
        mods_dir = self.paths.game_dir(prof) / "mods"
        self._set_busy(True)
        self._set_progress(0, 1, "Installing the FPS pack…")

        def _work() -> None:
            try:
                files = install_pi_performance_pack(mods_dir, prof.mc_version, prof.loader, log=self._log)
                self._set_progress(1, 1, f"Pi FPS Pack ready ({len(files)} file(s)).")
                GLib.idle_add(lambda: (self._refresh_installed_mods(), self._downloaded("Pi FPS Pack installed!"), False)[2])
            except Exception as exc:
                GLib.idle_add(lambda e=str(exc): (self._download_failed(e), False)[1])
            finally:
                GLib.idle_add(lambda: (self._set_busy(False), False)[1])

        self._run_bg(_work)

    def _check_mod_updates_async(self, silent: bool = False) -> None:
        prof = self.cfg.active_profile()
        if prof.loader not in SUPPORTED_MOD_LOADERS:
            self.mod_updates.clear()
            self._refresh_installed_mods()
            return
        mods_dir = self.paths.game_dir(prof) / "mods"
        if not list_installed_mods(mods_dir):
            self.mod_updates.clear()
            self._refresh_installed_mods()
            return
        if not silent:
            self.status_lbl.set_text("Checking Modrinth for mod updates…")

        def _work() -> None:
            try:
                updates = check_mod_updates(mods_dir, prof.mc_version, prof.loader)
            except Exception as exc:
                if not silent:
                    GLib.idle_add(lambda e=str(exc): (self._toast(f"Update check failed: {e}"), False)[1])
                return

            def _apply() -> bool:
                if self.cfg.active_profile().id == prof.id:
                    self.mod_updates = updates
                    self._refresh_installed_mods()
                    n = len(updates)
                    if not silent:
                        msg = f"{n} mod update(s) available." if n else "All mods are up to date."
                        self.status_lbl.set_text(msg)
                        self._toast(msg)
                return False

            GLib.idle_add(_apply)

        self._run_bg(_work)

    def _update_single_mod_async(self, info: ModUpdateInfo) -> None:
        self._set_busy(True)
        self._set_progress(0, 1, f"Updating {info.mod.display_name}…")

        def _work() -> None:
            try:
                update_mod(info, log=self._log)
                self._set_progress(1, 1, f"Updated {info.mod.display_name} to {info.new_version_number}.")

                def _done() -> bool:
                    self.mod_updates.pop(info.mod.path, None)
                    self._refresh_installed_mods()
                    self._downloaded(f"Updated to {info.new_version_number}")
                    return False

                GLib.idle_add(_done)
            except Exception as exc:
                GLib.idle_add(lambda e=str(exc): (self._download_failed(e), self.status_lbl.set_text(f"Error: {e}"), False)[2])
            finally:
                GLib.idle_add(lambda: (self._set_busy(False), False)[1])

        self._run_bg(_work)

    def _update_all_mods_async(self) -> None:
        prof = self.cfg.active_profile()
        if prof.loader not in SUPPORTED_MOD_LOADERS:
            return
        mods_dir = self.paths.game_dir(prof) / "mods"
        self._set_busy(True)
        self._set_progress(0, 1, "Updating all mods…")

        def _work() -> None:
            try:
                try:
                    snap = create_snapshot(self.paths, prof, label="pre-mod-update")
                    self._log(f"Auto-snapshot saved ({snap.file_count} files, {snap.new_objects} new objects).")
                except Exception as snap_exc:
                    self._log(f"Pre-update snapshot skipped: {snap_exc}")
                updated = update_all_mods(mods_dir, prof.mc_version, prof.loader, log=self._log)
                self._set_progress(1, 1, f"Updated {len(updated)} mod(s).")

                def _done() -> bool:
                    self.mod_updates.clear()
                    self._refresh_installed_mods()
                    self._downloaded(f"Updated {len(updated)} mod(s).")
                    return False

                GLib.idle_add(_done)
            except Exception as exc:
                GLib.idle_add(lambda e=str(exc): (self._download_failed(e), self.status_lbl.set_text(f"Error: {e}"), False)[2])
            finally:
                GLib.idle_add(lambda: (self._set_busy(False), False)[1])

        self._run_bg(_work)

    # ---------- Versions & Launch ----------

    def _task_load_manifest(self, force: bool) -> None:
        try:
            vers = get_version_manifest(self.paths, force_refresh=force)

            def _apply() -> bool:
                self.manifest_versions = vers
                self._refresh_mc_version_dropdown()
                self.status_lbl.set_text(f"Loaded {len(vers)} Minecraft versions.")
                return False

            GLib.idle_add(_apply)
        except Exception as exc:
            self._log(f"Manifest fetch failed: {exc}")

    def _install_selected_version(self, loader: str) -> None:
        row = self.versions_listbox.get_selected_row()
        mc_ver = getattr(row, "_version_id", None) if row else None
        if not mc_ver:
            self._toast("Select a Minecraft version from the list first.")
            return
        self._set_busy(True)

        def _work() -> None:
            try:
                vid = mc_ver
                if loader in SUPPORTED_MOD_LOADERS:
                    self._set_progress(0, 1, f"Installing {loader} for {mc_ver}…")
                    vid = install_loader_version(self.paths, loader, mc_ver, log=self._log)
                install_and_prepare(self.paths, vid, on_progress=self._set_progress, log=self._log)
                self._set_progress(1, 1, f"Installed {vid}.")
                GLib.idle_add(lambda: (self._refresh_installed_versions(), self._downloaded(f"Installed {vid}"), False)[2])
            except Exception as exc:
                GLib.idle_add(lambda e=str(exc): (self._download_failed(e), self.status_lbl.set_text(f"Error: {e}"), False)[2])
            finally:
                GLib.idle_add(lambda: (self._set_busy(False), False)[1])

        self._run_bg(_work)

    def _ensure_java(self, prof: Profile, required: int) -> None:
        """Download Java automatically when the system has none new enough for this version."""
        if prof.java_path or (prof.x86_wrapper or "off") != "off":
            return
        best = pick_best_java(required)
        major = java_major_of(best) if best else None
        if best and (major is None or major >= required):
            return
        self._log(f"This version needs Java {required}, which isn't installed. Downloading it…")
        install_native_java(self.paths, required, on_progress=self._set_progress, log=self._log)
        GLib.idle_add(lambda: (self._reload_java_list(), False)[1])

    def _on_play_clicked(
        self,
        quick_play_server: str = "",
        quick_play_world: str = "",
        friend: str = "",
        flags: Sequence[str] = (),
        visiting: Optional[Dict[str, str]] = None,
    ) -> None:
        if self.is_busy or self.game_process is not None:
            return
        self._save_current_profile(show_toast=False)
        prof = self.cfg.active_profile()
        acc = self.cfg.resolve_account()
        self._set_busy(True)
        self._last_run_logs = []
        self._stop_requested = False
        self.stack.set_visible_child_name("accounts")
        acct_tag = "Microsoft" if acc.is_microsoft else "Offline"
        qp_note = f" -> Direct Jump: {quick_play_server}" if quick_play_server else ""
        if quick_play_world:
            qp_note = f" -> World: {quick_play_world}"
        self._log(f"--- Launching {prof.name} as {acc.username} [{acct_tag}] (UUID {acc.uuid_str}){qp_note} ---")

        jvm_flags = [*launch_flags(self.cfg, friend, self.paths.root), *flags]

        def _work() -> None:
            try:
                nonlocal acc
                if acc.can_refresh and acc.is_expired():
                    self._set_progress(0, 1, f"Refreshing Microsoft token for {acc.username}…")
                    try:
                        acc = ensure_fresh_account(self.paths, self.cfg, username=acc.username, log=self._log)
                    except OSError as net_exc:
                        if isinstance(net_exc, urllib.error.HTTPError):
                            raise
                        self._log(f"No connection to Microsoft ({net_exc}). Singleplayer still works.")
                    GLib.idle_add(lambda: (self._refresh_accounts_ui(), False)[1])

                # Lightweight deduplicated pre-launch snapshot (only copies changed files)
                try:
                    snap = create_snapshot(self.paths, prof, label="pre-launch")
                    if snap.new_objects > 0:
                        self._log(f"Snapshot: backed up {snap.new_objects} changed file(s) ({snap.file_count} total).")
                    if self.cfg.keep_auto_snapshots > 0:
                        prune_auto_snapshots(self.paths, self.cfg.keep_auto_snapshots, prof)
                except Exception as snap_exc:
                    self._log(f"Warning: pre-launch snapshot failed: {snap_exc}")

                # Fast pre-launch mod dependency & conflict scan
                if prof.loader in SUPPORTED_MOD_LOADERS:
                    try:
                        scan = scan_mods_folder(self.paths.game_dir(prof) / "mods", prof.mc_version, prof.loader)
                        if scan.issue_count > 0:
                            self._log(
                                f"Warning: Mod scanner found {len(scan.duplicates)} duplicate(s), "
                                f"{len(scan.missing_deps)} missing dep(s), "
                                f"{len(scan.version_mismatches)} version mismatch(es). "
                                "Use 'Scan & Fix' in the Mods tab if the game fails to start."
                            )
                    except Exception:
                        pass

                began = time.monotonic()
                vid = prof.version_id
                if prof.loader in SUPPORTED_MOD_LOADERS:
                    if not prof.loader_version or not is_loader_installed(self.paths, vid):
                        self._set_progress(0, 1, f"Resolving {prof.loader} for {prof.mc_version}…")
                        vid = install_loader_version(
                            self.paths, prof.loader, prof.mc_version, prof.loader_version, log=self._log
                        )
                        extracted = extract_loader_version(prof.loader, prof.mc_version, vid)
                        if extracted:
                            prof.loader_version = extracted
                            save_config(self.paths, self.cfg)

                target_arch = "x86_64" if (prof.x86_wrapper or "off") != "off" else None
                if target_arch:
                    self._log(f"x86_64 Compatibility Mode: preparing Linux x86_64 natives ({prof.x86_wrapper})…")
                prepared = install_and_prepare(
                    self.paths,
                    vid,
                    on_progress=self._set_progress,
                    log=self._log,
                    target_arch=target_arch,
                )
                self._ensure_java(prof, prepared.java_major_required)
                if time.monotonic() - began > LONG_DOWNLOAD:
                    text = f"{prof.name} is downloaded"
                    GLib.idle_add(lambda: (self.tell("downloads", "download", text, "Minecraft starts now", toast=False), False)[1])
                if quick_play_server and not flags:
                    jvm_flags.extend(self._known_mods(prof, quick_play_server))
                prof.last_played = int(time.time())
                save_config(self.paths, self.cfg)
                overlay = discord_status.overlay() if self.cfg.discord_overlay else ""
                if overlay:
                    self._log("Discord is running and can show its overlay in the game.")
                hide_game, x11 = self.cfg.discord and not overlay, overlay == "x11"
                after_game.run_hooks(self.paths, prof, "start", self._log)
                if self.cfg.auto_close:
                    detached = launch_minecraft(
                        self.paths,
                        prof,
                        acc,
                        prepared,
                        detach=True,
                        quick_play_server=quick_play_server,
                        quick_play_world=quick_play_world,
                        extra_jvm=jvm_flags,
                        hide_game=hide_game,
                        x11=x11,
                    )

                    priority.start_helper(launch_command(LAUNCHER_PY), detached.pid, prof.priority, prof.gamemode, child_env())
                    if after_game.wanted(self.paths, self.cfg, prof):
                        after_game.start_helper(launch_command(LAUNCHER_PY), detached.pid, prof, time.time(), self.paths.root)
                    log_file = self.paths.game_dir(prof) / "logs" / "launcher-launch.log"
                    if self.cfg.loading_window:
                        LoadingWindow(launch_command(LAUNCHER_PY), detached.pid, child_env(), log_file)
                    if self.cfg.background:
                        self._run_bg(self._watch_game, detached.pid, prof.mc_version, log_file)
                    elif self.cfg.discord:
                        discord_status.start_helper(launch_command(LAUNCHER_PY), detached.pid, self.discord_since, prof.mc_version, log_file, child_env())

                    def _quit_app() -> bool:
                        if self.cfg.background:
                            self._set_busy(False)
                            self.progress_bar.set_fraction(0.0)
                            self.status_lbl.set_text("Ready")
                            self._hide()
                            return False
                        app = self.get_application()
                        if app is not None:
                            app.quit()
                        else:
                            self.close()
                        return False

                    GLib.idle_add(_quit_app)
                    return

                began_at = self._session_start_ts = time.time()
                proc = start_game(self.paths, prof, acc, prepared, quick_play_server, quick_play_world, jvm_flags, hide_game, x11)
                loading = LoadingWindow(launch_command(LAUNCHER_PY), proc.pid, child_env()) if self.cfg.loading_window else None
                self._log(f"Java: {proc.args[0]} | Main: {prepared.resolved_json.get('mainClass')}")

                def _started() -> bool:
                    self.game_process, self.played, self.visiting = proc, prof, visiting or {}
                    self.play_btn.set_label("Running…")
                    self.play_btn.set_sensitive(False)
                    self.stop_btn.set_visible(True)
                    self.status_lbl.set_text("Minecraft is running!")
                    return False

                GLib.idle_add(_started)

                self._run_bg(self._boost, prof, proc.pid)
                place = self.game_place = discord_status.Place()
                listener = self.listener = world_mods.Listener()
                asks_itself = prof.pi_client and not pi_client.unavailable_reason(prof.loader, prof.mc_version)

                def _sent_away(count: int) -> bool:
                    if len(listener.ids) == count:  # the last of many lines
                        self._run_bg(self._server_needs_mods, prof, listener.address, list(listener.ids))
                    return False

                if proc.stdout is not None:
                    for line in proc.stdout:
                        clean = line.rstrip("\n")
                        place.feed(clean)
                        if loading:
                            loading.feed(clean)
                        if prof.loader in ("fabric", "quilt") and listener.feed(clean) and not listener.is_friend and not asks_itself:
                            GLib.timeout_add(1500, _sent_away, len(listener.ids))
                        self._last_run_logs.append(clean)
                        if len(self._last_run_logs) > 1500:
                            self._last_run_logs = self._last_run_logs[-1200:]
                        self._log(clean)
                if loading:
                    loading.close()
                rc = proc.wait()
                if self.booster is not None:
                    self.booster.stop()
                elapsed = max(0, int(time.time() - self._session_start_ts))
                if elapsed >= 5:
                    prof.playtime_seconds += elapsed
                    save_config(self.paths, self.cfg)

                def _exited() -> bool:
                    self.game_process = self.booster = None
                    self._show_priority()
                    self.play_btn.set_label("Play")
                    self.stop_btn.set_visible(False)
                    self._set_busy(False)
                    self.progress_bar.set_fraction(0.0)
                    self._refresh_profiles_ui()
                    self.status_lbl.set_text(f"Minecraft exited with code {rc}.")
                    if self.stack.get_visible_child_name() == "worlds":
                        self._refresh_worlds_page()
                    if rc != 0 and not self._stop_requested:
                        self._diagnose_crash_action(auto_from_exit=True)
                    return False

                GLib.idle_add(_exited)
                if after_game.wanted(self.paths, self.cfg, prof):
                    helper = after_game.start_helper(launch_command(LAUNCHER_PY), 0, prof, began_at, self.paths.root, rc)
                    failed = helper.wait()
                    for line in after_game.log_file(self.paths, prof).read_text(encoding="utf-8").splitlines():
                        self._log(line)
                    if failed:
                        GLib.idle_add(lambda: (self._toast("A world could not be backed up. The log says why."), False)[1])
            except Exception as exc:
                def _err(msg: str = str(exc)) -> bool:
                    self.game_process = None
                    self.play_btn.set_label("Play")
                    self.stop_btn.set_visible(False)
                    self._set_busy(False)
                    self.status_lbl.set_text(f"Error: {msg}")
                    self._toast(msg)
                    self.tell("downloads", "download", "Minecraft could not start", msg, toast=False)
                    return False

                GLib.idle_add(_err)

        self._run_bg(_work)

    def _watch_game(self, pid: int, version: str, log: Path) -> None:
        """A game that was started on its own, for Discord."""
        self.left_alone_pid, self.left_alone = pid, version

        def _at(place: str) -> None:
            self.game_place.now = place

        try:
            discord_status.follow(pid, log, discord_status.alive, _at)
        except OSError:
            pass
        self.left_alone = ""

    def join_server(self, profile: Profile, address: str) -> None:
        if self.is_busy or self.game_process is not None:
            self._toast("Please wait for the current task to finish.")
            return
        self._switch_profile(profile.id)
        self._on_play_clicked(quick_play_server=address)

    # ------------------------------------------------------------------
    # Servers Tab (Live Server Status & Direct Jump)
    # ------------------------------------------------------------------

    def _build_servers_page(self) -> Gtk.Widget:
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, wide_handle=True)
        paned.set_shrink_start_child(False)
        paned.set_shrink_end_child(False)
        paned.set_position(470)

        # Left: Bookmarked Servers
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        left.set_size_request(360, -1)
        left.set_margin_top(14)
        left.set_margin_bottom(14)
        left.set_margin_start(14)
        left.set_margin_end(10)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        lbl = Gtk.Label(label="My Servers (Direct Jump)", xalign=0.0, hexpand=True)
        lbl.add_css_class("heading")
        hdr.append(lbl)

        ref_btn = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Refresh all server statuses")
        ref_btn.connect("clicked", lambda _b: self._refresh_servers_async())
        hdr.append(ref_btn)

        add_btn = Gtk.Button(label="Add Server")
        add_btn.add_css_class("suggested-action")
        add_btn.connect("clicked", lambda _b: self._add_server_dialog())
        hdr.append(add_btn)
        left.append(hdr)

        sw = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.servers_listbox = Gtk.ListBox()
        self.servers_listbox.add_css_class("boxed-list")
        self.servers_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        sw.set_child(self.servers_listbox)
        left.append(sw)
        paned.set_start_child(left)

        # Right: Public Server Browser (toggleable in Settings)
        self.server_browser_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.server_browser_box.set_size_request(360, -1)
        self.server_browser_box.set_margin_top(14)
        self.server_browser_box.set_margin_bottom(14)
        self.server_browser_box.set_margin_start(10)
        self.server_browser_box.set_margin_end(14)

        bhdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        blbl = Gtk.Label(label="Server Browser", xalign=0.0, hexpand=True)
        blbl.add_css_class("heading")
        bhdr.append(blbl)
        self.srv_cat_model = Gtk.StringList.new(list(SERVER_CATEGORIES))
        self.srv_cat_dd = Gtk.DropDown(model=self.srv_cat_model, tooltip_text="Filter by category")
        self.srv_cat_dd.connect("notify::selected", lambda _d, _p: self._populate_server_browser())
        bhdr.append(self.srv_cat_dd)
        self.server_browser_box.append(bhdr)

        self.srv_search_entry = Gtk.SearchEntry(placeholder_text="Search servers (Hypixel, SMP, PvP, RPG)…")
        self.srv_search_entry.connect("search-changed", lambda _e: self._populate_server_browser())
        self.server_browser_box.append(self.srv_search_entry)

        sw_b = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.server_browser_listbox = Gtk.ListBox()
        self.server_browser_listbox.add_css_class("boxed-list")
        self.server_browser_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        sw_b.set_child(self.server_browser_listbox)
        self.server_browser_box.append(sw_b)

        paned.set_end_child(self.server_browser_box)
        return paned

    def _populate_server_browser(self) -> None:
        self._clear_listbox(self.server_browser_listbox)
        query = self.srv_search_entry.get_text().strip()
        cat_idx = self.srv_cat_dd.get_selected()
        cat = SERVER_CATEGORIES[cat_idx] if 0 <= cat_idx < len(SERVER_CATEGORIES) else "All"
        hits = filter_browser_servers(query=query, category=cat)
        bookmarked = {s.get("address", "").lower() for s in self.cfg.servers}

        if not hits:
            self.server_browser_listbox.append(
                Adw.ActionRow(title="No matching servers", subtitle="Try a different search or category")
            )
            return

        for srv in hits:
            st = self._server_statuses.get(srv.address)
            if st is None:
                badge_txt = srv.category
            elif st.online:
                badge_txt = f"{st.players_online:,} online • {st.ping_ms} ms"
            else:
                badge_txt = f"{srv.category} • Offline"

            row = Adw.ActionRow(
                title=_esc(srv.name),
                subtitle=_esc(f"{srv.description} • {srv.address} ({srv.version_hint})"),
            )
            badge = Gtk.Label(label=badge_txt, valign=Gtk.Align.CENTER)
            badge.add_css_class("caption")
            if st is not None and st.online:
                badge.add_css_class("accent")
            else:
                badge.add_css_class("dim-label")
            row.add_suffix(badge)

            if srv.address.lower() in bookmarked:
                bm_btn = Gtk.Button(label="Saved", valign=Gtk.Align.CENTER, sensitive=False)
                bm_btn.add_css_class("flat")
            else:
                bm_btn = Gtk.Button(icon_name="bookmark-new-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Bookmark server")
                bm_btn.add_css_class("flat")
                bm_btn.connect("clicked", lambda _b, s=srv: self._bookmark_browser_server(s))
            row.add_suffix(bm_btn)

            join_btn = Gtk.Button(label="Join", valign=Gtk.Align.CENTER)
            join_btn.add_css_class("suggested-action")
            join_btn.connect(
                "clicked",
                lambda _b, s=srv: self._direct_jump_server(
                    {"name": s.name, "address": s.address, "profile_id": self.cfg.active_profile_id}
                ),
            )
            row.add_suffix(join_btn)
            self.server_browser_listbox.append(row)

    def _bookmark_browser_server(self, srv: BrowserServer) -> None:
        self.cfg.servers.append(
            {"name": srv.name, "address": srv.address, "profile_id": self.cfg.active_profile_id}
        )
        save_config(self.paths, self.cfg)
        self._populate_servers_list()
        self._populate_server_browser()
        self._toast(f"Bookmarked '{srv.name}'")

    def _open_mod_universe(self) -> None:
        prof = self.cfg.active_profile()
        mods_dir = self.paths.game_dir(prof) / "mods"
        self.mod_universe.load_mods(mods_dir, prof.mc_version, prof.loader)
        self.mods_view_stack.set_visible_child_name("universe")

    def _apply_feature_toggles(self) -> None:
        self.server_browser_box.set_visible(self.cfg.enable_server_browser)
        self.world_preview_group.set_visible(self.cfg.enable_world_preview)
        self.universe_btn.set_visible(self.cfg.enable_mod_universe and self.content_mode == "mod")
        if not self.cfg.enable_mod_universe:
            self.mods_view_stack.set_visible_child_name("list")
        self.skin_viewer.set_wavy_cape_enabled(self.cfg.enable_wavy_cape)

    def _open_loading_picker(self, on_chosen: Callable[[str], None]) -> None:
        """What Pi Client and the window before it show while the game loads."""
        painter = Painter()
        if not painter.ready:
            self._toast("Pi Client is not included in this copy. Run packaging/build_client.py to build it.")
            return

        def _choose(name: str) -> None:
            try:
                choose(self.paths.root, name)
            except OSError as exc:
                self._toast(f"Could not save it: {exc}")
                return
            on_chosen(name)

        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar())
        view.set_content(Picker(painter, chosen(self.paths.root), _choose))
        Adw.Dialog(title="Loading Animation", child=view, content_width=700, content_height=760).present(self)

    def _open_settings_dialog(self) -> None:
        dlg = Adw.AlertDialog(
            heading="Launcher Settings",
            body="Toggle optional visual features and launcher behavior:",
        )
        grp = Adw.PreferencesGroup()

        notes = Adw.ExpanderRow(title="Notifications", subtitle="Choose what the launcher tells you about")
        note_rows = {}
        for kind, (title, about) in KINDS.items():
            note_rows[kind] = Adw.SwitchRow(title=title, subtitle=about, active=kind not in self.cfg.notify_off)
            notes.add_row(note_rows[kind])
        grp.add(notes)

        sw_bg = Adw.SwitchRow(
            title="Keep Running in the Background",
            subtitle="Closing the window only hides it, so you still get notifications. An icon in the bar shows that it runs.",
            active=self.cfg.background,
        )
        grp.add(sw_bg)
        at_login = starts_at_login()
        sw_login = Adw.SwitchRow(
            title="Start at Login", subtitle="Starts hidden in the background", active=self.cfg.background and at_login
        )
        sw_bg.bind_property("active", sw_login, "sensitive", GObject.BindingFlags.SYNC_CREATE)
        grp.add(sw_login)
        quit_row = Adw.ActionRow(title="Quit Launcher", subtitle="Ends it, also in the background (Ctrl+Q)")
        quit_btn = Gtk.Button(label="Quit", valign=Gtk.Align.CENTER)
        quit_btn.connect("clicked", lambda _b: (dlg.close(), self.quit_launcher()))
        quit_row.add_suffix(quit_btn)
        grp.add(quit_row)

        if sys.platform == "linux":
            cam_row = Adw.ActionRow(title="Game Camera as a Webcam")
            cam_btn = Gtk.Button(label="Set Up", valign=Gtk.Align.CENTER)
            cam_row.add_suffix(cam_btn)
            grp.add(cam_row)

            def _show_webcam() -> None:
                ready = bool(webcam.loopback())
                cam_btn.set_visible(not ready and webcam.can_set_up())
                cam_row.set_subtitle(_esc(webcam.about(ready)))

            def _set_up_webcam(_b: Gtk.Button) -> None:
                cam_btn.set_sensitive(False)
                cam_row.set_subtitle("Installing. This takes a few minutes…")

                def _done(text: str) -> bool:
                    cam_btn.set_sensitive(True)
                    _show_webcam()
                    if text:
                        cam_row.set_subtitle(_esc(text))
                    return False

                threading.Thread(target=lambda: GLib.idle_add(_done, webcam.set_up()), daemon=True).start()

            cam_btn.connect("clicked", _set_up_webcam)
            _show_webcam()

        sw_dc = Adw.SwitchRow(
            title="Discord Status",
            subtitle="Discord and Legcord show what you do here, instead of only Minecraft. A public party gets a button to join. Never which server you are on.",
            active=self.cfg.discord,
        )
        grp.add(sw_dc)

        sw_do = Adw.SwitchRow(
            title="Discord Overlay",
            subtitle="Discord's own overlay shows in the game. Needs Discord's new app, open before the game starts. Discord may then also show Minecraft as a second status.",
            active=self.cfg.discord_overlay,
        )
        if sys.platform.startswith("linux"):
            grp.add(sw_do)

        sw_sb = Adw.SwitchRow(
            title="Server Browser",
            subtitle="Show public Minecraft server browser alongside your bookmarked servers",
        )
        sw_sb.set_active(self.cfg.enable_server_browser)
        grp.add(sw_sb)

        sw_wp = Adw.SwitchRow(
            title="3D World Preview",
            subtitle="Show interactive 3D voxel world preview (Roblox Studio WASD/drag camera) in Play tab",
        )
        sw_wp.set_active(self.cfg.enable_world_preview)
        grp.add(sw_wp)

        sw_mu = Adw.SwitchRow(
            title="Mod Universe Galaxy",
            subtitle="Enable interactive galaxy map of installed mods, dependencies and conflicts",
        )
        sw_mu.set_active(self.cfg.enable_mod_universe)
        grp.add(sw_mu)

        sw_wc = Adw.SwitchRow(
            title="Wavy Cape Wind",
            subtitle="Animate the 3D player cape with WaveyCapes-style ripples and wind",
        )
        sw_wc.set_active(self.cfg.enable_wavy_cape)
        grp.add(sw_wc)

        sw_ac = Adw.SwitchRow(
            title="Auto-Close Launcher on Start",
            subtitle="Close PiMC Launcher automatically after Minecraft starts",
        )
        sw_ac.set_active(self.cfg.auto_close)
        grp.add(sw_ac)

        load_row = Adw.ActionRow(title="Loading Animation", subtitle=_esc(STYLES[chosen(self.paths.root)][0]))
        load_btn = Gtk.Button(label="Choose…", valign=Gtk.Align.CENTER)
        load_btn.connect("clicked", lambda _b: self._open_loading_picker(lambda name: load_row.set_subtitle(_esc(STYLES[name][0]))))
        load_row.add_suffix(load_btn)
        grp.add(load_row)

        spin = Adw.SpinRow(
            title="Automatic Snapshots to Keep",
            subtitle="Per profile, cleaned up at launch. 0 keeps them all. Manual snapshots are never deleted.",
            adjustment=Gtk.Adjustment(
                value=self.cfg.keep_auto_snapshots, lower=0, upper=200, step_increment=1, page_increment=10
            ),
        )
        grp.add(spin)

        copies = Adw.ExpanderRow(title="Backups on Another Drive", subtitle=_esc(self.cfg.backup_to or "Off"))
        place_row = Adw.EntryRow(title="Folder, or name:folder for rclone", text=self.cfg.backup_to)
        folder_btn = Gtk.Button(icon_name="folder-open-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Choose a folder")
        folder_btn.add_css_class("flat")
        place_row.add_suffix(folder_btn)
        copies.add_row(place_row)
        keep_row = Adw.SpinRow(
            title="Copies to Keep",
            subtitle="Of each world. 0 keeps them all.",
            adjustment=Gtk.Adjustment(value=self.cfg.backup_keep, lower=0, upper=100, step_increment=1, page_increment=10),
        )
        copies.add_row(keep_row)
        test_row = Adw.ActionRow(title="After each game", subtitle="Worlds you played in are zipped and copied there")
        test_btn = Gtk.Button(label="Check", valign=Gtk.Align.CENTER)
        test_row.add_suffix(test_btn)
        copies.add_row(test_row)
        grp.add(copies)

        def _folder_chosen(fd: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                chosen_folder = fd.select_folder_finish(res)
            except GLib.Error:
                return
            if chosen_folder is not None and chosen_folder.get_path():
                place_row.set_text(chosen_folder.get_path())

        folder_btn.connect("clicked", lambda _b: Gtk.FileDialog(title="Folder for Backups").select_folder(self, None, _folder_chosen))

        def _check_place(_b: Gtk.Button) -> None:
            place = place_row.get_text().strip()
            test_btn.set_sensitive(False)

            def _told(text: str) -> bool:
                test_btn.set_sensitive(True)
                test_row.set_subtitle(_esc(text))
                return False

            def _work() -> None:
                try:
                    if not place:
                        raise after_game.BackupError("No place is set, so nothing is copied")
                    after_game.check_place(place)
                    text = "That works"
                except (after_game.BackupError, OSError) as exc:
                    text = str(exc)
                GLib.idle_add(_told, text)

            self._run_bg(_work)

        test_btn.connect("clicked", _check_place)

        scripts_row = Adw.ActionRow(title="Start and Stop Scripts", subtitle="Your own commands before and after a game")
        scripts_btn = Gtk.Button(label="Open Folder", valign=Gtk.Align.CENTER)
        scripts_btn.connect("clicked", lambda _b: self._xdg_open(str(after_game.prepare_hooks(self.paths, self.cfg.active_profile()))))
        scripts_row.add_suffix(scripts_btn)
        grp.add(scripts_row)

        storage_row = Adw.ActionRow(title="Storage", subtitle="See what uses space and free some")
        storage_btn = Gtk.Button(label="Storage…", valign=Gtk.Align.CENTER)
        storage_btn.connect("clicked", lambda _b: (dlg.close(), self._open_storage_dialog()))
        storage_row.add_suffix(storage_btn)
        grp.add(storage_row)

        sw_up = Adw.SwitchRow(
            title="Check for Updates at Startup",
            subtitle=f"Version {__version__}. Looks for new releases on GitHub.",
        )
        sw_up.set_active(self.cfg.check_updates)
        grp.add(sw_up)

        update_row = Adw.ActionRow(title="Launcher Update")
        update_btn = Gtk.Button(label="Check Now", valign=Gtk.Align.CENTER)
        update_btn.connect("clicked", lambda _b: (dlg.close(), self._check_launcher_update(silent=False)))
        update_row.add_suffix(update_btn)
        grp.add(update_row)

        dlg.set_extra_child(grp)
        dlg.add_response("close", "Save & Close")
        dlg.set_response_appearance("close", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("close")

        def _on_resp(_d, _resp: str) -> None:
            self.cfg.enable_server_browser = sw_sb.get_active()
            self.cfg.enable_world_preview = sw_wp.get_active()
            self.cfg.enable_mod_universe = sw_mu.get_active()
            self.cfg.enable_wavy_cape = sw_wc.get_active()
            self.cfg.auto_close = sw_ac.get_active()
            self.cfg.keep_auto_snapshots = int(spin.get_value())
            self.cfg.backup_to = place_row.get_text().strip()
            self.cfg.backup_keep = int(keep_row.get_value())
            self.cfg.check_updates = sw_up.get_active()
            self.cfg.background = sw_bg.get_active()
            self.cfg.discord = sw_dc.get_active()
            self.cfg.discord_overlay = sw_do.get_active()
            login = self.cfg.background and sw_login.get_active()
            if login != at_login:
                try:
                    start_at_login(login, LAUNCHER_PY)
                except (OSError, subprocess.TimeoutExpired) as exc:
                    GLib.idle_add(lambda e=str(exc): (self._toast(f"Could not change Start at Login: {e}"), False)[1])
            self.cfg.notify_off = [kind for kind, row in note_rows.items() if not row.get_active()]
            self._updating_ui = True
            try:
                self.auto_close_row.set_active(self.cfg.auto_close)
            finally:
                self._updating_ui = False
            save_config(self.paths, self.cfg)
            self._apply_feature_toggles()
            self._toast("Settings saved")

        dlg.connect("response", _on_resp)
        dlg.present(self)

    # ------------------------------------------------------------------
    # Launcher updates
    # ------------------------------------------------------------------

    def _check_launcher_update(self, silent: bool) -> None:
        def _done(update: Optional[Update], error: str) -> bool:
            if error:
                if not silent:
                    self._toast(f"Could not check for updates: {error}")
            elif update is None:
                self.update_banner.set_revealed(False)
                if not silent:
                    self._toast(f"PiMC Launcher {__version__} is the newest version.")
            elif not silent or update.version != self.cfg.skipped_update:
                self._launcher_update = update
                self.update_banner.set_title(f"PiMC Launcher {update.version} is available")
                self.update_banner.set_revealed(True)
                if not silent:
                    self._open_update_dialog()
            return False

        def _work() -> None:
            try:
                update = check_for_update(install_kind(LAUNCHER_PY))
            except Exception as exc:
                self._log(f"Update check failed: {exc}")
                GLib.idle_add(_done, None, str(exc))
            else:
                GLib.idle_add(_done, update, "")

        if not silent:
            self._toast("Checking for updates…")
        self._run_bg(_work)

    def _open_update_dialog(self) -> None:
        update = self._launcher_update
        if update is None:
            return
        kind = install_kind(LAUNCHER_PY)
        can_install = bool(update.file_url)
        size = f" Download size: {format_size(update.size)}." if can_install else ""
        how = {"deb": " Your password is needed to install it."}.get(kind, "") if can_install else ""
        dlg = Adw.AlertDialog(
            heading=f"Update to {update.version}?",
            body=f"You have version {__version__}.{size}{how} Your profiles and worlds are not affected.",
        )
        dlg.add_response("later", "Later")
        dlg.add_response("skip", "Skip This Version")
        dlg.add_response("page", "What's New")
        if can_install:
            dlg.add_response("install", "Update Now")
            dlg.set_response_appearance("install", Adw.ResponseAppearance.SUGGESTED)
            dlg.set_default_response("install")
        dlg.set_close_response("later")

        def _on_resp(_d: Adw.AlertDialog, resp: str) -> None:
            if resp == "install":
                self._install_launcher_update(update, kind)
            elif resp == "page":
                self._xdg_open(update.page_url)
            elif resp == "skip":
                self.cfg.skipped_update = update.version
                save_config(self.paths, self.cfg)
                self.update_banner.set_revealed(False)

        dlg.connect("response", _on_resp)
        dlg.present(self)

    def _install_launcher_update(self, update: Update, kind: str) -> None:
        def _work() -> str:
            try:
                install_update(update, kind, self.paths.cache_dir, on_progress=self._set_progress)
            except UpdateCancelled as exc:
                return str(exc)
            return ""

        def _done(cancelled: str) -> None:
            if cancelled:
                self._done_msg(cancelled)
                return
            self.update_banner.set_revealed(False)
            command = restart_command(update, kind, self.paths.cache_dir, LAUNCHER_PY)
            self.status_lbl.set_text(f"PiMC Launcher {update.version} is ready. Restart to use it.")
            self.tell("downloads", "download", f"PiMC Launcher {update.version} is ready", "Restart to use it", toast=False)
            dlg = Adw.AlertDialog(
                heading="Update Ready",
                body=f"Restart PiMC Launcher to use version {update.version}."
                + (" Close Minecraft first." if self.game_process is not None else ""),
            )
            dlg.add_response("later", "Later")
            if self.game_process is None:
                dlg.add_response("restart", "Restart Now")
                dlg.set_response_appearance("restart", Adw.ResponseAppearance.SUGGESTED)
                dlg.set_default_response("restart")
            dlg.set_close_response("later")
            dlg.connect("response", lambda _d, resp: self._restart_launcher(command) if resp == "restart" else None)
            dlg.present(self)

        self._start_task(f"Downloading PiMC Launcher {update.version}…", _work, _done, download=True)

    def _restart_launcher(self, command: List[str]) -> None:
        if self._block_while_running():
            return
        self.get_application().stop_listening()  # or the new one would only wake this one up
        try:
            subprocess.Popen(command, env=child_env(), start_new_session=True)
        except OSError as exc:
            self._toast(f"Could not restart: {exc}")
            return
        self.friends_page.close()
        self.destroy()

    def _populate_servers_list(self) -> None:
        self._clear_listbox(self.servers_listbox)
        if not self.cfg.servers:
            self.servers_listbox.append(
                Adw.ActionRow(
                    title="No servers bookmarked yet",
                    subtitle="Click 'Add Server' to link a Minecraft server to any modpack profile for 1-click Direct Jump",
                )
            )
            return

        prof_names = {p.id: p.name for p in self.cfg.profiles}
        for idx, srv in enumerate(self.cfg.servers):
            name = srv.get("name") or srv.get("address") or "Server"
            addr = srv.get("address") or ""
            pid = srv.get("profile_id") or self.cfg.active_profile_id
            pname = prof_names.get(pid, self.cfg.active_profile().name)
            st = self._server_statuses.get(addr)

            if st is None:
                badge_txt = "Pinging…"
                motd_part = addr
            elif st.online:
                badge_txt = f"Online • {st.players_online}/{st.players_max} • {st.ping_ms} ms"
                motd_part = st.motd or (st.version_name or addr)
            else:
                badge_txt = "Offline"
                motd_part = addr

            subtitle = f"{motd_part[:90]} • Profile: {pname}"
            row = Adw.ActionRow(title=_esc(name), subtitle=_esc(subtitle))

            badge = Gtk.Label(label=badge_txt, valign=Gtk.Align.CENTER)
            badge.add_css_class("caption")
            if st is not None and st.online:
                badge.add_css_class("accent")
            else:
                badge.add_css_class("dim-label")
            row.add_suffix(badge)

            join_btn = Gtk.Button(label="Join", valign=Gtk.Align.CENTER)
            join_btn.add_css_class("suggested-action")
            join_btn.set_tooltip_text(f"Switch to '{pname}' and connect directly to {addr}")
            join_btn.connect("clicked", lambda _b, s=dict(srv): self._direct_jump_server(s))
            row.add_suffix(join_btn)

            del_btn = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Remove server")
            del_btn.add_css_class("flat")
            del_btn.connect("clicked", lambda _b, i=idx: self._remove_server(i))
            row.add_suffix(del_btn)

            self.servers_listbox.append(row)

    def _refresh_servers_async(self) -> None:
        self._servers_generation += 1
        gen = self._servers_generation
        addrs = list(
            {s.get("address", "") for s in self.cfg.servers if s.get("address")}
            | ({s.address for s in filter_browser_servers()} if self.cfg.enable_server_browser else set())
        )
        self._populate_servers_list()
        self._populate_server_browser()
        if not addrs:
            return

        def _work() -> None:
            def _ping_one(a: str) -> Tuple[str, ServerStatus]:
                return a, ping_minecraft_server(a, timeout=2.5)

            with ThreadPoolExecutor(max_workers=min(8, max(1, len(addrs)))) as pool:
                results = list(pool.map(_ping_one, addrs))

            def _apply() -> bool:
                if gen != self._servers_generation:
                    return False
                for a, st in results:
                    self._server_statuses[a] = st
                self._populate_servers_list()
                self._populate_server_browser()
                return False

            GLib.idle_add(_apply)

        self._run_bg(_work)

    def _add_server_dialog(self) -> None:
        dlg = Adw.AlertDialog(
            heading="Add Server",
            body="Link a Minecraft server to a profile for live status & 1-click Direct Jump:",
        )
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        name_ent = Gtk.Entry(placeholder_text="Server Name (e.g. Pi SMP)")
        addr_ent = Gtk.Entry(placeholder_text="Address (e.g. play.example.net or 192.168.1.50:25565)")
        prof_names = [f"{p.name} (MC {p.mc_version})" for p in self.cfg.profiles]
        prof_dd = Gtk.DropDown(model=Gtk.StringList.new(prof_names))
        active_idx = next((i for i, p in enumerate(self.cfg.profiles) if p.id == self.cfg.active_profile_id), 0)
        prof_dd.set_selected(active_idx)
        box.append(name_ent)
        box.append(addr_ent)
        box.append(prof_dd)
        dlg.set_extra_child(box)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("add", "Add Server")
        dlg.set_response_appearance("add", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("add")

        def _on_resp(_d, resp: str) -> None:
            if resp != "add":
                return
            addr = addr_ent.get_text().strip()
            if not addr:
                self._toast("Enter a server address.")
                return
            name = name_ent.get_text().strip() or addr
            sel = prof_dd.get_selected()
            pid = self.cfg.profiles[sel].id if 0 <= sel < len(self.cfg.profiles) else self.cfg.active_profile_id
            self.cfg.servers.append({"name": name, "address": addr, "profile_id": pid})
            save_config(self.paths, self.cfg)
            self._refresh_servers_async()
            self._toast(f"Added server '{name}'")

        dlg.connect("response", _on_resp)
        dlg.present(self)

    def _remove_server(self, index: int) -> None:
        if 0 <= index < len(self.cfg.servers):
            removed = self.cfg.servers.pop(index)
            save_config(self.paths, self.cfg)
            self._populate_servers_list()
            self._populate_server_browser()
            self._toast(f"Removed '{removed.get('name', 'server')}'")

    def _direct_jump_server(self, srv: dict[str, str]) -> None:
        addr = (srv.get("address") or "").strip()
        if not addr:
            return
        pid = srv.get("profile_id") or ""
        if pid and any(p.id == pid for p in self.cfg.profiles) and self.cfg.active_profile_id != pid:
            self.cfg.active_profile_id = pid
            save_config(self.paths, self.cfg)
            self._refresh_profiles_ui()
            self._refresh_installed_mods()
        self._on_play_clicked(quick_play_server=addr)

    def join_friend(self, profile: Profile, host: str, flags: Sequence[str] = (), visiting: Optional[Dict[str, str]] = None) -> None:
        """Start the game and let Pi Client join the world of this player."""
        if self.is_busy or self.game_process is not None:
            self._toast("Please wait for the current task to finish.")
            return
        self._switch_profile(profile.id)
        self._on_play_clicked(friend=host, flags=flags, visiting=visiting)

    # ------------------------------------------------------------------
    # Dynamic RAM/JVM Tuner, Shared Assets, Snapshots, Mod Scanner, Crash Translator
    # ------------------------------------------------------------------

    def _install_x86_java_dialog(self) -> None:
        versions = [
            (21, "Java 21 LTS (Recommended for MC 1.20.5 – 1.21.x)"),
            (25, "Java 25 (Recommended for MC 26.x+)"),
            (17, "Java 17 LTS (MC 1.18 – 1.20.4)"),
            (8, "Java 8 LTS (Legacy MC 1.16.5 & older)"),
        ]
        dlg = Adw.AlertDialog(
            heading="Quick x86_64 Java Installer",
            body=(
                "Download an official Eclipse Temurin Linux x86_64 JRE into PiMC Launcher "
                "for transparent Box64 / FEX-Emu mod compatibility:"
            ),
        )
        dd = Gtk.DropDown(model=Gtk.StringList.new([lbl for _, lbl in versions]))
        dd.set_selected(0)
        dlg.set_extra_child(dd)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("install", "Download & Install")
        dlg.set_response_appearance("install", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("install")

        def _on_resp(_d, resp: str) -> None:
            if resp != "install":
                return
            sel = dd.get_selected()
            major = versions[sel][0] if 0 <= sel < len(versions) else 21
            self._set_busy(True)
            self._set_progress(0, 100, f"Installing Eclipse Temurin Java {major} (x86_64)…")

            def _work() -> None:
                try:
                    java_bin = install_x86_java(
                        self.paths,
                        major=major,
                        on_progress=self._set_progress,
                        log=self._log,
                    )

                    def _done() -> bool:
                        self._rebuild_java_options()
                        self.java_model.splice(
                            0, self.java_model.get_n_items(), [lbl for _, lbl in self.java_options]
                        )
                        prof = self.cfg.active_profile()
                        if prof.x86_wrapper != "off":
                            prof.java_path = str(java_bin)
                            save_config(self.paths, self.cfg)
                        self._refresh_profiles_ui()
                        self._downloaded(f"Installed Java {major} (x86_64)!")
                        return False

                    GLib.idle_add(_done)
                except Exception as exc:
                    GLib.idle_add(
                        lambda e=str(exc): (
                            self.status_lbl.set_text(f"x86 Java install failed: {e}"),
                            self._download_failed(e),
                            False,
                        )[2]
                    )
                finally:
                    GLib.idle_add(lambda: (self._set_busy(False), False)[1])

            self._run_bg(_work)

        dlg.connect("response", _on_resp)
        dlg.present(self)

    def _auto_tune_jvm_action(self) -> None:
        prof = self.cfg.active_profile()
        mods_dir = self.paths.game_dir(prof) / "mods"
        enabled_count = sum(1 for m in list_installed_mods(mods_dir) if m.enabled)
        required = required_java_for_mc(prof.mc_version)
        # Tune for the Java that will really run: ZGC flags for a newer one would be ignored or fail
        java_bin = prof.java_path or pick_best_java(required)
        java_major = (java_major_of(java_bin) if java_bin else None) or required
        tuned = tune_jvm_for_profile(
            total_ram_mb=self.total_ram_mb,
            mod_count=enabled_count,
            java_major=java_major,
            arch=self.arch,
        )
        prof.ram_mb = tuned.ram_mb
        prof.jvm_args = tuned.jvm_args
        save_config(self.paths, self.cfg)
        # Update just these two rows, so other unsaved edits on the page survive
        self.ed_ram_row.set_value(float(tuned.ram_mb))
        self.ed_jvm_row.set_text(tuned.jvm_args)
        self.status_lbl.set_text(tuned.explanation)
        self._toast(f"Auto-Tuned: {tuned.ram_mb} MB • {tuned.profile_label}")

    def _on_shared_assets_toggled(self, row: Adw.SwitchRow, _pspec) -> None:
        if self._updating_ui:
            return
        prof = self.cfg.active_profile()
        enable = row.get_active()
        try:
            if self.game_process is not None:
                raise RuntimeError("close Minecraft first")
            if enable:
                enable_shared_assets(self.paths, prof)
                self._toast("Shared Assets enabled (resourcepacks, shaders, options.txt, servers.dat)")
            else:
                disable_shared_assets(self.paths, prof)
                self._toast("Shared Assets disabled (copied back to this profile)")
        except Exception as exc:
            self._toast(f"Shared Assets error: {exc}")
            self._updating_ui = True
            try:
                row.set_active(not enable)
            finally:
                self._updating_ui = False

    def _create_snapshot_action(self) -> None:
        prof = self.cfg.active_profile()
        self.status_lbl.set_text(f"Creating deduplicated snapshot for '{prof.name}'…")

        def _work() -> None:
            try:
                snap = create_snapshot(self.paths, prof, label="manual")
                msg = f"Snapshot saved ({snap.file_count} files, {snap.new_objects} new objects)"
                GLib.idle_add(lambda m=msg: (self.status_lbl.set_text(m), self._toast(m), False)[2])
            except Exception as exc:
                GLib.idle_add(lambda e=str(exc): (self._toast(e), False)[1])

        self._run_bg(_work)

    def _rollback_snapshot_dialog(self) -> None:
        if self._block_while_running():
            return
        prof = self.cfg.active_profile()
        snaps = list_snapshots(self.paths, prof)
        if not snaps:
            self._toast("No snapshots found for this profile yet.")
            return
        dlg = Adw.AlertDialog(
            heading="Rollback Snapshot",
            body=(
                "Select a snapshot to restore saves, configs, options.txt, and servers.dat. Your current "
                "state is saved as a 'pre-rollback' snapshot first, so you can undo this."
            ),
        )
        labels = [f"{s.created_at} • {s.label} ({s.file_count} files)" for s in snaps[:25]]
        dd = Gtk.DropDown(model=Gtk.StringList.new(labels))
        dlg.set_extra_child(dd)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("restore", "Rollback Now")
        dlg.set_response_appearance("restore", Adw.ResponseAppearance.DESTRUCTIVE)

        def _on_resp(_d, resp: str) -> None:
            if resp != "restore" or self._block_while_running():
                return
            sel = dd.get_selected()
            if not (0 <= sel < len(snaps)):
                return
            target = snaps[sel]

            def _work() -> None:
                try:
                    n = restore_snapshot(self.paths, prof, target.manifest_path)
                    msg = f"Rolled back {n} file(s) to snapshot '{target.label}' ({target.created_at})."
                    GLib.idle_add(lambda m=msg: (self.status_lbl.set_text(m), self._toast(m), False)[2])
                except Exception as exc:
                    GLib.idle_add(lambda e=str(exc): (self._toast(e), False)[1])

            self._run_bg(_work)

        dlg.connect("response", _on_resp)
        dlg.present(self)

    def _scan_mods_action(self) -> None:
        prof = self.cfg.active_profile()
        mods_dir = self.paths.game_dir(prof) / "mods"
        self.status_lbl.set_text(f"Scanning {prof.name} mods for conflicts & dependencies…")

        def _work() -> None:
            report = scan_mods_folder(mods_dir, prof.mc_version, prof.loader)

            def _show() -> bool:
                if report.issue_count == 0:
                    msg = f"All clear! Scanned {report.total_enabled} enabled mod(s) with 0 conflicts or missing dependencies."
                    self.status_lbl.set_text(msg)
                    self._toast(msg)
                    return False

                lines: List[str] = [f"Scanned {report.total_enabled} enabled mod(s):"]
                if report.duplicates:
                    lines.append("\nDuplicates:")
                    for mid, items in report.duplicates.items():
                        files = ", ".join(x.mod.filename for x in items)
                        lines.append(f"  • {mid}: {files}")
                if report.missing_deps:
                    lines.append("\nMissing Required Dependencies:")
                    for dep_id, reqs in report.missing_deps.items():
                        lines.append(f"  • {dep_id} (needed by {', '.join(reqs[:3])})")
                if report.version_mismatches:
                    lines.append("\nMinecraft Version Mismatches:")
                    for meta, reason in report.version_mismatches[:8]:
                        lines.append(f"  • {meta.name}: {reason}")

                dlg = Adw.AlertDialog(
                    heading=f"Mod Scan Found {report.issue_count} Issue(s)",
                    body="\n".join(lines),
                )
                dlg.add_response("close", "Close")
                can_fix = bool(report.duplicates or report.missing_deps)
                if can_fix:
                    dlg.add_response("fix", "One-Click Fix")
                    dlg.set_response_appearance("fix", Adw.ResponseAppearance.SUGGESTED)
                    dlg.set_default_response("fix")

                def _on_resp(_d, resp: str) -> None:
                    if resp != "fix":
                        return
                    self._set_busy(True)
                    self._set_progress(0, 1, "Fixing duplicate mods & downloading missing dependencies…")

                    def _fix_work() -> None:
                        try:
                            dups_f, deps_f, _notes = auto_fix_mod_report(
                                report, mods_dir, prof.mc_version, prof.loader, log=self._log
                            )
                            msg = f"Fixed {dups_f} duplicate(s) and installed {deps_f} missing dependency(ies)."
                            GLib.idle_add(
                                lambda m=msg: (
                                    self._refresh_installed_mods(),
                                    self._set_progress(1, 1, m),
                                    self._toast(m),
                                    False,
                                )[3]
                            )
                        except Exception as exc:
                            GLib.idle_add(lambda e=str(exc): (self._toast(e), False)[1])
                        finally:
                            GLib.idle_add(lambda: (self._set_busy(False), False)[1])

                    self._run_bg(_fix_work)

                dlg.connect("response", _on_resp)
                dlg.present(self)
                return False

            GLib.idle_add(_show)

        self._run_bg(_work)

    def _diagnose_crash_action(self, auto_from_exit: bool = False) -> None:
        prof = self.cfg.active_profile()
        gdir = self.paths.game_dir(prof)
        mods_dir = gdir / "mods"

        # Prefer newest crash report or hs_err_pid file, else recent console output
        candidates: List[Path] = []
        cdir = gdir / "crash-reports"
        if cdir.is_dir():
            candidates.extend(cdir.glob("*.txt"))
        candidates.extend(gdir.glob("hs_err_pid*.log"))
        candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)

        text = ""
        source_name = "Console Output"
        if candidates:
            newest = candidates[0]
            if not auto_from_exit or newest.stat().st_mtime >= max(0.0, self._session_start_ts - 2.0):
                try:
                    text = newest.read_text(encoding="utf-8", errors="replace")
                    source_name = newest.name
                except OSError:
                    pass
        if not text:
            if self._last_run_logs:
                text = "\n".join(self._last_run_logs[-400:])
            else:
                start, end = self.console_buf.get_bounds()
                text = self.console_buf.get_text(start, end, False)

        analysis = analyze_crash_text(text, mods_dir=mods_dir)
        body_parts = [f"Source: {source_name}", "", analysis.summary, "", f"Recommendation: {analysis.suggestion}"]
        if analysis.offending_jar:
            body_parts.append(f"\nSuspected File: {analysis.offending_jar.name}")

        dlg = Adw.AlertDialog(heading=analysis.title, body="\n".join(body_parts))
        dlg.add_response("close", "Close")
        if analysis.offending_jar and analysis.offending_jar.is_file():
            dlg.add_response("disable", f"Disable {analysis.offending_jar.name}")
            dlg.set_response_appearance("disable", Adw.ResponseAppearance.DESTRUCTIVE)

        def _on_resp(_d, resp: str) -> None:
            if resp == "disable" and analysis.offending_jar and analysis.offending_jar.is_file():
                toggle_mod(analysis.offending_jar)
                self._refresh_installed_mods()
                self._toast(f"Disabled {analysis.offending_jar.name}")

        dlg.connect("response", _on_resp)
        dlg.present(self)


    # ------------------------------------------------------------------
    # Worlds Tab (worlds & screenshots)
    # ------------------------------------------------------------------

    def _build_worlds_page(self) -> Gtk.Widget:
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, wide_handle=True)
        paned.set_shrink_start_child(False)
        paned.set_shrink_end_child(False)
        paned.set_position(560)

        def _column(title: str, start: int, end: int) -> Tuple[Gtk.Box, Gtk.Box]:
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            col.set_margin_top(14)
            col.set_margin_bottom(14)
            col.set_margin_start(start)
            col.set_margin_end(end)
            hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            lbl = Gtk.Label(label=title, xalign=0.0, hexpand=True)
            lbl.add_css_class("heading")
            hdr.append(lbl)
            col.append(hdr)
            return col, hdr

        left, lhdr = _column("Worlds", 14, 10)
        left.set_size_request(400, -1)
        restore_btn = Gtk.Button(label="Restore Backup…", tooltip_text="Bring a zip backup back as a new world")
        restore_btn.connect("clicked", lambda _b: self._restore_world_dialog())
        lhdr.append(restore_btn)
        import_btn = Gtk.Button(label="Import…", tooltip_text="Add a downloaded world (.zip)")
        import_btn.add_css_class("suggested-action")
        import_btn.connect("clicked", lambda _b: self._import_world_dialog())
        lhdr.append(import_btn)
        sw = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.worlds_listbox = Gtk.ListBox()
        self.worlds_listbox.add_css_class("boxed-list")
        self.worlds_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        sw.set_child(self.worlds_listbox)
        left.append(sw)
        paned.set_start_child(left)

        right, rhdr = _column("Screenshots", 10, 14)
        right.set_size_request(260, -1)
        folder_btn = Gtk.Button(icon_name="folder-open-symbolic", tooltip_text="Open screenshots folder")
        folder_btn.connect("clicked", lambda _b: self._open_instance_subdir("screenshots"))
        rhdr.append(folder_btn)
        sw_s = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.screenshots_box = Gtk.FlowBox(
            selection_mode=Gtk.SelectionMode.NONE,
            column_spacing=8,
            row_spacing=8,
            max_children_per_line=6,
            valign=Gtk.Align.START,
        )
        sw_s.set_child(self.screenshots_box)
        right.append(sw_s)
        paned.set_end_child(right)
        return paned

    def _refresh_worlds_page(self) -> None:
        self._worlds_generation += 1
        gen = self._worlds_generation
        prof = self.cfg.active_profile()
        game_dir = self.paths.game_dir(prof)
        can_play = supports_quick_play(prof.mc_version)

        self._clear_listbox(self.worlds_listbox)
        size_rows: List[Tuple[Path, Adw.ActionRow, str]] = []
        worlds = sorted(list_worlds(game_dir, with_size=False), key=lambda w: w.last_played, reverse=True)
        if not worlds:
            self.worlds_listbox.append(
                Adw.ActionRow(title=f"No worlds in {_esc(prof.name)}", subtitle="Create one in the game or import a .zip")
            )
        for w in worlds:
            when = f"Last played {format_last_played(w.last_played)}"
            row = Adw.ActionRow(title=_esc(w.name), subtitle=_esc(when))
            size_rows.append((w.path, row, when))
            icon = Gtk.Image.new_from_icon_name("applications-games-symbolic")
            icon.set_pixel_size(40)
            if (w.path / "icon.png").is_file():
                _set_image_from_file(icon, str(w.path / "icon.png"), 40)
            row.add_prefix(icon)

            for icon_name, tip, handler in (
                ("folder-open-symbolic", "Open world folder", lambda p=w.path: self._xdg_open(p)),
                ("document-save-symbolic", "Back up to .zip", lambda p=w.path: self._backup_world_path(p)),
                ("user-trash-symbolic", "Move world to trash", lambda p=w.path: self._confirm_trash_world(p)),
            ):
                btn = Gtk.Button(icon_name=icon_name, valign=Gtk.Align.CENTER, tooltip_text=tip)
                btn.add_css_class("flat")
                btn.connect("clicked", lambda _b, h=handler: h())
                row.add_suffix(btn)
            play = Gtk.Button(label="Play", valign=Gtk.Align.CENTER, sensitive=can_play)
            play.add_css_class("suggested-action")
            play.set_tooltip_text(
                "Start the game straight into this world" if can_play else "Needs Minecraft 1.20 or newer"
            )
            play.connect("clicked", lambda _b, n=w.name: self._on_play_clicked(quick_play_world=n))
            row.add_suffix(play)
            self.worlds_listbox.append(row)

        while (child := self.screenshots_box.get_first_child()) is not None:
            self.screenshots_box.remove(child)
        shots = list_screenshots(game_dir)[:60]
        if not shots:
            empty = Gtk.Label(label="No screenshots yet. Press F2 in the game to take one.", wrap=True)
            empty.add_css_class("dim-label")
            self.screenshots_box.append(empty)

        def _add_shot(path: Path, tex: Gdk.Texture) -> bool:
            if gen == self._worlds_generation:
                pic = Gtk.Picture.new_for_paintable(tex)
                pic.set_can_shrink(False)
                btn = Gtk.Button(child=pic, tooltip_text=path.name)
                btn.add_css_class("flat")
                btn.connect("clicked", lambda _b: self._xdg_open(path))
                self.screenshots_box.append(btn)
            return False

        def _set_size(row: Adw.ActionRow, text: str) -> bool:
            row.set_subtitle(_esc(text))
            return False

        def _work() -> None:
            for path in shots:
                if gen != self._worlds_generation:
                    return
                try:
                    pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 200, 120, True)
                    ok, buf = pb.save_to_bufferv("png", [], [])
                    if ok:
                        GLib.idle_add(_add_shot, path, Gdk.Texture.new_from_bytes(GLib.Bytes.new(buf)))
                except GLib.Error:
                    continue
            for path, row, when in size_rows:
                if gen != self._worlds_generation:
                    return
                size = sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
                GLib.idle_add(_set_size, row, f"{when} • {format_size(size)}")

        self._run_bg(_work)

    def _backup_world_path(self, world: Path) -> None:
        self._start_task(
            f"Backing up '{world.name}'…",
            lambda: backup_world(world, self.paths.root / "backups"),
            lambda out: self._done_msg(f"World backup saved: {out.name}"),
        )

    def _confirm_trash_world(self, world: Path) -> None:
        if self._block_while_running():
            return
        dlg = Adw.AlertDialog(heading="Delete World?", body=f"Move '{world.name}' to the trash?")
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("trash", "Move to Trash")
        dlg.set_response_appearance("trash", Adw.ResponseAppearance.DESTRUCTIVE)

        def _on_resp(_d, resp: str) -> None:
            if resp == "trash" and not self._block_while_running() and self._trash(world):
                self._refresh_worlds_page()
                self._toast(f"Moved '{world.name}' to the trash")

        dlg.connect("response", _on_resp)
        dlg.present(self)

    def _run_world_import(self, src: Path) -> None:
        game_dir = self.paths.game_dir(self.cfg.active_profile())

        def _done(dest: Path) -> None:
            self._refresh_worlds_page()
            self._done_msg(f"Added world '{dest.name}'")

        self._start_task(f"Importing {src.name}…", lambda: import_world(src, game_dir), _done)

    def _import_world_dialog(self) -> None:
        fd = Gtk.FileDialog(title="Select a World (.zip)")
        flt = Gtk.FileFilter()
        flt.set_name("Zipped world (*.zip)")
        flt.add_pattern("*.zip")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(flt)
        fd.set_filters(filters)

        def _on_done(dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                gfile = dialog.open_finish(res)
            except GLib.Error:
                return
            if gfile and gfile.get_path():
                self._run_world_import(Path(gfile.get_path()))

        fd.open(self, None, _on_done)

    def _restore_world_dialog(self) -> None:
        backups = list_world_backups(self.paths.root / "backups")[:50]
        if not backups:
            self._toast("No world backups yet.")
            return
        dlg = Adw.AlertDialog(
            heading="Restore World Backup",
            body="The backup is added to this profile as a new world. Existing worlds are not changed.",
        )
        labels = [f"{b.stem.removeprefix('world-')} ({format_size(b.stat().st_size)})" for b in backups]
        dd = Gtk.DropDown(model=Gtk.StringList.new(labels))
        dlg.set_extra_child(dd)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("restore", "Restore")
        dlg.set_response_appearance("restore", Adw.ResponseAppearance.SUGGESTED)

        def _on_resp(_d, resp: str) -> None:
            if resp == "restore" and 0 <= dd.get_selected() < len(backups):
                self._run_world_import(backups[dd.get_selected()])

        dlg.connect("response", _on_resp)
        dlg.present(self)

    # ------------------------------------------------------------------
    # Profile tools, Java installer & storage
    # ------------------------------------------------------------------

    def _export_mrpack_dialog(self) -> None:
        prof = self.cfg.active_profile()
        fd = Gtk.FileDialog(title="Export Modpack")
        fd.set_initial_name(f"{prof.name.replace('/', '-')}.mrpack")

        def _on_done(dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                gfile = dialog.save_finish(res)
            except GLib.Error:
                return
            if not gfile or not gfile.get_path():
                return
            out = Path(gfile.get_path())
            self._start_task(
                f"Exporting '{prof.name}'…",
                lambda: export_mrpack(self.paths, prof, out, log=self._log),
                lambda n: self._done_msg(f"Exported {out.name}: {n[0]} linked and {n[1]} bundled file(s)"),
            )

        fd.save(self, None, _on_done)

    def _create_shortcut_action(self) -> None:
        prof = self.cfg.active_profile()
        try:
            create_desktop_shortcut(prof, LAUNCHER_PY)
        except OSError as exc:
            self._toast(f"Could not create the shortcut: {exc}")
            return
        self._toast(f"Added 'Minecraft: {prof.name}' to your app menu")

    def _repair_action(self) -> None:
        if self._block_while_running():
            return
        prof = self.cfg.active_profile()
        vid = prof.version_id
        if not (self.paths.versions_dir / vid / f"{vid}.json").is_file():
            self._toast("This version isn't installed yet. Press Play to install it.")
            return
        target = "x86_64" if (prof.x86_wrapper or "off") != "off" else None

        def _repair() -> object:
            if prof.loader in SUPPORTED_MOD_LOADERS:
                install_loader_version(
                    self.paths, prof.loader, prof.mc_version, prof.loader_version, log=self._log, repair=True
                )
            return install_and_prepare(
                self.paths, vid, on_progress=self._set_progress, log=self._log, target_arch=target, verify_all=True
            )

        self._start_task(
            f"Checking every file of {vid}…",
            _repair,
            lambda _r: self._done_msg(f"All files of {vid} are correct.", download=True),
            download=True,
        )

    def _install_native_java_dialog(self) -> None:
        versions = [
            (25, "Java 25 (Minecraft 26.x and newer)"),
            (21, "Java 21 (Minecraft 1.20.5 – 1.21.x)"),
            (17, "Java 17 (Minecraft 1.17 – 1.20.4)"),
            (8, "Java 8 (Minecraft 1.16.5 and older)"),
        ]
        dlg = Adw.AlertDialog(
            heading="Install Java",
            body="Downloads Eclipse Temurin into the launcher's own folder. Your system Java is not changed.",
        )
        dd = Gtk.DropDown(model=Gtk.StringList.new([lbl for _, lbl in versions]))
        need = 17 if (req := required_java_for_mc(self.cfg.active_profile().mc_version)) == 16 else req
        dd.set_selected(next((i for i, (m, _) in enumerate(versions) if m == need), 0))
        dlg.set_extra_child(dd)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("install", "Download and Install")
        dlg.set_response_appearance("install", Adw.ResponseAppearance.SUGGESTED)

        def _on_resp(_d, resp: str) -> None:
            if resp != "install":
                return
            major = versions[dd.get_selected()][0]

            def _done(_path: object) -> None:
                self._reload_java_list()
                self._done_msg(f"Installed Java {major}.", download=True)

            self._start_task(
                f"Installing Java {major}…",
                lambda: install_native_java(self.paths, major, on_progress=self._set_progress, log=self._log),
                _done,
                download=True,
            )

        dlg.connect("response", _on_resp)
        dlg.present(self)

    def _open_storage_dialog(self) -> None:
        def _show(report: List[Tuple[str, int]]) -> None:
            total = sum(n for _, n in report)
            dlg = Adw.AlertDialog(
                heading=f"Storage: {format_size(total)}",
                body="Cache is downloaded again when needed. Snapshot clean-up keeps the 5 newest automatic "
                "snapshots of each profile and every manual one.",
            )
            grp = Adw.PreferencesGroup()
            for label, size in sorted(report, key=lambda r: r[1], reverse=True):
                row = Adw.ActionRow(title=_esc(label))
                row.add_suffix(Gtk.Label(label=format_size(size), valign=Gtk.Align.CENTER))
                grp.add(row)
            dlg.set_extra_child(grp)
            dlg.add_response("close", "Close")
            dlg.add_response("snapshots", "Clean Snapshots")
            dlg.add_response("cache", "Clear Cache")
            dlg.set_prefer_wide_layout(True)

            def _on_resp(_d, resp: str) -> None:
                if resp == "cache":
                    self._start_task(
                        "Clearing cache…",
                        lambda: clear_cache(self.paths),
                        lambda n: self._done_msg(f"Freed {format_size(n)}"),
                    )
                elif resp == "snapshots":
                    self._start_task(
                        "Cleaning old automatic snapshots…",
                        lambda: prune_auto_snapshots(self.paths, 5),
                        lambda r: self._done_msg(f"Deleted {r[0]} old snapshot(s), freed {format_size(r[1])}"),
                    )

            dlg.connect("response", _on_resp)
            dlg.present(self)

        self._start_task("Measuring storage…", lambda: storage_report(self.paths), _show)

    def launch_profile_by_id(self, profile_id: str) -> bool:
        """Start a profile from a desktop shortcut (--launch)."""
        prof = next((p for p in self.cfg.profiles if profile_id in (p.id, p.name)), None)
        if prof is None:
            self._toast(f"No profile named '{profile_id}'.")
            return False
        self._switch_profile(prof.id)
        self._on_play_clicked()
        return False


class PiMcLauncherApplication(Adw.Application):
    """Libadwaita application wrapper."""

    def __init__(self, data_dir: Optional[Path] = None, launch_profile: str = "", background: bool = False, order: Optional[Dict[str, str]] = None) -> None:
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.NON_UNIQUE)
        self._data_dir = data_dir
        self._launch_profile = launch_profile
        self._order = order
        self._background = background
        self.on_discord = False  # not in tests
        self._doorbell: Optional[Doorbell] = None
        self._win: Optional[PiMcLauncherWindow] = None

    def do_activate(self) -> None:  # noqa: N802
        if self._win is None:
            self._win = PiMcLauncherWindow(self, data_dir=self._data_dir, hidden=self._background)
            if self.on_discord:
                self._win.start_discord()
                self._win.connect("hide", lambda win: win.status_icon.show() if win.cfg.background else None)
                self._win.connect("show", lambda win: win.status_icon.hide())
                if self._background:
                    self._win.status_icon.show()
                if self._win.cfg.friends:
                    self._win.handle_links()
            if self._launch_profile:
                GLib.idle_add(self._win.launch_profile_by_id, self._launch_profile)
            if self._order:
                GLib.idle_add(self._win.on_order, self._order)
            if self._background:
                return
        self._win.present()

    def listen(self) -> None:
        def _on_order(order: Dict[str, object]) -> None:
            GLib.idle_add(lambda: (self._win.on_order(order) if self._win else None, False)[1])

        try:
            self._doorbell = Doorbell(LauncherPaths(self._data_dir).root, _on_order)
        except OSError:
            pass  # then a second start opens a second launcher

    def stop_listening(self) -> None:
        if self._doorbell is not None:
            self._doorbell.close()
            self._doorbell = None

    def do_shutdown(self) -> None:  # noqa: N802
        self.stop_listening()
        if self._win is not None:
            self._win.notifier.close()
            self._win.status_icon.close()
            self._win.stop_discord()
        Adw.Application.do_shutdown(self)


def launch_gui(data_dir: Optional[Path] = None, launch_profile: str = "", background: bool = False, order: Optional[Dict[str, str]] = None) -> int:
    """Start the native GTK4 + Libadwaita GUI."""
    app = PiMcLauncherApplication(data_dir=data_dir, launch_profile=launch_profile, background=background, order=order)
    app.listen()
    app.on_discord = True
    return app.run(None)
