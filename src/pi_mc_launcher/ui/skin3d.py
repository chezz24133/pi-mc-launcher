"""Lightweight interactive 3D Minecraft player & cape viewer using GTK4 + Cairo."""

from __future__ import annotations

import base64
import json
import math
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

from .. import USER_AGENT
from ..game.mojang import download_file

SESSION_PROFILE_URL = "https://sessionserver.mojang.com/session/minecraft/profile"


@dataclass(frozen=True)
class PlayerTextures:
    """Cached local paths for a player's skin and optional cape."""

    skin_path: Optional[Path]
    cape_path: Optional[Path]
    slim: bool = False


def fetch_player_textures(
    uuid_str: str,
    cache_dir: Path,
    force: bool = False,
    max_age_sec: int = 21600,
) -> PlayerTextures:
    """Fetch and cache a player's Mojang skin & cape PNGs by UUID."""
    clean_uuid = uuid_str.replace("-", "").strip().lower()
    if len(clean_uuid) != 32:
        return PlayerTextures(None, None, False)

    skins_dir = cache_dir / "skins"
    skins_dir.mkdir(parents=True, exist_ok=True)
    meta_file = skins_dir / f"{clean_uuid}.json"
    skin_file = skins_dir / f"{clean_uuid}_skin.png"
    cape_file = skins_dir / f"{clean_uuid}_cape.png"

    meta: Optional[dict] = None
    if (
        not force
        and meta_file.is_file()
        and (time.time() - meta_file.stat().st_mtime) < max_age_sec
    ):
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
        except Exception:
            meta = None

    if meta is None:
        try:
            req = urllib.request.Request(
                f"{SESSION_PROFILE_URL}/{clean_uuid}",
                headers={"User-Agent": USER_AGENT},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            skin_url = ""
            cape_url = ""
            slim = False
            for prop in raw.get("properties") or []:
                if prop.get("name") == "textures" and prop.get("value"):
                    tex = json.loads(base64.b64decode(prop["value"]).decode("utf-8"))
                    textures = tex.get("textures") or {}
                    skin_obj = textures.get("SKIN") or {}
                    cape_obj = textures.get("CAPE") or {}
                    skin_url = str(skin_obj.get("url") or "")
                    cape_url = str(cape_obj.get("url") or "")
                    slim = ((skin_obj.get("metadata") or {}).get("model") == "slim")
                    break
            meta = {"skin_url": skin_url, "cape_url": cape_url, "slim": slim}
            meta_file.write_text(json.dumps(meta), encoding="utf-8")
        except Exception:
            if meta_file.is_file():
                try:
                    meta = json.loads(meta_file.read_text(encoding="utf-8"))
                except Exception:
                    return PlayerTextures(None, None, False)
            else:
                return PlayerTextures(None, None, False)

    skin_out: Optional[Path] = None
    cape_out: Optional[Path] = None
    skin_url = str(meta.get("skin_url") or "")
    cape_url = str(meta.get("cape_url") or "")
    slim = bool(meta.get("slim", False))

    if skin_url:
        try:
            if force and skin_file.exists():
                skin_file.unlink()
            download_file(skin_url, skin_file, timeout=10)
            if skin_file.is_file():
                skin_out = skin_file
        except Exception:
            if skin_file.is_file():
                skin_out = skin_file

    if cape_url:
        try:
            if force and cape_file.exists():
                cape_file.unlink()
            download_file(cape_url, cape_file, timeout=10)
            if cape_file.is_file():
                cape_out = cape_file
        except Exception:
            if cape_file.is_file():
                cape_out = cape_file

    return PlayerTextures(skin_path=skin_out, cape_path=cape_out, slim=slim)


def _rgba_image_from_pixbuf(pb: GdkPixbuf.Pixbuf) -> Tuple[int, int, bytes]:
    """Return (width, height, tightly-packed RGBA bytes) from a GdkPixbuf."""
    if not pb.get_has_alpha():
        pb = pb.add_alpha(False, 0, 0, 0)
    w, h = pb.get_width(), pb.get_height()
    stride = pb.get_rowstride()
    raw = pb.get_pixels()
    if stride == w * 4:
        return w, h, bytes(raw)
    out = bytearray(w * h * 4)
    for y in range(h):
        out[y * w * 4 : (y + 1) * w * 4] = raw[y * stride : y * stride + w * 4]
    return w, h, bytes(out)


def _make_default_steve_rgba() -> Tuple[int, int, bytes]:
    """Generate a lightweight 64x64 classic Steve skin RGBA buffer for offline fallback."""
    w, h = 64, 64
    buf = bytearray(w * h * 4)

    def fill(x0: int, y0: int, rw: int, rh: int, rgba: Tuple[int, int, int, int]) -> None:
        r, g, b, a = rgba
        for y in range(max(0, y0), min(h, y0 + rh)):
            for x in range(max(0, x0), min(w, x0 + rw)):
                i = (y * w + x) * 4
                buf[i : i + 4] = bytes((r, g, b, a))

    skin = (198, 150, 118, 255)
    hair = (64, 44, 28, 255)
    eye_w = (245, 245, 245, 255)
    eye_b = (68, 72, 168, 255)
    mouth = (140, 88, 66, 255)
    shirt = (0, 168, 168, 255)
    pants = (58, 56, 150, 255)
    shoe = (78, 78, 84, 255)

    # Head (0, 0, 8x8x8)
    fill(0, 0, 32, 16, skin)
    fill(8, 0, 8, 8, hair)  # top
    fill(0, 8, 32, 2, hair)  # hair band
    fill(24, 8, 8, 6, hair)  # back hair
    fill(9, 12, 1, 1, eye_w)
    fill(10, 12, 1, 1, eye_b)
    fill(13, 12, 1, 1, eye_b)
    fill(14, 12, 1, 1, eye_w)
    fill(10, 14, 4, 1, mouth)

    # Body (16, 16, 8x12x4)
    fill(16, 16, 24, 16, shirt)
    # Right & Left Arms
    fill(40, 16, 16, 16, skin)
    fill(40, 16, 16, 8, shirt)
    fill(32, 48, 16, 16, skin)
    fill(32, 48, 16, 8, shirt)
    fill(48, 16, 4, 4, skin)  # the ends of the hands
    fill(40, 48, 4, 4, skin)
    # Right & Left Legs
    fill(0, 16, 16, 16, pants)
    fill(0, 30, 16, 2, shoe)
    fill(16, 48, 16, 16, pants)
    fill(16, 62, 16, 2, shoe)

    return w, h, bytes(buf)


def _crop_to_cairo_surface(
    img_w: int,
    img_h: int,
    rgba: bytes,
    u: int,
    v: int,
    cw: int,
    ch: int,
    flip_x: bool = False,
) -> Optional[cairo.ImageSurface]:
    """Crop a UV rectangle into a premultiplied ARGB32 Cairo ImageSurface; return None if fully transparent."""
    if cw <= 0 or ch <= 0:
        return None
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, cw, ch)
    stride = surf.get_stride()
    dst = surf.get_data()
    has_visible = False

    for y in range(ch):
        sy = min(img_h - 1, max(0, v + y))
        for x in range(cw):
            sx_off = (cw - 1 - x) if flip_x else x
            sx = min(img_w - 1, max(0, u + sx_off))
            si = (sy * img_w + sx) * 4
            r, g, b, a = rgba[si], rgba[si + 1], rgba[si + 2], rgba[si + 3]
            if a > 0:
                has_visible = True
            # Premultiply alpha into little-endian BGRA for Cairo FORMAT_ARGB32
            if a == 255:
                pr, pg, pb = r, g, b
            elif a == 0:
                pr = pg = pb = 0
            else:
                pr = (r * a + 127) // 255
                pg = (g * a + 127) // 255
                pb = (b * a + 127) // 255
            di = y * stride + x * 4
            dst[di] = pb
            dst[di + 1] = pg
            dst[di + 2] = pr
            dst[di + 3] = a

    if not has_visible:
        return None
    surf.mark_dirty()
    return surf


