"""Mod Universe: Interactive Bloom-Styled Galaxy visualization of installed mods, dependencies, and conflicts."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from ..game.diagnostics import ModMetadata, ModScanReport, parse_mod_metadata, scan_mods_folder
from .mods import InstalledMod, list_installed_mods, toggle_mod


@dataclass
class ModPlanet:
    """A single mod represented as an interactive planet in the Mod Universe."""

    mod_id: str
    name: str
    version: str
    filename: str
    path: Optional[Path]
    enabled: bool
    size_kb: int
    x: float
    y: float
    radius: float
    color: Tuple[float, float, float]
    dependencies: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    is_missing_ghost: bool = False


def _planet_color(mod_id: str) -> Tuple[float, float, float]:
    """Deterministic vibrant HSL->RGB planet color from mod_id."""
    h_val = int(hashlib.sha1(mod_id.encode("utf-8", errors="ignore")).hexdigest()[:6], 16)
    hue = (h_val % 360) / 360.0
    sat = 0.72 + ((h_val >> 8) % 24) / 100.0
    lit = 0.58

    def _hue2rgb(p: float, q: float, t: float) -> float:
        t %= 1.0
        if t < 1 / 6:
            return p + (q - p) * 6 * t
        if t < 1 / 2:
            return q
        if t < 2 / 3:
            return p + (q - p) * (2 / 3 - t) * 6
        return p

    q = lit * (1 + sat) if lit < 0.5 else lit + sat - lit * sat
    p = 2 * lit - q
    return _hue2rgb(p, q, hue + 1 / 3), _hue2rgb(p, q, hue), _hue2rgb(p, q, hue - 1 / 3)


def build_mod_galaxy(
    mods_dir: Path,
    mc_version: str,
    loader: str,
) -> Tuple[List[ModPlanet], List[Tuple[str, str, bool]], ModScanReport]:
    """
    Build galaxy layout:
    - planets: List[ModPlanet] positioned on concentric orbital rings (circular, zero distortion)
    - edges: List[(src_mod_id, dst_dep_id, is_missing)]
    - report: ModScanReport with conflicts/missing deps/mismatches
    """
    all_mods = list_installed_mods(mods_dir)
    report = scan_mods_folder(mods_dir, mc_version, loader)

    metas_by_id: Dict[str, List[Tuple[InstalledMod, Optional[ModMetadata]]]] = {}
    for m in all_mods:
        meta = parse_mod_metadata(m, loader)
        mid = meta.mod_id if meta else m.display_name.lower()
        metas_by_id.setdefault(mid, []).append((m, meta))

    mismatch_by_path: Dict[Path, str] = {meta.mod.path: reason for meta, reason in report.version_mismatches}
    dup_ids = set(report.duplicates.keys())

    inbound_count: Dict[str, int] = {}
    for mid, entries in metas_by_id.items():
        for _m, meta in entries:
            if meta:
                for dep in meta.required_deps:
                    inbound_count[dep] = inbound_count.get(dep, 0) + 1

    ordered_ids = sorted(
        metas_by_id.keys(),
        key=lambda k: (-inbound_count.get(k, 0), not any(m.enabled for m, _ in metas_by_id[k]), k),
    )

    planets: List[ModPlanet] = []
    planet_ids: set[str] = set()
    ring_caps = [1, 6, 12, 18, 24, 32, 42]
    ring_radii = [0.0, 95.0, 175.0, 260.0, 345.0, 430.0, 515.0]

    ring_idx = 0
    slot_idx = 0
    for mid in ordered_ids:
        entries = metas_by_id[mid]
        primary_mod, primary_meta = entries[0]
        name = primary_meta.name if primary_meta else primary_mod.display_name
        ver = primary_meta.version if primary_meta else ""
        deps = list(primary_meta.required_deps) if primary_meta else []
        warnings: List[str] = []
        if mid in dup_ids:
            warnings.append(f"Duplicate mod ID ({len(report.duplicates[mid])} enabled jars)")
        if primary_mod.path in mismatch_by_path:
            warnings.append(mismatch_by_path[primary_mod.path])
        for dep in deps:
            if dep in report.missing_deps:
                warnings.append(f"Missing required dependency: {dep}")

        while ring_idx < len(ring_caps) and slot_idx >= ring_caps[ring_idx]:
            ring_idx += 1
            slot_idx = 0
        cap = ring_caps[ring_idx] if ring_idx < len(ring_caps) else 52
        base_r = ring_radii[ring_idx] if ring_idx < len(ring_radii) else (515.0 + (ring_idx - len(ring_radii) + 1) * 85.0)
        # Alternate slight radial stagger so neighbor labels don't collide
        r_orbit = base_r + ((slot_idx % 2) * 16.0 - 8.0) if ring_idx > 0 else 0.0
        angle = (slot_idx / max(1, cap)) * math.tau + ring_idx * 0.52
        slot_idx += 1

        px = math.cos(angle) * r_orbit
        py = math.sin(angle) * r_orbit
        hub_bonus = min(10.0, inbound_count.get(mid, 0) * 2.0)
        size_kb = max(1, primary_mod.size_bytes // 1024)
        rad = min(24.0, max(9.5, 9.0 + math.log2(size_kb + 1) * 0.95 + hub_bonus))

        planets.append(
            ModPlanet(
                mod_id=mid,
                name=name,
                version=ver,
                filename=primary_mod.filename,
                path=primary_mod.path,
                enabled=primary_mod.enabled,
                size_kb=size_kb,
                x=px,
                y=py,
                radius=rad,
                color=_planet_color(mid),
                dependencies=deps,
                warnings=warnings,
                is_missing_ghost=False,
            )
        )
        planet_ids.add(mid)

    missing_list = sorted(report.missing_deps.keys())
    if missing_list:
        outer_r = (ring_radii[min(ring_idx, len(ring_radii) - 1)] + 90.0) if planets else 115.0
        for idx, dep_id in enumerate(missing_list):
            ang = (idx / max(1, len(missing_list))) * math.tau + 0.35
            reqs = report.missing_deps[dep_id]
            planets.append(
                ModPlanet(
                    mod_id=dep_id,
                    name=f"{dep_id} (Missing)",
                    version="Not installed",
                    filename="Missing dependency",
                    path=None,
                    enabled=False,
                    size_kb=0,
                    x=math.cos(ang) * outer_r,
                    y=math.sin(ang) * outer_r,
                    radius=12.5,
                    color=(1.0, 0.25, 0.28),
                    dependencies=[],
                    warnings=[f"Required by: {', '.join(reqs[:4])}"],
                    is_missing_ghost=True,
                )
            )
            planet_ids.add(dep_id)

    edges: List[Tuple[str, str, bool]] = []
    for p in planets:
        for dep in p.dependencies:
            if dep in planet_ids:
                edges.append((p.mod_id, dep, dep in report.missing_deps))

    return planets, edges, report


class ModUniverseWidget(Gtk.Box):
    """Interactive Mod Universe galaxy view with additive bloom, 1:1 circular aspect, pan/zoom & inspector."""

    def __init__(self, on_mod_toggled: Optional[Callable[[], None]] = None) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._on_mod_toggled = on_mod_toggled
        self.planets: List[ModPlanet] = []
        self.edges: List[Tuple[str, str, bool]] = []
        self.selected_id: Optional[str] = None
        self.pan_x = 0.0
        self.pan_y = 0.0
        self.zoom = 0.72
        self._drag_start_pan = (0.0, 0.0)
        self._mods_dir: Optional[Path] = None
        self._mc_version = ""
        self._loader = ""
        self._render_w = 960
        self._render_h = 460
        self._last_alloc = (0, 0)

        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.summary_lbl = Gtk.Label(label="Mod Universe • Click any planet to inspect", xalign=0.0, hexpand=True)
        self.summary_lbl.add_css_class("heading")
        bar.append(self.summary_lbl)

        reset_btn = Gtk.Button(label="Reset View")
        reset_btn.connect("clicked", lambda _b: self.reset_view())
        bar.append(reset_btn)
        self.append(bar)

        # Use Gtk.DrawingArea-free Picture matched 1:1 to widget allocation so planets are NEVER stretched!
        self.canvas = Gtk.Picture(vexpand=True, hexpand=True)
        self.canvas.set_content_fit(Gtk.ContentFit.CONTAIN)
        self.canvas.set_can_shrink(True)
        self.canvas.set_size_request(520, 320)
        self.canvas.set_cursor(Gdk.Cursor.new_from_name("pointer"))
        self.canvas.set_tooltip_text("Click a planet to inspect • Drag to pan • Scroll to zoom")

        click = Gtk.GestureClick()
        click.connect("released", self._on_click)
        self.canvas.add_controller(click)

        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        self.canvas.add_controller(drag)

        scroll = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        scroll.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        scroll.connect("scroll", self._on_scroll)
        self.canvas.add_controller(scroll)

        frame = Gtk.Frame(child=self.canvas, vexpand=True, hexpand=True)
        self.append(frame)

        insp = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        insp.add_css_class("card")
        insp.set_margin_top(2)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        inner.set_margin_top(8)
        inner.set_margin_bottom(8)
        inner.set_margin_start(12)
        inner.set_margin_end(8)
        self.insp_title = Gtk.Label(label="Select a planet to inspect a mod", xalign=0.0)
        self.insp_title.add_css_class("heading")
        self.insp_sub = Gtk.Label(label="Bloom links show dependencies • Red/Amber halos mark conflicts or missing deps", xalign=0.0)
        self.insp_sub.add_css_class("dim-label")
        self.insp_sub.add_css_class("caption")
        inner.append(self.insp_title)
        inner.append(self.insp_sub)
        insp.append(inner)

        self.insp_toggle_btn = Gtk.Button(label="Disable", valign=Gtk.Align.CENTER, sensitive=False)
        self.insp_toggle_btn.set_margin_end(12)
        self.insp_toggle_btn.connect("clicked", self._on_toggle_selected)
        insp.append(self.insp_toggle_btn)
        self.append(insp)

        # Watch for resize so aspect ratio always stays exact 1:1
        self._resize_timer = GLib.timeout_add(200, self._check_resize)
        self.connect("destroy", self._on_destroy)

    def _on_destroy(self, _w) -> None:
        if self._resize_timer:
            GLib.source_remove(self._resize_timer)
            self._resize_timer = 0

    def _check_resize(self) -> bool:
        if not self.get_mapped():
            return True
        aw = self.canvas.get_width()
        ah = self.canvas.get_height()
        if aw >= 60 and ah >= 60 and (aw, ah) != self._last_alloc:
            self._last_alloc = (aw, ah)
            self._render_w = max(320, min(1400, aw))
            self._render_h = max(240, min(900, ah))
            self._render_frame()
        return True

    def load_mods(self, mods_dir: Path, mc_version: str, loader: str) -> None:
        """Rebuild the galaxy from a profile's mods/ folder."""
        self._mods_dir = mods_dir
        self._mc_version = mc_version
        self._loader = loader
        self.planets, self.edges, _rep = build_mod_galaxy(mods_dir, mc_version, loader)
        warn_count = sum(1 for p in self.planets if p.warnings)
        self.summary_lbl.set_text(
            f"Mod Universe • {len(self.planets)} planet(s) • {len(self.edges)} link(s) • {warn_count} warning(s)"
        )
        if self.selected_id and not any(p.mod_id == self.selected_id for p in self.planets):
            self.selected_id = None
        self._update_inspector()
        aw, ah = self.canvas.get_width(), self.canvas.get_height()
        if aw >= 60 and ah >= 60:
            self._render_w = max(320, min(1400, aw))
            self._render_h = max(240, min(900, ah))
            self._last_alloc = (aw, ah)
        self._render_frame()

    def reset_view(self) -> None:
        self.pan_x = 0.0
        self.pan_y = 0.0
        self.zoom = 0.72
        self._render_frame()

    def _widget_to_world(self, wx: float, wy: float) -> Tuple[float, float]:
        alloc_w = max(1, self.canvas.get_width())
        alloc_h = max(1, self.canvas.get_height())
        # Account for ContentFit.CONTAIN letterboxing if any
        scale = min(alloc_w / self._render_w, alloc_h / self._render_h)
        off_x = (alloc_w - self._render_w * scale) * 0.5
        off_y = (alloc_h - self._render_h * scale) * 0.5
        rx = (wx - off_x) / max(1e-6, scale)
        ry = (wy - off_y) / max(1e-6, scale)
        cx, cy = self._render_w * 0.5 + self.pan_x, self._render_h * 0.5 + self.pan_y
        return (rx - cx) / self.zoom, (ry - cy) / self.zoom

    def _on_click(self, _g: Gtk.GestureClick, _n: int, x: float, y: float) -> None:
        gx, gy = self._widget_to_world(x, y)
        hit: Optional[ModPlanet] = None
        best_d = 1e9
        for p in self.planets:
            d = math.hypot(gx - p.x, gy - p.y)
            if d <= p.radius + 9.0 and d < best_d:
                best_d = d
                hit = p
        self.selected_id = hit.mod_id if hit else None
        self._update_inspector()
        self._render_frame()

    def _on_drag_begin(self, _g: Gtk.GestureDrag, _x: float, _y: float) -> None:
        self._drag_start_pan = (self.pan_x, self.pan_y)

    def _on_drag_update(self, _g: Gtk.GestureDrag, dx: float, dy: float) -> None:
        if abs(dx) < 3 and abs(dy) < 3:
            return
        self.pan_x = self._drag_start_pan[0] + dx
        self.pan_y = self._drag_start_pan[1] + dy
        self._render_frame()

    def _on_scroll(self, _ctrl: Gtk.EventControllerScroll, _dx: float, dy: float) -> bool:
        factor = 0.88 if dy > 0 else 1.14
        self.zoom = max(0.32, min(2.8, self.zoom * factor))
        self._render_frame()
        return True

    def _update_inspector(self) -> None:
        planet = next((p for p in self.planets if p.mod_id == self.selected_id), None)
        if planet is None:
            self.insp_title.set_text("Select a planet to inspect a mod")
            self.insp_sub.set_text("Bloom links show dependencies • Red/Amber halos mark conflicts or missing deps")
            self.insp_toggle_btn.set_sensitive(False)
            self.insp_toggle_btn.set_label("Disable")
            return

        state = "Missing Dependency" if planet.is_missing_ghost else ("Enabled" if planet.enabled else "Disabled")
        ver_str = f" v{planet.version}" if planet.version else ""
        self.insp_title.set_text(f"{planet.name}{ver_str}  [{state}]")
        parts = [f"ID: {planet.mod_id}"]
        if planet.size_kb:
            parts.append(f"{planet.size_kb} KB")
        if planet.dependencies:
            parts.append(f"Depends on: {', '.join(planet.dependencies[:5])}")
        if planet.warnings:
            parts.append("⚠ " + " | ".join(planet.warnings[:2]))
        self.insp_sub.set_text(" • ".join(parts))

        if planet.path and planet.path.is_file():
            self.insp_toggle_btn.set_sensitive(True)
            self.insp_toggle_btn.set_label("Disable" if planet.enabled else "Enable")
        else:
            self.insp_toggle_btn.set_sensitive(False)
            self.insp_toggle_btn.set_label("Missing")

    def _on_toggle_selected(self, _btn: Gtk.Button) -> None:
        planet = next((p for p in self.planets if p.mod_id == self.selected_id), None)
        if not planet or not planet.path or not planet.path.is_file():
            return
        toggle_mod(planet.path)
        if self._mods_dir is not None:
            self.load_mods(self._mods_dir, self._mc_version, self._loader)
        if self._on_mod_toggled:
            self._on_mod_toggled()

    def _render_frame(self) -> None:
        w, h = self._render_w, self._render_h
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        ctx = cairo.Context(surf)
        self._draw_galaxy(ctx, w, h)
        surf.flush()
        tex = Gdk.MemoryTexture.new(
            w,
            h,
            Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED,
            GLib.Bytes.new(bytes(surf.get_data())),
            surf.get_stride(),
        )
        self.canvas.set_paintable(tex)

    def _draw_galaxy(self, ctx: cairo.Context, w: int, h: int) -> None:
        # 1. Deep space backdrop
        bg = cairo.RadialGradient(w * 0.5, h * 0.5, 10, w * 0.5, h * 0.5, max(w, h) * 0.65)
        bg.add_color_stop_rgb(0.0, 0.06, 0.08, 0.17)
        bg.add_color_stop_rgb(0.55, 0.025, 0.035, 0.085)
        bg.add_color_stop_rgb(1.0, 0.01, 0.015, 0.035)
        ctx.set_source(bg)
        ctx.rectangle(0, 0, w, h)
        ctx.fill()

        cx = w * 0.5 + self.pan_x
        cy = h * 0.5 + self.pan_y

        # 2. Additive cosmic nebula bloom clouds
        ctx.save()
        ctx.set_operator(cairo.OPERATOR_ADD)
        for nx, ny, nr, (cr, cg, cb, ca) in (
            (cx - 140 * self.zoom, cy - 60 * self.zoom, 240 * self.zoom, (0.14, 0.06, 0.32, 0.45)),
            (cx + 150 * self.zoom, cy + 50 * self.zoom, 230 * self.zoom, (0.04, 0.20, 0.30, 0.40)),
            (cx, cy, 180 * self.zoom, (0.18, 0.14, 0.36, 0.38)),
        ):
            neb = cairo.RadialGradient(nx, ny, 4, nx, ny, max(20.0, nr))
            neb.add_color_stop_rgba(0.0, cr, cg, cb, ca)
            neb.add_color_stop_rgba(1.0, 0.0, 0.0, 0.0, 0.0)
            ctx.set_source(neb)
            ctx.arc(nx, ny, max(20.0, nr), 0, math.tau)
            ctx.fill()

        # 3. Twinkling starfield with soft star bloom
        for i in range(110):
            sx = (i * 211 + 43) % w
            sy = (i * 317 + 71) % h
            sr = 0.7 + (i % 3) * 0.45
            alpha = 0.30 + (i % 5) * 0.14
            if i % 9 == 0:
                sg = cairo.RadialGradient(sx, sy, 0.5, sx, sy, sr * 5.0)
                sg.add_color_stop_rgba(0.0, 0.75, 0.88, 1.0, 0.45)
                sg.add_color_stop_rgba(1.0, 0.0, 0.0, 0.0, 0.0)
                ctx.set_source(sg)
                ctx.arc(sx, sy, sr * 5.0, 0, math.tau)
                ctx.fill()
            ctx.set_source_rgba(0.88, 0.94, 1.0, alpha)
            ctx.arc(sx, sy, sr, 0, math.tau)
            ctx.fill()
        ctx.restore()

        def to_screen(gx: float, gy: float) -> Tuple[float, float]:
            return cx + gx * self.zoom, cy + gy * self.zoom

        # 4. Crisp circular orbital rings (1:1 aspect — zero squashing!)
        ctx.set_line_width(1.0)
        for ring_r in (95.0, 175.0, 260.0, 345.0, 430.0):
            ctx.set_source_rgba(0.42, 0.62, 0.95, 0.13)
            ctx.arc(cx, cy, ring_r * self.zoom, 0, math.tau)
            ctx.stroke()

        by_id = {p.mod_id: p for p in self.planets}

        # 5. Bloomed dependency energy beams (additive outer glow + crisp inner core)
        ctx.save()
        ctx.set_operator(cairo.OPERATOR_ADD)
        for src_id, dst_id, is_missing in self.edges:
            p1 = by_id.get(src_id)
            p2 = by_id.get(dst_id)
            if not p1 or not p2:
                continue
            x1, y1 = to_screen(p1.x, p1.y)
            x2, y2 = to_screen(p2.x, p2.y)
            highlighted = self.selected_id in (src_id, dst_id)
            if is_missing:
                ctx.set_dash([6.0, 4.0])
                ctx.set_source_rgba(1.0, 0.25, 0.22, 0.35 if highlighted else 0.20)
                ctx.set_line_width(6.0 if highlighted else 4.0)
                ctx.move_to(x1, y1)
                ctx.line_to(x2, y2)
                ctx.stroke()
                ctx.set_source_rgba(1.0, 0.45, 0.40, 0.95 if highlighted else 0.65)
                ctx.set_line_width(1.8 if highlighted else 1.2)
                ctx.move_to(x1, y1)
                ctx.line_to(x2, y2)
                ctx.stroke()
            else:
                ctx.set_dash([])
                ctx.set_source_rgba(0.28, 0.72, 1.0, 0.28 if highlighted else 0.10)
                ctx.set_line_width(6.0 if highlighted else 3.5)
                ctx.move_to(x1, y1)
                ctx.line_to(x2, y2)
                ctx.stroke()
                ctx.set_source_rgba(0.55, 0.88, 1.0, 0.92 if highlighted else 0.32)
                ctx.set_line_width(1.8 if highlighted else 1.0)
                ctx.move_to(x1, y1)
                ctx.line_to(x2, y2)
                ctx.stroke()
        ctx.set_dash([])
        ctx.restore()

        # 6. Planets with multi-layer additive bloom halos
        ctx.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        for p in self.planets:
            sx, sy = to_screen(p.x, p.y)
            sr = max(5.5, p.radius * self.zoom)
            if sx < -sr * 4 or sx > w + sr * 4 or sy < -sr * 4 or sy > h + sr * 4:
                continue

            r, g, b = p.color
            alpha = 1.0 if p.enabled or p.is_missing_ghost else 0.38

            # Additive planet atmosphere & bloom glow
            ctx.save()
            ctx.set_operator(cairo.OPERATOR_ADD)
            bloom_r = sr * (2.8 if p.mod_id == self.selected_id else 2.2)
            bglow = cairo.RadialGradient(sx, sy, sr * 0.4, sx, sy, bloom_r)
            if p.warnings:
                bglow.add_color_stop_rgba(0.0, 1.0, 0.35, 0.18, 0.55 * alpha)
                bglow.add_color_stop_rgba(0.5, 1.0, 0.22, 0.12, 0.24 * alpha)
            else:
                bglow.add_color_stop_rgba(0.0, r, g, b, 0.46 * alpha)
                bglow.add_color_stop_rgba(0.5, r, g, b, 0.16 * alpha)
            bglow.add_color_stop_rgba(1.0, 0.0, 0.0, 0.0, 0.0)
            ctx.set_source(bglow)
            ctx.arc(sx, sy, bloom_r, 0, math.tau)
            ctx.fill()
            ctx.restore()

            # Conflict warning ring
            if p.warnings:
                ctx.set_source_rgba(1.0, 0.58, 0.20, 0.95)
                ctx.set_line_width(2.0)
                ctx.arc(sx, sy, sr + 3.5, 0, math.tau)
                ctx.stroke()

            # Selected glowing ring
            if p.mod_id == self.selected_id:
                ctx.set_source_rgba(1.0, 1.0, 1.0, 0.96)
                ctx.set_line_width(2.2)
                ctx.arc(sx, sy, sr + 6.5, 0, math.tau)
                ctx.stroke()

            # Shaded 3D planet sphere
            pat = cairo.RadialGradient(sx - sr * 0.32, sy - sr * 0.32, sr * 0.08, sx, sy, sr)
            pat.add_color_stop_rgba(0.0, min(1.0, r + 0.42), min(1.0, g + 0.42), min(1.0, b + 0.42), alpha)
            pat.add_color_stop_rgba(0.65, r, g, b, alpha)
            pat.add_color_stop_rgba(1.0, r * 0.34, g * 0.34, b * 0.34, alpha)
            ctx.set_source(pat)
            ctx.arc(sx, sy, sr, 0, math.tau)
            ctx.fill()

            # Warning '!' badge
            if p.warnings:
                ctx.set_font_size(max(9.0, sr * 0.72))
                ctx.set_source_rgba(1.0, 1.0, 1.0, 0.98)
                ext_b = ctx.text_extents("!")
                ctx.move_to(sx - ext_b.width * 0.5, sy + ext_b.height * 0.45)
                ctx.show_text("!")

            # Crisp planet label with dark pill backdrop so text never clashes
            if self.zoom >= 0.55 or p.mod_id == self.selected_id or p.radius >= 14.0:
                ctx.set_font_size(max(9.0, min(12.0, 10.5 * max(0.85, self.zoom))))
                lbl = p.name[:18] + ("…" if len(p.name) > 18 else "")
                ext = ctx.text_extents(lbl)
                tx = sx - ext.width * 0.5
                ty = sy + sr + 13.0
                ctx.set_source_rgba(0.02, 0.03, 0.07, 0.65)
                ctx.rectangle(tx - 3, ty - ext.height - 1, ext.width + 6, ext.height + 4)
                ctx.fill()
                ctx.set_source_rgba(0.94, 0.97, 1.0, 0.95 if alpha > 0.5 else 0.55)
                ctx.move_to(tx, ty)
                ctx.show_text(lbl)