@dataclass
class _Face3D:
    """A single textured 3D quad belonging to a Minecraft body/outer/cape box."""

    # 4 corners in model space: top-left, top-right, bottom-left, bottom-right
    p00: Tuple[float, float, float]
    p10: Tuple[float, float, float]
    p01: Tuple[float, float, float]
    p11: Tuple[float, float, float]
    normal: Tuple[float, float, float]
    surface: cairo.ImageSurface
    tex_w: int
    tex_h: int
    part: str = "body"  # "head" | "body" | "r_arm" | "l_arm" | "r_leg" | "l_leg" | "cape"
    is_outer: bool = False
    is_cape: bool = False


def _rotate_point(
    pt: Tuple[float, float, float],
    cos_y: float,
    sin_y: float,
    cos_x: float,
    sin_x: float,
) -> Tuple[float, float, float]:
    x, y, z = pt
    # Yaw around Y axis
    x1 = x * cos_y + z * sin_y
    z1 = -x * sin_y + z * cos_y
    # Pitch around X axis
    y2 = y * cos_x - z1 * sin_x
    z2 = y * sin_x + z1 * cos_x
    return x1, y2, z2


def _add_box_faces(
    faces: List[_Face3D],
    img_w: int,
    img_h: int,
    rgba: bytes,
    center: Tuple[float, float, float],
    size: Tuple[float, float, float],
    uv_origin: Tuple[int, int],
    uv_dims: Tuple[int, int, int],
    part: str,
    is_outer: bool = False,
    mirror_x: bool = False,
    scale_uv: float = 1.0,
) -> None:
    """Append the 6 UV-mapped faces of a Minecraft box to `faces`."""
    cx, cy, cz = center
    sx, sy, sz = size
    hx, hy, hz = sx / 2.0, sy / 2.0, sz / 2.0
    u0, v0 = uv_origin
    uw, uh, ud = uv_dims

    def sc(val: int) -> int:
        return max(1, int(round(val * scale_uv)))

    u0s, v0s = int(round(u0 * scale_uv)), int(round(v0 * scale_uv))
    uws, uhs, uds = sc(uw), sc(uh), sc(ud)

    # Box vertices
    # Front (+Z), Back (-Z), Top (+Y), Bottom (-Y), Left (+X), Right (-X)
    defs = [
        # Front (+Z)
        (
            (cx - hx, cy + hy, cz + hz),
            (cx + hx, cy + hy, cz + hz),
            (cx - hx, cy - hy, cz + hz),
            (cx + hx, cy - hy, cz + hz),
            (0.0, 0.0, 1.0),
            (u0s + uds, v0s + uds, uws, uhs),
            mirror_x,
        ),
        # Back (-Z)
        (
            (cx + hx, cy + hy, cz - hz),
            (cx - hx, cy + hy, cz - hz),
            (cx + hx, cy - hy, cz - hz),
            (cx - hx, cy - hy, cz - hz),
            (0.0, 0.0, -1.0),
            (u0s + uds + uws + uds, v0s + uds, uws, uhs),
            mirror_x,
        ),
        # Right (-X, player's right)
        (
            (cx - hx, cy + hy, cz - hz),
            (cx - hx, cy + hy, cz + hz),
            (cx - hx, cy - hy, cz - hz),
            (cx - hx, cy - hy, cz + hz),
            (-1.0, 0.0, 0.0),
            (u0s, v0s + uds, uds, uhs),
            mirror_x,
        ),
        # Left (+X, player's left)
        (
            (cx + hx, cy + hy, cz + hz),
            (cx + hx, cy + hy, cz - hz),
            (cx + hx, cy - hy, cz + hz),
            (cx + hx, cy - hy, cz - hz),
            (1.0, 0.0, 0.0),
            (u0s + uds + uws, v0s + uds, uds, uhs),
            mirror_x,
        ),
        # Top (+Y)
        (
            (cx - hx, cy + hy, cz - hz),
            (cx + hx, cy + hy, cz - hz),
            (cx - hx, cy + hy, cz + hz),
            (cx + hx, cy + hy, cz + hz),
            (0.0, 1.0, 0.0),
            (u0s + uds, v0s, uws, uds),
            mirror_x,
        ),
        # Bottom (-Y)
        (
            (cx - hx, cy - hy, cz + hz),
            (cx + hx, cy - hy, cz + hz),
            (cx - hx, cy - hy, cz - hz),
            (cx + hx, cy - hy, cz - hz),
            (0.0, -1.0, 0.0),
            (u0s + uds + uws, v0s, uws, uds),
            mirror_x,
        ),
    ]

    for p00, p10, p01, p11, normal, (fu, fv, fw, fh), flip in defs:
        surf = _crop_to_cairo_surface(img_w, img_h, rgba, fu, fv, fw, fh, flip_x=flip)
        if surf is None:
            continue
        faces.append(_Face3D(p00, p10, p01, p11, normal, surf, fw, fh, part=part, is_outer=is_outer, is_cape=False))


@dataclass
class _CapeStripTextures:
    """Pre-cropped Cairo surfaces for one horizontal strip of a 16-segment WaveyCapes cape."""

    index: int
    back: Optional[cairo.ImageSurface]
    front: Optional[cairo.ImageSurface]
    left: Optional[cairo.ImageSurface]
    right: Optional[cairo.ImageSurface]
    top: Optional[cairo.ImageSurface]
    bottom: Optional[cairo.ImageSurface]
    w_back: int
    h_strip: int
    w_side: int


CAPE_SEGMENTS = 16


def _extract_cape_strip_textures(img_w: int, img_h: int, rgba: bytes) -> List[_CapeStripTextures]:
    """Pre-crop the cape texture into 16 horizontal 1-pixel strips (like the WaveyCapes mod)."""
    scale_uv = img_w / 64.0

    def sc(v: float) -> int:
        return max(1, int(round(v * scale_uv)))

    strips: List[_CapeStripTextures] = []
    w_back = sc(10)
    w_side = sc(1)
    for i in range(CAPE_SEGMENTS):
        v0 = int(round((1 + i) * scale_uv))
        v1 = int(round((2 + i) * scale_uv))
        h_strip = max(1, v1 - v0)
        strips.append(
            _CapeStripTextures(
                index=i,
                back=_crop_to_cairo_surface(img_w, img_h, rgba, sc(1), v0, w_back, h_strip),
                front=_crop_to_cairo_surface(img_w, img_h, rgba, sc(12), v0, w_back, h_strip),
                right=_crop_to_cairo_surface(img_w, img_h, rgba, 0, v0, w_side, h_strip),
                left=_crop_to_cairo_surface(img_w, img_h, rgba, sc(11), v0, w_side, h_strip),
                top=_crop_to_cairo_surface(img_w, img_h, rgba, sc(1), 0, w_back, sc(1)) if i == 0 else None,
                bottom=(
                    _crop_to_cairo_surface(img_w, img_h, rgba, sc(11), 0, w_back, sc(1))
                    if i == CAPE_SEGMENTS - 1
                    else None
                ),
                w_back=w_back,
                h_strip=h_strip,
                w_side=w_side,
            )
        )
    return strips


def build_wavy_cape_faces(
    strips: List[_CapeStripTextures],
    phase: float = 0.0,
    wind_boost: float = 0.0,
) -> List[_Face3D]:
    """Build articulated 16-segment WaveyCapes 3D faces with travelling sine ripples and wind gusts."""
    if not strips:
        return []

    px, py, pz = 0.0, 11.4, -2.32
    hx = 5.0
    thick = 0.85
    seg_len = 16.0 / len(strips)

    # Dynamic gusting wind envelope
    gust = 0.58 + 0.30 * math.sin(phase * 0.72) + 0.16 * math.sin(phase * 1.73 + 0.9) + wind_boost
    gust = max(0.25, min(1.55, gust))

    # Build spine points (y, z, x_sway) and local normals at each joint i = 0..N
    pts_front: List[Tuple[float, float, float]] = [(px, py, pz)]
    pts_back: List[Tuple[float, float, float]] = []
    seg_angles: List[float] = []

    cy, cz = py, pz
    for i in range(len(strips)):
        t = (i + 0.5) / len(strips)
        # Travelling wave down the cloth + gust lift; clamped >= 6 deg so it never clips into legs
        base_angle = math.radians(10.0) + gust * (0.44 * (t ** 0.85))
        ripple = (0.28 * (t ** 1.15)) * math.sin(phase * 3.1 - t * 4.6)
        flutter = (0.08 * t) * math.sin(phase * 5.7 - t * 8.2)
        ang = max(math.radians(6.0), min(math.radians(74.0), base_angle + ripple + flutter))
        seg_angles.append(ang)

        # Next joint along downward-back direction
        cy -= seg_len * math.cos(ang)
        cz -= seg_len * math.sin(ang)
        t_end = (i + 1) / len(strips)
        sway_x = (0.55 * (t_end ** 1.45)) * math.sin(phase * 1.45 - t_end * 2.3) * (0.7 + 0.4 * gust)
        pts_front.append((px + sway_x, cy, cz))

    # Offset back surface along averaged outward normal at each joint
    for i in range(len(strips) + 1):
        if i == 0:
            ang = seg_angles[0]
        elif i == len(strips):
            ang = seg_angles[-1]
        else:
            ang = 0.5 * (seg_angles[i - 1] + seg_angles[i])
        # Outward back normal is (0, sin(ang), -cos(ang))
        fx, fy, fz = pts_front[i]
        pts_back.append((fx, fy + thick * math.sin(ang), fz - thick * math.cos(ang)))

    faces: List[_Face3D] = []
    for i, st in enumerate(strips):
        ang = seg_angles[i]
        nx_b, ny_b, nz_b = 0.0, math.sin(ang), -math.cos(ang)
        nx_f, ny_f, nz_f = 0.0, -math.sin(ang), math.cos(ang)

        f0x, f0y, f0z = pts_front[i]
        f1x, f1y, f1z = pts_front[i + 1]
        b0x, b0y, b0z = pts_back[i]
        b1x, b1y, b1z = pts_back[i + 1]

        # Outer back (-Z)
        if st.back is not None:
            faces.append(
                _Face3D(
                    (b0x + hx, b0y, b0z),
                    (b0x - hx, b0y, b0z),
                    (b1x + hx, b1y, b1z),
                    (b1x - hx, b1y, b1z),
                    (nx_b, ny_b, nz_b),
                    st.back,
                    st.w_back,
                    st.h_strip,
                    part="cape",
                    is_outer=False,
                    is_cape=True,
                )
            )
        # Inner front (+Z)
        if st.front is not None:
            faces.append(
                _Face3D(
                    (f0x - hx, f0y, f0z),
                    (f0x + hx, f0y, f0z),
                    (f1x - hx, f1y, f1z),
                    (f1x + hx, f1y, f1z),
                    (nx_f, ny_f, nz_f),
                    st.front,
                    st.w_back,
                    st.h_strip,
                    part="cape",
                    is_outer=False,
                    is_cape=True,
                )
            )
        # Right edge (-X)
        if st.right is not None:
            faces.append(
                _Face3D(
                    (b0x - hx, b0y, b0z),
                    (f0x - hx, f0y, f0z),
                    (b1x - hx, b1y, b1z),
                    (f1x - hx, f1y, f1z),
                    (-1.0, 0.0, 0.0),
                    st.right,
                    st.w_side,
                    st.h_strip,
                    part="cape",
                    is_outer=False,
                    is_cape=True,
                )
            )
        # Left edge (+X)
        if st.left is not None:
            faces.append(
                _Face3D(
                    (f0x + hx, f0y, f0z),
                    (b0x + hx, b0y, b0z),
                    (f1x + hx, f1y, f1z),
                    (b1x + hx, b1y, b1z),
                    (1.0, 0.0, 0.0),
                    st.left,
                    st.w_side,
                    st.h_strip,
                    part="cape",
                    is_outer=False,
                    is_cape=True,
                )
            )
        # Top cap (strip 0)
        if st.top is not None:
            faces.append(
                _Face3D(
                    (b0x - hx, b0y, b0z),
                    (b0x + hx, b0y, b0z),
                    (f0x - hx, f0y, f0z),
                    (f0x + hx, f0y, f0z),
                    (0.0, math.cos(ang), math.sin(ang)),
                    st.top,
                    st.w_back,
                    st.w_side,
                    part="cape",
                    is_outer=False,
                    is_cape=True,
                )
            )
        # Bottom cap (last strip)
        if st.bottom is not None:
            faces.append(
                _Face3D(
                    (f1x - hx, f1y, f1z),
                    (f1x + hx, f1y, f1z),
                    (b1x - hx, b1y, b1z),
                    (b1x + hx, b1y, b1z),
                    (0.0, -math.cos(ang), -math.sin(ang)),
                    st.bottom,
                    st.w_back,
                    st.w_side,
                    part="cape",
                    is_outer=False,
                    is_cape=True,
                )
            )
    return faces


def _add_cape_faces(
    faces: List[_Face3D],
    img_w: int,
    img_h: int,
    rgba: bytes,
    phase: float = 0.0,
) -> List[_CapeStripTextures]:
    """Build articulated WaveyCapes-style cape faces and return pre-cropped strip textures."""
    strips = _extract_cape_strip_textures(img_w, img_h, rgba)
    faces.extend(build_wavy_cape_faces(strips, phase=phase))
    return strips


def build_player_faces(
    skin_path: Optional[Path] = None,
    cape_path: Optional[Path] = None,
    slim: bool = False,
) -> Tuple[List[_Face3D], bool]:
    """Build all 3D faces for a Minecraft player (inner body, outer layer, and optional cape)."""
    if skin_path is not None and skin_path.is_file():
        pb = GdkPixbuf.Pixbuf.new_from_file(str(skin_path))
        sw, sh, srgba = _rgba_image_from_pixbuf(pb)
    else:
        sw, sh, srgba = _make_default_steve_rgba()

    is_legacy = sh * 2 == sw  # 64x32 legacy skin
    scale_uv = sw / 64.0
    arm_w = 3 if slim else 4
    arm_cx = 4.0 + arm_w / 2.0

    faces: List[_Face3D] = []

    # Inner body (6 boxes)
    _add_box_faces(faces, sw, sh, srgba, (0, 16, 0), (8, 8, 8), (0, 0), (8, 8, 8), "head", False, False, scale_uv)
    _add_box_faces(faces, sw, sh, srgba, (0, 6, 0), (8, 12, 4), (16, 16), (8, 12, 4), "body", False, False, scale_uv)
    _add_box_faces(faces, sw, sh, srgba, (-arm_cx, 6, 0), (arm_w, 12, 4), (40, 16), (arm_w, 12, 4), "r_arm", False, False, scale_uv)
    _add_box_faces(
        faces,
        sw,
        sh,
        srgba,
        (arm_cx, 6, 0),
        (arm_w, 12, 4),
        (40, 16) if is_legacy else (32, 48),
        (arm_w, 12, 4),
        "l_arm",
        False,
        is_legacy,
        scale_uv,
    )
    _add_box_faces(faces, sw, sh, srgba, (-2, -6, 0), (4, 12, 4), (0, 16), (4, 12, 4), "r_leg", False, False, scale_uv)
    _add_box_faces(
        faces,
        sw,
        sh,
        srgba,
        (2, -6, 0),
        (4, 12, 4),
        (0, 16) if is_legacy else (16, 48),
        (4, 12, 4),
        "l_leg",
        False,
        is_legacy,
        scale_uv,
    )

    # Outer layer (transparent hat, jacket, sleeves, pants)
    _add_box_faces(faces, sw, sh, srgba, (0, 16, 0), (9.0, 9.0, 9.0), (32, 0), (8, 8, 8), "head", True, False, scale_uv)
    if not is_legacy:
        _add_box_faces(faces, sw, sh, srgba, (0, 6, 0), (8.5, 12.5, 4.5), (16, 32), (8, 12, 4), "body", True, False, scale_uv)
        _add_box_faces(faces, sw, sh, srgba, (-arm_cx, 6, 0), (arm_w + 0.5, 12.5, 4.5), (40, 32), (arm_w, 12, 4), "r_arm", True, False, scale_uv)
        _add_box_faces(faces, sw, sh, srgba, (arm_cx, 6, 0), (arm_w + 0.5, 12.5, 4.5), (48, 48), (arm_w, 12, 4), "l_arm", True, False, scale_uv)
        _add_box_faces(faces, sw, sh, srgba, (-2, -6, 0), (4.5, 12.5, 4.5), (0, 32), (4, 12, 4), "r_leg", True, False, scale_uv)
        _add_box_faces(faces, sw, sh, srgba, (2, -6, 0), (4.5, 12.5, 4.5), (0, 48), (4, 12, 4), "l_leg", True, False, scale_uv)

    has_cape = False
    if cape_path is not None and cape_path.is_file():
        try:
            cpb = GdkPixbuf.Pixbuf.new_from_file(str(cape_path))
            cw, ch, crgba = _rgba_image_from_pixbuf(cpb)
            _add_cape_faces(faces, cw, ch, crgba)
            has_cape = True
        except Exception:
            has_cape = False

    return faces, has_cape


class SkinViewer3D(Gtk.Box):
    """Interactive drag-to-rotate 3D mini Minecraft player widget with outer layer & cape."""

    DEFAULT_YAW = -28.0
    DEFAULT_PITCH = 10.0
    RENDER_W = 220
    RENDER_H = 220

    def __init__(self) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.add_css_class("card")
        self.set_size_request(200, -1)

        self.yaw_deg = self.DEFAULT_YAW
        self.pitch_deg = self.DEFAULT_PITCH
        self._drag_start_yaw = self.yaw_deg
        self._drag_start_pitch = self.pitch_deg
        self.show_outer = True
        self.show_cape = True
        self.wavy_cape_enabled = True
        self.has_cape = False
        self.faces: List[_Face3D] = []
        self._cape_strips: List[_CapeStripTextures] = []
        self._wave_phase = 0.0
        self._wind_boost = 0.0
        self._anim_source_id: int = 0
        self._last_anim_ts = time.monotonic()

        self.name_lbl = Gtk.Label(label="Player Preview")
        self.name_lbl.add_css_class("caption-heading")
        self.name_lbl.set_margin_top(8)
        self.append(self.name_lbl)

        self.canvas = Gtk.Picture(vexpand=True, hexpand=True)
        self.canvas.set_content_fit(Gtk.ContentFit.CONTAIN)
        self.canvas.set_can_shrink(True)
        self.canvas.set_size_request(185, 185)
        self.canvas.set_cursor(Gdk.Cursor.new_from_name("grab"))
        self.canvas.set_tooltip_text("Drag to rotate 3D player")

        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        drag.connect("drag-end", self._on_drag_end)
        self.canvas.add_controller(drag)
        self.append(self.canvas)

        ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4, halign=Gtk.Align.CENTER)
        ctrl.set_margin_bottom(8)
        ctrl.set_margin_start(6)
        ctrl.set_margin_end(6)

        self.outer_btn = Gtk.ToggleButton(label="Outer", active=True, tooltip_text="Toggle outer skin layer")
        self.outer_btn.add_css_class("flat")
        self.outer_btn.connect("toggled", self._on_toggle_outer)

        self.cape_btn = Gtk.ToggleButton(label="Cape", active=True, sensitive=False, tooltip_text="Toggle cape")
        self.cape_btn.add_css_class("flat")
        self.cape_btn.connect("toggled", self._on_toggle_cape)

        reset_btn = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Reset camera angle")
        reset_btn.add_css_class("flat")
        reset_btn.connect("clicked", lambda _b: self.reset_view())

        ctrl.append(self.outer_btn)
        ctrl.append(self.cape_btn)
        ctrl.append(reset_btn)
        self.append(ctrl)

        self.set_textures(None, None, False, "Player")
        self.connect("destroy", lambda _w: self._stop_animation())
        self.connect("map", lambda _w: self._start_animation())

    def _start_animation(self) -> None:
        if self._anim_source_id == 0 and self.has_cape and self.show_cape and self.wavy_cape_enabled:
            self._last_anim_ts = time.monotonic()
            self._anim_source_id = GLib.timeout_add(42, self._on_anim_tick)

    def set_wavy_cape_enabled(self, enabled: bool) -> None:
        self.wavy_cape_enabled = bool(enabled)
        if self.wavy_cape_enabled and self.has_cape and self.show_cape:
            self._start_animation()
        else:
            self._stop_animation()
            self._wave_phase = 0.0
            self._wind_boost = 0.0
            self._render_frame()

    def _stop_animation(self) -> None:
        if self._anim_source_id != 0:
            GLib.source_remove(self._anim_source_id)
            self._anim_source_id = 0

    def _on_anim_tick(self) -> bool:
        if not (self.has_cape and self.show_cape and self._cape_strips and self.get_mapped()):
            self._anim_source_id = 0
            return False
        now = time.monotonic()
        dt = min(0.1, max(0.01, now - self._last_anim_ts))
        self._last_anim_ts = now
        self._wave_phase = (self._wave_phase + dt * 2.2) % (math.tau * 100.0)
        self._wind_boost *= max(0.0, 1.0 - dt * 3.5)
        self._render_frame()
        return True

    def set_textures(
        self,
        skin_path: Optional[Path],
        cape_path: Optional[Path],
        slim: bool,
        label: str,
    ) -> None:
        """Load skin & cape textures into 3D faces and render immediately."""
        self.name_lbl.set_text(label)
        all_faces, self.has_cape = build_player_faces(skin_path, cape_path, slim=slim)
        # Keep non-cape body faces static; pre-crop cape into 16 strips for fast wavy wind animation
        self.faces = [f for f in all_faces if not f.is_cape]
        self._cape_strips = []
        if cape_path is not None and cape_path.is_file():
            try:
                cpb = GdkPixbuf.Pixbuf.new_from_file(str(cape_path))
                cw, ch, crgba = _rgba_image_from_pixbuf(cpb)
                self._cape_strips = _extract_cape_strip_textures(cw, ch, crgba)
                self.has_cape = bool(self._cape_strips)
            except Exception:
                self._cape_strips = []
                self.has_cape = False
        self.cape_btn.set_sensitive(self.has_cape)
        if self.has_cape and self.show_cape:
            self._start_animation()
        else:
            self._stop_animation()
        self._render_frame()

    def reset_view(self) -> None:
        self.yaw_deg = self.DEFAULT_YAW
        self.pitch_deg = self.DEFAULT_PITCH
        self._render_frame()

    def _on_toggle_outer(self, btn: Gtk.ToggleButton) -> None:
        self.show_outer = btn.get_active()
        self._render_frame()

    def _on_toggle_cape(self, btn: Gtk.ToggleButton) -> None:
        self.show_cape = btn.get_active()
        if self.has_cape and self.show_cape:
            self._start_animation()
        else:
            self._stop_animation()
        self._render_frame()

    def _on_drag_begin(self, _gesture: Gtk.GestureDrag, _x: float, _y: float) -> None:
        self._drag_start_yaw = self.yaw_deg
        self._drag_start_pitch = self.pitch_deg
        self.canvas.set_cursor(Gdk.Cursor.new_from_name("grabbing"))

    def _on_drag_update(self, _gesture: Gtk.GestureDrag, dx: float, dy: float) -> None:
        prev_yaw = self.yaw_deg
        self.yaw_deg = (self._drag_start_yaw + dx * 0.9) % 360.0
        self.pitch_deg = max(-75.0, min(75.0, self._drag_start_pitch + dy * 0.6))
        # Turning the player kicks up a subtle breeze on the cape
        delta = abs(self.yaw_deg - prev_yaw)
        if delta > 180.0:
            delta = 360.0 - delta
        self._wind_boost = min(0.65, self._wind_boost + delta * 0.015)
        self._render_frame()

    def _on_drag_end(self, _gesture: Gtk.GestureDrag, _dx: float, _dy: float) -> None:
        self.canvas.set_cursor(Gdk.Cursor.new_from_name("grab"))

    def _render_frame(self) -> None:
        """Render the 3D player to an offscreen Cairo surface and upload as Gdk.MemoryTexture."""
        w, h = self.RENDER_W, self.RENDER_H
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        ctx = cairo.Context(surf)
        self._on_draw(self.canvas, ctx, w, h)
        surf.flush()
        tex = Gdk.MemoryTexture.new(
            w,
            h,
            Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED,
            GLib.Bytes.new(bytes(surf.get_data())),
            surf.get_stride(),
        )
        self.canvas.set_paintable(tex)

    def _on_draw(self, _area: Gtk.DrawingArea, ctx: cairo.Context, width: int, height: int) -> None:
        if not self.faces or width <= 2 or height <= 2:
            return

        yaw = math.radians(self.yaw_deg)
        pitch = math.radians(self.pitch_deg)
        cos_y, sin_y = math.cos(yaw), math.sin(yaw)
        cos_x, sin_x = math.cos(pitch), math.sin(pitch)

        # Fit 32-unit tall player (+ padding for cape/hat) nicely inside canvas
        scale = min(width / 24.0, height / 38.0)
        ox = width * 0.5
        oy = height * 0.56  # center around Y=+4 (mid-torso)

        # Exact camera view direction in model space (pointing toward camera)
        vx = -sin_y * cos_x
        vy = sin_x
        vz = cos_y * cos_x

        # Exact BSP part ordering using separating planes:
        #   Z = -2.275 separates Cape (-Z) from Player Body (+Z)
        #   Y = 12 and Y = 0 separate Head, Torso+Arms, and Legs
        #   X = -4, 0, +4 separate Right Arm / Body / Left Arm and Right Leg / Left Leg
        legs_order = ["r_leg", "l_leg"] if vx >= 0 else ["l_leg", "r_leg"]
        torso_order = ["r_arm", "body", "l_arm"] if vx >= 0 else ["l_arm", "body", "r_arm"]
        if vy >= 0:
            body_parts = legs_order + torso_order + ["head"]
        else:
            body_parts = ["head"] + torso_order + legs_order
        part_order = (body_parts + ["cape"]) if vz < 0 else (["cape"] + body_parts)

        by_part: dict[str, List[_Face3D]] = {}
        for face in self.faces:
            if face.is_outer and not self.show_outer:
                continue
            by_part.setdefault(face.part, []).append(face)
        if self.show_cape and self._cape_strips:
            by_part["cape"] = build_wavy_cape_faces(
                self._cape_strips, phase=self._wave_phase, wind_boost=self._wind_boost
            )

        # Directional light from top-front-right
        lx, ly, lz = 0.25, 0.55, 0.80

        def _draw_face(face: _Face3D, r00, r10, r01, rn) -> None:
            x00, y00 = ox + r00[0] * scale, oy - (r00[1] - 4.0) * scale
            x10, y10 = ox + r10[0] * scale, oy - (r10[1] - 4.0) * scale
            x01, y01 = ox + r01[0] * scale, oy - (r01[1] - 4.0) * scale

            tw, th = float(face.tex_w), float(face.tex_h)
            xx, yx = (x10 - x00) / tw, (y10 - y00) / tw
            xy, yy = (x01 - x00) / th, (y01 - y00) / th
            det = xx * yy - xy * yx
            if abs(det) < 1e-6:
                return

            ctx.save()
            ctx.transform(cairo.Matrix(xx, yx, xy, yy, x00, y00))
            pat = cairo.SurfacePattern(face.surface)
            pat.set_filter(cairo.FILTER_NEAREST)
            pat.set_extend(cairo.EXTEND_PAD)
            ctx.set_source(pat)
            if face.is_cape:
                # Disable subpixel AA and overlap strip seams slightly to eliminate hairline gaps between waves
                ctx.set_antialias(cairo.ANTIALIAS_NONE)
                pad_y = 0.12
                ctx.rectangle(0.0, -pad_y, tw, th + pad_y * 2.0)
                ctx.fill()
            else:
                ctx.rectangle(0, 0, tw, th)
                ctx.fill()

            # Subtle directional shading (alpha-masked for outer layer so transparent pixels stay transparent)
            ndotl = abs(rn[0] * lx + rn[1] * ly + rn[2] * lz) if face.is_outer else max(0.0, rn[0] * lx + rn[1] * ly + rn[2] * lz)
            shade = max(0.0, min(0.22, (1.0 - ndotl) * 0.22))
            if shade > 0.01:
                ctx.set_source_rgba(0.0, 0.0, 0.0, shade)
                if face.is_cape:
                    ctx.rectangle(0.0, -0.12, tw, th + 0.24)
                    ctx.fill()
                else:
                    ctx.mask_surface(face.surface, 0, 0)
            ctx.restore()

        # Render each body part in exact BSP order; within each part render concentric shells:
        # 1) back-facing outer shell (visible through transparent cutouts)
        # 2) front-facing inner solid box
        # 3) front-facing outer shell
        for part_name in part_order:
            pfaces = by_part.get(part_name)
            if not pfaces:
                continue
            outer_back = []
            inner_front = []
            outer_front = []
            for face in pfaces:
                rn = _rotate_point(face.normal, cos_y, sin_y, cos_x, sin_x)
                r00 = _rotate_point(face.p00, cos_y, sin_y, cos_x, sin_x)
                r10 = _rotate_point(face.p10, cos_y, sin_y, cos_x, sin_x)
                r01 = _rotate_point(face.p01, cos_y, sin_y, cos_x, sin_x)
                if face.is_outer:
                    if rn[2] < 0.0:
                        outer_back.append((face, r00, r10, r01, rn))
                    else:
                        outer_front.append((face, r00, r10, r01, rn))
                else:
                    if rn[2] >= -0.01:
                        inner_front.append((face, r00, r10, r01, rn))

            if part_name == "cape":
                # Depth-sort wavy cape strips back-to-front so folds never overlap incorrectly
                inner_front.sort(
                    key=lambda it: (it[1][2] + it[2][2] + it[3][2]) / 3.0
                )

            for item in outer_back:
                _draw_face(*item)
            for item in inner_front:
                _draw_face(*item)
            for item in outer_front:
                _draw_face(*item)
