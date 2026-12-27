"""Interactive 3D Minecraft World Preview with real Anvil chunk loading, infinite chunk gen,
official Minecraft block textures & models, and Roblox Studio camera controls (WASD/QE + Drag Look)."""

from __future__ import annotations

import gzip
import hashlib
import math
import struct
import time
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402


@dataclass(frozen=True)
class WorldPreviewInfo:
    """Metadata extracted from a Minecraft save's level.dat & world_gen_settings.dat."""

    name: str
    seed: int
    game_type: str = "Survival"
    spawn_x: int = 0
    spawn_z: int = 0
    is_flat: bool = False
    region_dir: Optional[Path] = None


# Fallback RGB colors if a block has no texture loaded
BLOCK_FALLBACK_RGB: Dict[str, Tuple[float, float, float]] = {
    "grass_block": (0.42, 0.72, 0.28),
    "dirt": (0.54, 0.38, 0.25),
    "coarse_dirt": (0.48, 0.34, 0.22),
    "stone": (0.50, 0.52, 0.54),
    "cobblestone": (0.46, 0.46, 0.48),
    "deepslate": (0.30, 0.31, 0.34),
    "bedrock": (0.24, 0.24, 0.26),
    "sand": (0.86, 0.81, 0.57),
    "gravel": (0.52, 0.50, 0.49),
    "water": (0.18, 0.48, 0.86),
    "oak_log": (0.44, 0.31, 0.17),
    "oak_planks": (0.64, 0.50, 0.30),
    "oak_leaves": (0.24, 0.56, 0.20),
    "snow_block": (0.93, 0.96, 0.99),
    "glass": (0.76, 0.90, 0.96),
    "bricks": (0.62, 0.30, 0.24),
    "gold_block": (0.95, 0.78, 0.22),
    "iron_block": (0.82, 0.84, 0.86),
    "diamond_block": (0.30, 0.86, 0.84),
    "torch": (0.98, 0.78, 0.24),
    "poppy": (0.86, 0.16, 0.16),
    "dandelion": (0.96, 0.86, 0.18),
    "short_grass": (0.38, 0.68, 0.24),
}

AIR_NAMES = {"air", "cave_air", "void_air"}


# ----------------------------------------------------------------------
# Minimal pure-Python NBT + Anvil (.mca) chunk reader
# ----------------------------------------------------------------------


class _NbtReader:
    """Fast binary NBT parser for Minecraft chunk sections."""

    __slots__ = ("data", "pos", "length")

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0
        self.length = len(data)

    def _read_u16(self) -> int:
        v = struct.unpack_from(">H", self.data, self.pos)[0]
        self.pos += 2
        return v

    def _read_str(self) -> str:
        n = self._read_u16()
        s = self.data[self.pos : self.pos + n].decode("utf-8", errors="replace")
        self.pos += n
        return s

    def read_payload(self, tag: int) -> Any:
        if tag == 1:  # Byte
            v = struct.unpack_from(">b", self.data, self.pos)[0]
            self.pos += 1
            return v
        if tag == 2:  # Short
            v = struct.unpack_from(">h", self.data, self.pos)[0]
            self.pos += 2
            return v
        if tag == 3:  # Int
            v = struct.unpack_from(">i", self.data, self.pos)[0]
            self.pos += 4
            return v
        if tag == 4:  # Long
            v = struct.unpack_from(">q", self.data, self.pos)[0]
            self.pos += 8
            return v
        if tag == 5:  # Float
            v = struct.unpack_from(">f", self.data, self.pos)[0]
            self.pos += 4
            return v
        if tag == 6:  # Double
            v = struct.unpack_from(">d", self.data, self.pos)[0]
            self.pos += 8
            return v
        if tag == 7:  # ByteArray
            n = struct.unpack_from(">i", self.data, self.pos)[0]
            self.pos += 4
            out = self.data[self.pos : self.pos + n]
            self.pos += n
            return out
        if tag == 8:  # String
            return self._read_str()
        if tag == 9:  # List
            elem_tag = self.data[self.pos]
            self.pos += 1
            n = struct.unpack_from(">i", self.data, self.pos)[0]
            self.pos += 4
            return [self.read_payload(elem_tag) for _ in range(max(0, n))]
        if tag == 10:  # Compound
            comp: Dict[str, Any] = {}
            while self.pos < self.length:
                sub_tag = self.data[self.pos]
                self.pos += 1
                if sub_tag == 0:
                    break
                name = self._read_str()
                comp[name] = self.read_payload(sub_tag)
            return comp
        if tag == 11:  # IntArray
            n = struct.unpack_from(">i", self.data, self.pos)[0]
            self.pos += 4
            out = struct.unpack_from(f">{n}i", self.data, self.pos)
            self.pos += 4 * n
            return out
        if tag == 12:  # LongArray
            n = struct.unpack_from(">i", self.data, self.pos)[0]
            self.pos += 4
            out = struct.unpack_from(f">{n}q", self.data, self.pos)
            self.pos += 8 * n
            return out
        raise ValueError(f"Unknown NBT tag {tag}")

    def read_root(self) -> Dict[str, Any]:
        if self.pos >= self.length:
            return {}
        tag = self.data[self.pos]
        self.pos += 1
        if tag != 10:
            return {}
        _ = self._read_str()
        return self.read_payload(10)


def read_level_dat_info(world_dir: Path) -> WorldPreviewInfo:
    """Read Minecraft save metadata from level.dat + data/minecraft/world_gen_settings.dat (1.18 – 26.x)."""
    fallback_seed = int(hashlib.sha1(world_dir.name.encode("utf-8", errors="ignore")).hexdigest()[:12], 16)

    # Support both modern 26.x `dimensions/minecraft/overworld/region` and classic `region`
    region_dir: Optional[Path] = None
    for cand in (
        world_dir / "dimensions" / "minecraft" / "overworld" / "region",
        world_dir / "region",
    ):
        if cand.is_dir():
            region_dir = cand
            break

    blobs: List[bytes] = []
    for dat_path in (
        world_dir / "level.dat",
        world_dir / "data" / "minecraft" / "world_gen_settings.dat",
    ):
        if dat_path.is_file():
            try:
                blobs.append(gzip.decompress(dat_path.read_bytes()))
            except Exception:
                pass

    if not blobs:
        return WorldPreviewInfo(name=world_dir.name, seed=fallback_seed, region_dir=region_dir)

    name = world_dir.name
    seed = fallback_seed
    game_type = "Survival"
    spawn_x = 0
    spawn_z = 0
    is_flat = any(b"minecraft:flat" in b for b in blobs)

    for raw in blobs:
        def _find_str(key: bytes) -> Optional[str]:
            needle = b"\x08" + struct.pack(">H", len(key)) + key
            idx = raw.find(needle)
            if idx < 0:
                return None
            pos = idx + len(needle)
            if pos + 2 > len(raw):
                return None
            slen = struct.unpack(">H", raw[pos : pos + 2])[0]
            if pos + 2 + slen > len(raw):
                return None
            return raw[pos + 2 : pos + 2 + slen].decode("utf-8", errors="replace")

        def _find_long(key: bytes) -> Optional[int]:
            needle = b"\x04" + struct.pack(">H", len(key)) + key
            idx = raw.find(needle)
            if idx < 0:
                return None
            pos = idx + len(needle)
            if pos + 8 > len(raw):
                return None
            return struct.unpack(">q", raw[pos : pos + 8])[0]

        def _find_int(key: bytes) -> Optional[int]:
            needle = b"\x03" + struct.pack(">H", len(key)) + key
            idx = raw.find(needle)
            if idx < 0:
                return None
            pos = idx + len(needle)
            if pos + 4 > len(raw):
                return None
            return struct.unpack(">i", raw[pos : pos + 4])[0]

        n = _find_str(b"LevelName")
        if n:
            name = n
        s = _find_long(b"seed") or _find_long(b"RandomSeed")
        if s is not None:
            seed = s
        gt = _find_int(b"GameType")
        if gt is not None:
            game_type = {0: "Survival", 1: "Creative", 2: "Adventure", 3: "Spectator"}.get(gt, "Survival")
        sx = _find_int(b"SpawnX")
        sz = _find_int(b"SpawnZ")
        if sx is not None:
            spawn_x = sx
        if sz is not None:
            spawn_z = sz

    return WorldPreviewInfo(
        name=name,
        seed=seed,
        game_type=game_type,
        spawn_x=spawn_x,
        spawn_z=spawn_z,
        is_flat=is_flat,
        region_dir=region_dir,
    )


def _short_block_name(raw_name: str) -> str:
    if ":" in raw_name:
        return raw_name.split(":", 1)[1].strip().lower()
    return raw_name.strip().lower()


def load_anvil_chunk(region_dir: Path, cx: int, cz: int) -> Optional[Dict[Tuple[int, int, int], str]]:
    """
    Read a real 16x16 Minecraft Anvil chunk from r.<rx>.<rz>.mca.
    Returns dict[(world_x, world_y, world_z)] -> short block name for visible surface & built blocks,
    or None if the chunk doesn't exist in the region file.
    """
    rx, rz = cx >> 5, cz >> 5
    mca = region_dir / f"r.{rx}.{rz}.mca"
    if not mca.is_file() or mca.stat().st_size < 8192:
        return None

    lx, lz = cx & 31, cz & 31
    idx = 4 * (lx + lz * 32)
    try:
        with mca.open("rb") as f:
            f.seek(idx)
            loc = f.read(4)
            if len(loc) < 4:
                return None
            sector_offset = (loc[0] << 16) | (loc[1] << 8) | loc[2]
            sector_count = loc[3]
            if sector_offset == 0 or sector_count == 0:
                return None
            f.seek(sector_offset * 4096)
            hdr = f.read(5)
            if len(hdr) < 5:
                return None
            length = struct.unpack(">I", hdr[:4])[0]
            comp_type = hdr[4]
            payload = f.read(max(0, length - 1))

        if comp_type == 1:
            raw_nbt = gzip.decompress(payload)
        elif comp_type == 2:
            raw_nbt = zlib.decompress(payload)
        elif comp_type == 3:
            raw_nbt = payload
        else:
            return None

        root = _NbtReader(raw_nbt).read_root()
    except Exception:
        return None

    sections = root.get("sections") or (root.get("Level") or {}).get("Sections") or []
    if not isinstance(sections, list):
        return None

    # Decode sections into a full chunk column map (only non-air blocks)
    all_blocks: Dict[Tuple[int, int, int], str] = {}
    base_x, base_z = cx * 16, cz * 16

    for sec in sections:
        if not isinstance(sec, dict):
            continue
        sy = sec.get("Y")
        if not isinstance(sy, int):
            continue
        bs = sec.get("block_states")
        if not isinstance(bs, dict):
            continue
        palette_raw = bs.get("palette") or []
        if not palette_raw:
            continue
        palette = [
            _short_block_name(p if isinstance(p, str) else str(p.get("Name") or "air"))
            for p in palette_raw
            if isinstance(p, (str, dict))
        ]
        if not palette:
            continue

        # Fast path: single-block section (all air or uniform layer)
        if len(palette) == 1:
            bname = palette[0]
            if bname in AIR_NAMES:
                continue
            y0 = sy * 16
            # Only populate top & bottom layers of uniform solid sections to keep memory light
            for dy in (0, 15):
                wy = y0 + dy
                for dz in range(16):
                    for dx in range(16):
                        all_blocks[(base_x + dx, wy, base_z + dz)] = bname
            continue

        data_longs = bs.get("data")
        if not data_longs:
            continue
        bits = max(4, (len(palette) - 1).bit_length())
        per_long = 64 // bits
        mask = (1 << bits) - 1
        y0 = sy * 16

        for i in range(4096):
            long_idx = i // per_long
            if long_idx >= len(data_longs):
                break
            bit_off = (i % per_long) * bits
            p_idx = ((data_longs[long_idx] & 0xFFFFFFFFFFFFFFFF) >> bit_off) & mask
            if p_idx >= len(palette):
                continue
            bname = palette[p_idx]
            if bname in AIR_NAMES:
                continue
            dx = i & 15
            dz = (i >> 4) & 15
            dy = (i >> 8) & 15
            all_blocks[(base_x + dx, y0 + dy, base_z + dz)] = bname

    # Keep only exposed blocks (adjacent to air/water/glass or chunk boundary) for fast 3D rendering!
    exposed: Dict[Tuple[int, int, int], str] = {}
    for pos, bname in all_blocks.items():
        x, y, z = pos
        if (
            (x, y + 1, z) not in all_blocks
            or (x + 1, y, z) not in all_blocks
            or (x - 1, y, z) not in all_blocks
            or (x, y, z + 1) not in all_blocks
            or (x, y, z - 1) not in all_blocks
            or (x, y - 1, z) not in all_blocks
        ):
            exposed[pos] = bname
    return exposed


# ----------------------------------------------------------------------
# Infinite Procedural Chunk Generator (Superflat or Seeded Terrain)
# ----------------------------------------------------------------------


def _hash2d(ix: int, iz: int, seed: int) -> float:
    n = (ix * 374761393 + iz * 668265263 + (seed & 0xFFFFFFFF) * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFF) / 65535.0


def _value_noise(x: float, z: float, seed: int) -> float:
    ix, iz = math.floor(x), math.floor(z)
    fx, fz = x - ix, z - iz
    ux, uz = fx * fx * (3.0 - 2.0 * fx), fz * fz * (3.0 - 2.0 * fz)
    v00 = _hash2d(ix, iz, seed)
    v10 = _hash2d(ix + 1, iz, seed)
    v01 = _hash2d(ix, iz + 1, seed)
    v11 = _hash2d(ix + 1, iz + 1, seed)
    a = v00 + (v10 - v00) * ux
    b = v01 + (v11 - v01) * ux
    return a + (b - a) * uz


def generate_procedural_chunk(cx: int, cz: int, seed: int, is_flat: bool = False) -> Dict[Tuple[int, int, int], str]:
    """Generate a 16x16 chunk (Superflat at y=-61 or seeded hills/trees/water) for infinite streaming."""
    blocks: Dict[Tuple[int, int, int], str] = {}
    bx0, bz0 = cx * 16, cz * 16

    if is_flat:
        for dx in range(16):
            for dz in range(16):
                wx, wz = bx0 + dx, bz0 + dz
                blocks[(wx, -61, wz)] = "grass_block"
                blocks[(wx, -62, wz)] = "dirt"
                # Scatter occasional flowers on superflat so movement feels alive
                h = _hash2d(wx * 3, wz * 5, seed ^ 0x1234)
                if h > 0.985:
                    blocks[(wx, -60, wz)] = "poppy" if (wx + wz) % 2 == 0 else "dandelion"
        return blocks

    sea_level = 2
    heights: Dict[Tuple[int, int], int] = {}
    for dx in range(16):
        for dz in range(16):
            wx, wz = bx0 + dx, bz0 + dz
            n1 = _value_noise(wx * 0.08, wz * 0.08, seed)
            n2 = _value_noise(wx * 0.22 + 17.3, wz * 0.22 - 9.1, seed ^ 0x5A5A)
            h = int(round(0.5 + n1 * 6.0 + n2 * 2.5))
            heights[(wx, wz)] = h

            top_block = "snow_block" if h >= 7 else ("sand" if h <= sea_level else "grass_block")
            blocks[(wx, h, wz)] = top_block
            if h > 0:
                blocks[(wx, h - 1, wz)] = "sand" if h <= sea_level else "dirt"
            if h < sea_level:
                blocks[(wx, sea_level, wz)] = "water"
            elif h > sea_level and h < 7:
                fh = _hash2d(wx * 11, wz * 17, seed ^ 0x4444)
                if fh > 0.97:
                    blocks[(wx, h + 1, wz)] = "poppy" if (wx ^ wz) & 1 else "dandelion"

    # Sparse oak trees inside chunk interior
    for dx in range(2, 14, 4):
        for dz in range(2, 14, 4):
            wx, wz = bx0 + dx, bz0 + dz
            h = heights[(wx, wz)]
            if h > sea_level and h < 7 and _hash2d(wx * 7, wz * 13, seed ^ 0xBEEF) > 0.86:
                for ty in range(1, 4):
                    blocks[(wx, h + ty, wz)] = "oak_log"
                for lx in range(-1, 2):
                    for lz in range(-1, 2):
                        for ly in (3, 4):
                            if lx == 0 and lz == 0 and ly == 3:
                                continue
                            blocks[(wx + lx, h + ly, wz + lz)] = "oak_leaves"
                blocks[(wx, h + 5, wz)] = "oak_leaves"
    return blocks


def build_voxel_chunk(seed: int, radius: int = 7) -> Dict[Tuple[int, int, int], str]:
    """Compatibility helper returning a centered voxel chunk for unit tests."""
    blocks = generate_procedural_chunk(0, 0, seed, is_flat=False)
    blocks[(0, 8, 0)] = "gold_block"
    return blocks


# ----------------------------------------------------------------------
# Official Minecraft Block Texture Atlas (extracted from client .jar + fallback)
# ----------------------------------------------------------------------


def _pixbuf_to_cairo_surface(pb: GdkPixbuf.Pixbuf, tint: Optional[Tuple[float, float, float]] = None) -> cairo.ImageSurface:
    if not pb.get_has_alpha():
        pb = pb.add_alpha(False, 0, 0, 0)
    w, h = pb.get_width(), pb.get_height()
    # Animated strips like water_still.png are 16x512 — take top 16x16 frame
    ch = min(h, w)
    stride_src = pb.get_rowstride()
    raw = pb.get_pixels()

    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, ch)
    stride_dst = surf.get_stride()
    dst = surf.get_data()
    tr, tg, tb = tint if tint else (1.0, 1.0, 1.0)

    for y in range(ch):
        for x in range(w):
            si = y * stride_src + x * 4
            r, g, b, a = raw[si], raw[si + 1], raw[si + 2], raw[si + 3]
            if tint:
                r = min(255, int(r * tr))
                g = min(255, int(g * tg))
                b = min(255, int(b * tb))
            if a == 255:
                pr, pg, pb_c = r, g, b
            elif a == 0:
                pr = pg = pb_c = 0
            else:
                pr = (r * a + 127) // 255
                pg = (g * a + 127) // 255
                pb_c = (b * a + 127) // 255
            di = y * stride_dst + x * 4
            dst[di] = pb_c
            dst[di + 1] = pg
            dst[di + 2] = pr
            dst[di + 3] = a
    surf.mark_dirty()
    return surf


def _make_procedural_block_surface(rgb: Tuple[float, float, float], seed_key: str) -> cairo.ImageSurface:
    """Crisp 16x16 Minecraft-style pixel-art fallback texture."""
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 16, 16)
    stride = surf.get_stride()
    dst = surf.get_data()
    h0 = int(hashlib.sha1(seed_key.encode()).hexdigest()[:8], 16)
    br, bg, bb = int(rgb[0] * 255), int(rgb[1] * 255), int(rgb[2] * 255)
    for y in range(16):
        for x in range(16):
            jitter = ((((x * 37 + y * 91 + h0) ^ (x * 13)) & 31) - 16)
            r = max(0, min(255, br + jitter))
            g = max(0, min(255, bg + jitter))
            b = max(0, min(255, bb + jitter))
            di = y * stride + x * 4
            dst[di] = b
            dst[di + 1] = g
            dst[di + 2] = r
            dst[di + 3] = 255
    surf.mark_dirty()
    return surf


class BlockTextureAtlas:
    """Loads official 16x16 Minecraft block textures from the local client .jar (with procedural fallback)."""

    def __init__(self, client_jar: Optional[Path] = None) -> None:
        self._jar_path = client_jar if (client_jar and client_jar.is_file()) else None
        self._zf: Optional[zipfile.ZipFile] = None
        self._cache: Dict[str, Optional[cairo.ImageSurface]] = {}
        if self._jar_path:
            try:
                self._zf = zipfile.ZipFile(self._jar_path, "r")
            except Exception:
                self._zf = None

    def close(self) -> None:
        if self._zf is not None:
            try:
                self._zf.close()
            except Exception:
                pass
            self._zf = None

    def _load_png(self, tex_name: str, tint: Optional[Tuple[float, float, float]] = None) -> Optional[cairo.ImageSurface]:
        cache_key = f"{tex_name}:{tint}"
        if cache_key in self._cache:
            return self._cache[cache_key]
        if self._zf is None:
            self._cache[cache_key] = None
            return None
        member = f"assets/minecraft/textures/block/{tex_name}.png"
        try:
            data = self._zf.read(member)
            loader = GdkPixbuf.PixbufLoader.new_with_type("png")
            loader.write(data)
            loader.close()
            pb = loader.get_pixbuf()
            surf = _pixbuf_to_cairo_surface(pb, tint=tint) if pb else None
        except Exception:
            surf = None
        self._cache[cache_key] = surf
        return surf

    def get_face_surface(self, block_name: str, face: str) -> cairo.ImageSurface:
        """Return the 16x16 Cairo surface for (block_name, face='top'|'side'|'bottom')."""
        key = f"face:{block_name}:{face}"
        if key in self._cache and self._cache[key] is not None:
            return self._cache[key]  # type: ignore[return-value]

        surf: Optional[cairo.ImageSurface] = None
        if block_name == "grass_block":
            if face == "top":
                surf = self._load_png("grass_block_top", tint=(0.56, 0.85, 0.36))
            elif face == "bottom":
                surf = self._load_png("dirt")
            else:
                surf = self._load_png("grass_block_side")
        elif block_name.endswith("_log") or block_name.endswith("_stem"):
            surf = self._load_png(f"{block_name}_top" if face in ("top", "bottom") else block_name)
        elif block_name.endswith("_leaves"):
            surf = self._load_png(block_name, tint=(0.48, 0.78, 0.34))
        elif block_name == "water":
            surf = self._load_png("water_still", tint=(0.28, 0.54, 0.94))
        elif block_name.endswith("_slab"):
            base = block_name[:-5]
            surf = self._load_png(f"{base}_planks") or self._load_png(base) or self._load_png(f"{base}s")
        elif block_name.endswith("_stairs"):
            base = block_name[:-7]
            surf = self._load_png(f"{base}_planks") or self._load_png(base) or self._load_png(f"{base}s")
        elif block_name.endswith("_fence"):
            base = block_name[:-6]
            surf = self._load_png(f"{base}_planks") or self._load_png(base)
        else:
            surf = self._load_png(block_name) or self._load_png(f"{block_name}_top") or self._load_png(f"{block_name}_side")

        if surf is None:
            rgb = BLOCK_FALLBACK_RGB.get(block_name)
            if rgb is None:
                # Derive deterministic muted Minecraft block color from name
                hv = int(hashlib.sha1(block_name.encode()).hexdigest()[:6], 16)
                rgb = (0.35 + ((hv >> 16) & 255) / 510.0, 0.35 + ((hv >> 8) & 255) / 510.0, 0.35 + (hv & 255) / 510.0)
            surf = _make_procedural_block_surface(rgb, f"{block_name}:{face}")

        self._cache[key] = surf
        return surf


def _block_model_kind(bname: str) -> str:
    """Classify a Minecraft block ID into its 3D model geometry."""
    if bname.endswith("_slab"):
        return "slab"
    if bname.endswith("_stairs"):
        return "stairs"
    if bname.endswith("_fence") or bname.endswith("_wall"):
        return "post"
    if "torch" in bname or "lantern" in bname:
        return "torch"
    if bname in ("poppy", "dandelion", "short_grass", "tall_grass", "fern", "cornflower", "azure_bluet", "oxeye_daisy") or bname.endswith("_sapling") or bname.endswith("_tulip"):
        return "cross"
    return "cube"


# ----------------------------------------------------------------------
# Interactive 3D World Preview Widget (Roblox Studio Camera)
# ----------------------------------------------------------------------


class WorldPreview3D(Gtk.Box):
    """Interactive 3D Minecraft World Preview with real chunks, MC textures, block models & Roblox Studio camera."""

    RENDER_W = 540
    RENDER_H = 300
    CHUNK_LOAD_RADIUS = 1  # 3x3 chunks streamed around camera (infinite as you fly!)
    VIEW_DIST = 20.0

    def __init__(self) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.add_css_class("card")

        self.cam_x = 8.5
        self.cam_y = 10.5
        self.cam_z = 8.5
        self.yaw_deg = 135.0
        self.pitch_deg = -26.0
        self._drag_start_yaw = self.yaw_deg
        self._drag_start_pitch = self.pitch_deg
        self._pressed_keys: Set[int] = set()
        self._move_source_id: int = 0
        self._last_tick = time.monotonic()
        self._has_kb_focus = False

        self.world_info = WorldPreviewInfo(name="Spawn Island", seed=20261226)
        self._atlas = BlockTextureAtlas(None)
        self._chunks: Dict[Tuple[int, int], Dict[Tuple[int, int, int], str]] = {}
        self.blocks: Dict[Tuple[int, int, int], str] = {}

        # Header
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        hdr.set_margin_top(8)
        hdr.set_margin_start(10)
        hdr.set_margin_end(10)
        self.title_lbl = Gtk.Label(label="3D World Preview", xalign=0.0, hexpand=True)
        self.title_lbl.add_css_class("caption-heading")
        hdr.append(self.title_lbl)

        self.world_dd_model = Gtk.StringList.new(["Spawn Island (Demo)"])
        self.world_dd = Gtk.DropDown(model=self.world_dd_model, tooltip_text="Select saved Minecraft world")
        self._world_paths: List[Optional[Path]] = [None]
        self.world_dd.connect("notify::selected", self._on_world_selected)
        hdr.append(self.world_dd)

        reset_btn = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Reset camera to spawn")
        reset_btn.add_css_class("flat")
        reset_btn.connect("clicked", lambda _b: self.reset_camera())
        hdr.append(reset_btn)
        self.append(hdr)

        # Focusable viewport wrapper (receives keyboard focus reliably even inside Adw.PreferencesPage)
        self.viewport_box = Gtk.Box(vexpand=True, hexpand=True)
        self.viewport_box.set_focusable(True)
        self.viewport_box.set_can_focus(True)

        self.canvas = Gtk.Picture(vexpand=True, hexpand=True)
        self.canvas.set_content_fit(Gtk.ContentFit.CONTAIN)
        self.canvas.set_can_shrink(True)
        self.canvas.set_size_request(420, 250)
        self.canvas.set_cursor(Gdk.Cursor.new_from_name("grab"))
        self.canvas.set_tooltip_text("Click viewport to focus • Drag to look • WASD move • E/Q up/down • Scroll zoom")
        self.viewport_box.append(self.canvas)

        # Capture-phase click to grab keyboard focus cleanly
        click = Gtk.GestureClick()
        click.set_button(0)
        click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        click.connect("pressed", self._on_click_pressed)
        self.viewport_box.add_controller(click)

        # Capture-phase drag look (works with left OR right mouse button like Roblox Studio)
        drag = Gtk.GestureDrag()
        drag.set_button(0)
        drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        drag.connect("drag-end", self._on_drag_end)
        self.viewport_box.add_controller(drag)

        # Capture-phase scroll dolly/zoom (prevents parent ScrolledWindow from stealing scroll!)
        scroll = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        scroll.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        scroll.connect("scroll", self._on_scroll)
        self.viewport_box.add_controller(scroll)

        # Capture-phase keyboard WASD + E/Q + Space/Shift
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        key_ctrl.connect("key-released", self._on_key_released)
        self.viewport_box.add_controller(key_ctrl)

        focus_ctrl = Gtk.EventControllerFocus()
        focus_ctrl.connect("enter", self._on_focus_in)
        focus_ctrl.connect("leave", self._on_focus_out)
        self.viewport_box.add_controller(focus_ctrl)

        self.append(self.viewport_box)

        hint = Gtk.Label(
            label="Click viewport to fly • Drag (L/R) to look • WASD move • E/Q up/down • Scroll zoom • Infinite chunks",
            xalign=0.5,
        )
        hint.add_css_class("dim-label")
        hint.add_css_class("caption")
        hint.set_margin_bottom(8)
        self.append(hint)

        self.connect("destroy", self._on_destroy)
        self._stream_chunks_around_camera()
        self._render_frame()

    def _on_destroy(self, _w) -> None:
        self._stop_move_loop()
        self._atlas.close()

    def set_client_jar(self, client_jar: Optional[Path]) -> None:
        """Bind the active profile's Minecraft client.jar so official 16x16 block textures are rendered."""
        if client_jar == self._atlas._jar_path:
            return
        self._atlas.close()
        self._atlas = BlockTextureAtlas(client_jar)
        self._render_frame()

    def set_worlds(self, world_dirs: List[Path], client_jar: Optional[Path] = None) -> None:
        """Populate world dropdown from a profile's saves/ directory."""
        if client_jar is not None:
            self.set_client_jar(client_jar)
        if not world_dirs:
            self._world_paths = [None]
            self.world_dd_model.splice(0, self.world_dd_model.get_n_items(), ["Spawn Island (Demo)"])
            self.world_dd.set_selected(0)
            self.load_world(None)
            return

        self._world_paths = list(world_dirs)
        labels = [w.name for w in world_dirs]
        self.world_dd_model.splice(0, self.world_dd_model.get_n_items(), labels)
        self.world_dd.set_selected(0)
        self.load_world(world_dirs[0])

    def _on_world_selected(self, dd: Gtk.DropDown, _pspec) -> None:
        idx = dd.get_selected()
        if 0 <= idx < len(self._world_paths):
            self.load_world(self._world_paths[idx])

    def load_world(self, world_dir: Optional[Path]) -> None:
        """Load a Minecraft save's metadata, stream real Anvil chunks around spawn, and place camera cleanly above ground."""
        if world_dir is not None and world_dir.is_dir():
            self.world_info = read_level_dat_info(world_dir)
        else:
            self.world_info = WorldPreviewInfo(name="Spawn Island", seed=20261226)
        self._chunks.clear()
        self.reset_camera()
        kind = "Superflat" if self.world_info.is_flat else self.world_info.game_type
        self.title_lbl.set_text(f"3D World: {self.world_info.name} ({kind})")

    def _ensure_chunk(self, cx: int, cz: int) -> Dict[Tuple[int, int, int], str]:
        key = (cx, cz)
        if key in self._chunks:
            return self._chunks[key]
        loaded: Optional[Dict[Tuple[int, int, int], str]] = None
        if self.world_info.region_dir is not None:
            loaded = load_anvil_chunk(self.world_info.region_dir, cx, cz)
        if loaded is None or not loaded:
            loaded = generate_procedural_chunk(cx, cz, self.world_info.seed, is_flat=self.world_info.is_flat)
        self._chunks[key] = loaded
        # Cap cache size so infinite flight stays super lightweight on Raspberry Pi
        if len(self._chunks) > 36:
            cam_cx, cam_cz = int(math.floor(self.cam_x)) >> 4, int(math.floor(self.cam_z)) >> 4
            farthest = sorted(self._chunks.keys(), key=lambda k: (k[0] - cam_cx) ** 2 + (k[1] - cam_cz) ** 2, reverse=True)
            for fk in farthest[:12]:
                self._chunks.pop(fk, None)
        return loaded

    def _stream_chunks_around_camera(self) -> None:
        cam_cx = int(math.floor(self.cam_x)) >> 4
        cam_cz = int(math.floor(self.cam_z)) >> 4
        merged: Dict[Tuple[int, int, int], str] = {}
        r = self.CHUNK_LOAD_RADIUS
        for dcx in range(-r, r + 1):
            for dcz in range(-r, r + 1):
                merged.update(self._ensure_chunk(cam_cx + dcx, cam_cz + dcz))
        self.blocks = merged

    def reset_camera(self) -> None:
        sx = float(self.world_info.spawn_x)
        sz = float(self.world_info.spawn_z)
        self.cam_x = sx + 8.5
        self.cam_z = sz + 8.5
        self._stream_chunks_around_camera()
        # Find actual surface Y near spawn so camera starts right above the ground (even on y=-60 superflat!)
        surf_ys = [
            y
            for (bx, y, bz) in self.blocks.keys()
            if abs(bx - sx) <= 8 and abs(bz - sz) <= 8
        ]
        ground_y = max(surf_ys) if surf_ys else (-60 if self.world_info.is_flat else 4)
        self.cam_y = float(ground_y) + 6.5
        self.yaw_deg = 135.0
        self.pitch_deg = -26.0
        self._render_frame()

    def _camera_vectors(self) -> Tuple[Tuple[float, float, float], Tuple[float, float, float], Tuple[float, float, float]]:
        yaw = math.radians(self.yaw_deg)
        pitch = math.radians(self.pitch_deg)
        cy, sy = math.cos(yaw), math.sin(yaw)
        cp, sp = math.cos(pitch), math.sin(pitch)
        # Forward vector
        fx = -sy * cp
        fy = sp
        fz = cy * cp
        # Right vector (horizontal)
        rx = cy
        ry = 0.0
        rz = sy
        # Right-handed Up vector = forward x right  =>  uy = +cos(pitch) > 0 (NEVER upside down!)
        ux = fy * rz - fz * ry
        uy = fz * rx - fx * rz
        uz = fx * ry - fy * rx
        return (fx, fy, fz), (rx, ry, rz), (ux, uy, uz)

    def _on_click_pressed(self, _g: Gtk.GestureClick, _n: int, _x: float, _y: float) -> None:
        self.viewport_box.grab_focus()

    def _on_focus_in(self, _ctrl: Gtk.EventControllerFocus) -> None:
        self._has_kb_focus = True
        self._render_frame()

    def _on_focus_out(self, _ctrl: Gtk.EventControllerFocus) -> None:
        self._has_kb_focus = False
        self._pressed_keys.clear()
        self._stop_move_loop()
        self._render_frame()

    def _on_drag_begin(self, _g: Gtk.GestureDrag, _x: float, _y: float) -> None:
        self.viewport_box.grab_focus()
        self._drag_start_yaw = self.yaw_deg
        self._drag_start_pitch = self.pitch_deg
        self.canvas.set_cursor(Gdk.Cursor.new_from_name("grabbing"))

    def _on_drag_update(self, _g: Gtk.GestureDrag, dx: float, dy: float) -> None:
        self.yaw_deg = (self._drag_start_yaw - dx * 0.45) % 360.0
        self.pitch_deg = max(-82.0, min(82.0, self._drag_start_pitch - dy * 0.35))
        self._render_frame()

    def _on_drag_end(self, _g: Gtk.GestureDrag, _dx: float, _dy: float) -> None:
        self.canvas.set_cursor(Gdk.Cursor.new_from_name("grab"))

    def _on_scroll(self, _ctrl: Gtk.EventControllerScroll, _dx: float, dy: float) -> bool:
        self.viewport_box.grab_focus()
        (fx, fy, fz), _, _ = self._camera_vectors()
        step = -dy * 2.0
        self.cam_x += fx * step
        self.cam_y += fy * step
        self.cam_z += fz * step
        self._stream_chunks_around_camera()
        self._render_frame()
        return True

    def _on_key_pressed(self, _ctrl: Gtk.EventControllerKey, keyval: int, _keycode: int, _state) -> bool:
        k = Gdk.keyval_to_lower(keyval)
        if k in (Gdk.KEY_w, Gdk.KEY_a, Gdk.KEY_s, Gdk.KEY_d, Gdk.KEY_q, Gdk.KEY_e, Gdk.KEY_space, Gdk.KEY_shift_l, Gdk.KEY_shift_r):
            self._pressed_keys.add(k)
            self._start_move_loop()
            return True
        return False

    def _on_key_released(self, _ctrl: Gtk.EventControllerKey, keyval: int, _keycode: int, _state) -> None:
        k = Gdk.keyval_to_lower(keyval)
        self._pressed_keys.discard(k)
        if not self._pressed_keys:
            self._stop_move_loop()

    def _start_move_loop(self) -> None:
        if self._move_source_id == 0:
            self._last_tick = time.monotonic()
            self._move_source_id = GLib.timeout_add(33, self._on_move_tick)

    def _stop_move_loop(self) -> None:
        if self._move_source_id != 0:
            GLib.source_remove(self._move_source_id)
            self._move_source_id = 0

    def _on_move_tick(self) -> bool:
        if not self._pressed_keys:
            self._move_source_id = 0
            return False
        now = time.monotonic()
        dt = min(0.1, max(0.01, now - self._last_tick))
        self._last_tick = now
        speed = 13.0 * dt
        (fx, fy, fz), (rx, _, rz), _ = self._camera_vectors()

        if Gdk.KEY_w in self._pressed_keys:
            self.cam_x += fx * speed
            self.cam_y += fy * speed
            self.cam_z += fz * speed
        if Gdk.KEY_s in self._pressed_keys:
            self.cam_x -= fx * speed
            self.cam_y -= fy * speed
            self.cam_z -= fz * speed
        if Gdk.KEY_d in self._pressed_keys:
            self.cam_x += rx * speed
            self.cam_z += rz * speed
        if Gdk.KEY_a in self._pressed_keys:
            self.cam_x -= rx * speed
            self.cam_z -= rz * speed
        if Gdk.KEY_e in self._pressed_keys or Gdk.KEY_space in self._pressed_keys:
            self.cam_y += speed
        if Gdk.KEY_q in self._pressed_keys or Gdk.KEY_shift_l in self._pressed_keys or Gdk.KEY_shift_r in self._pressed_keys:
            self.cam_y -= speed

        self._stream_chunks_around_camera()
        self._render_frame()
        return True

    def _render_frame(self) -> None:
        w, h = self.RENDER_W, self.RENDER_H
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        ctx = cairo.Context(surf)
        self._draw_scene(ctx, w, h)
        surf.flush()
        tex = Gdk.MemoryTexture.new(
            w,
            h,
            Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED,
            GLib.Bytes.new(bytes(surf.get_data())),
            surf.get_stride(),
        )
        self.canvas.set_paintable(tex)

    def _draw_scene(self, ctx: cairo.Context, w: int, h: int) -> None:
        # Minecraft daylight sky gradient
        grad = cairo.LinearGradient(0, 0, 0, h)
        grad.add_color_stop_rgb(0.0, 0.36, 0.62, 0.96)
        grad.add_color_stop_rgb(0.68, 0.68, 0.85, 0.99)
        grad.add_color_stop_rgb(1.0, 0.50, 0.72, 0.90)
        ctx.set_source(grad)
        ctx.rectangle(0, 0, w, h)
        ctx.fill()

        (fx, fy, fz), (rx, ry, rz), (ux, uy, uz) = self._camera_vectors()
        cx, cy, cz = self.cam_x, self.cam_y, self.cam_z
        fov = w * 0.76
        ox, oy = w * 0.5, h * 0.5
        max_d2 = self.VIEW_DIST * self.VIEW_DIST

        def project(px: float, py: float, pz: float) -> Optional[Tuple[float, float, float]]:
            dx, dy, dz = px - cx, py - cy, pz - cz
            z_cam = dx * fx + dy * fy + dz * fz
            if z_cam <= 0.30:
                return None
            x_cam = dx * rx + dy * ry + dz * rz
            y_cam = dx * ux + dy * uy + dz * uz
            sx = ox + (x_cam / z_cam) * fov
            sy = oy - (y_cam / z_cam) * fov
            return sx, sy, z_cam

        # Collect visible textured quads: (depth, surface, shade_alpha, p00, p10, p01, p11, is_transparent)
        quads: List[Tuple[float, cairo.ImageSurface, float, Tuple[float, float], Tuple[float, float], Tuple[float, float], Tuple[float, float], bool]] = []
        blocks = self.blocks
        atlas = self._atlas

        def _emit_box(
            bx: float,
            by: float,
            bz: float,
            sx_l: float,
            sy_l: float,
            sz_l: float,
            bname: str,
            cull_neighbors: bool,
            ibx: int = 0,
            iby: int = 0,
            ibz: int = 0,
        ) -> None:
            is_trans = bname in ("water", "glass") or bname.endswith("_leaves")
            # Face defs: (nx, ny, nz, face_tag, shade, p00, p10, p01, p11)
            fdefs = (
                (0, 1, 0, "top", 0.0, (0, sy_l, 0), (sx_l, sy_l, 0), (0, sy_l, sz_l), (sx_l, sy_l, sz_l)),
                (0, -1, 0, "bottom", 0.34, (0, 0, sz_l), (sx_l, 0, sz_l), (0, 0, 0), (sx_l, 0, 0)),
                (1, 0, 0, "side", 0.16, (sx_l, sy_l, sz_l), (sx_l, sy_l, 0), (sx_l, 0, sz_l), (sx_l, 0, 0)),
                (-1, 0, 0, "side", 0.24, (0, sy_l, 0), (0, sy_l, sz_l), (0, 0, 0), (0, 0, sz_l)),
                (0, 0, 1, "side", 0.10, (0, sy_l, sz_l), (sx_l, sy_l, sz_l), (0, 0, sz_l), (sx_l, 0, sz_l)),
                (0, 0, -1, "side", 0.28, (sx_l, sy_l, 0), (0, sy_l, 0), (sx_l, 0, 0), (0, 0, 0)),
            )
            for nx, ny, nz, ftag, shade, c00, c10, c01, c11 in fdefs:
                if cull_neighbors:
                    nb = blocks.get((ibx + nx, iby + ny, ibz + nz))
                    if nb is not None and _block_model_kind(nb) == "cube" and nb not in ("water", "glass") and not nb.endswith("_leaves"):
                        continue
                # Backface cull
                fcx = bx + sx_l * 0.5 + nx * (sx_l * 0.5)
                fcy = by + sy_l * 0.5 + ny * (sy_l * 0.5)
                fcz = bz + sz_l * 0.5 + nz * (sz_l * 0.5)
                if (cx - fcx) * nx + (cy - fcy) * ny + (cz - fcz) * nz <= 0.0:
                    continue
                p00 = project(bx + c00[0], by + c00[1], bz + c00[2])
                p10 = project(bx + c10[0], by + c10[1], bz + c10[2])
                p01 = project(bx + c01[0], by + c01[1], bz + c01[2])
                p11 = project(bx + c11[0], by + c11[1], bz + c11[2])
                if not (p00 and p10 and p01 and p11):
                    continue
                if max(p00[0], p10[0], p01[0], p11[0]) < -20 or min(p00[0], p10[0], p01[0], p11[0]) > w + 20:
                    continue
                if max(p00[1], p10[1], p01[1], p11[1]) < -20 or min(p00[1], p10[1], p01[1], p11[1]) > h + 20:
                    continue
                z_avg = (p00[2] + p10[2] + p01[2] + p11[2]) * 0.25
                surf = atlas.get_face_surface(bname, ftag)
                quads.append((z_avg, surf, shade, (p00[0], p00[1]), (p10[0], p10[1]), (p01[0], p01[1]), (p11[0], p11[1]), is_trans))

        for (bx, by, bz), bname in blocks.items():
            dx, dy, dz = (bx + 0.5) - cx, (by + 0.5) - cy, (bz + 0.5) - cz
            if dx * dx + dy * dy + dz * dz > max_d2:
                continue
            # Quick frustum dot check
            if dx * fx + dy * fy + dz * fz < -1.5:
                continue
            kind = _block_model_kind(bname)
            if kind == "cube":
                _emit_box(float(bx), float(by), float(bz), 1.0, 1.0, 1.0, bname, True, bx, by, bz)
            elif kind == "slab":
                _emit_box(float(bx), float(by), float(bz), 1.0, 0.5, 1.0, bname, False)
            elif kind == "stairs":
                _emit_box(float(bx), float(by), float(bz), 1.0, 0.5, 1.0, bname, False)
                _emit_box(float(bx), float(by) + 0.5, float(bz), 1.0, 0.5, 0.5, bname, False)
            elif kind == "post":
                _emit_box(bx + 0.375, float(by), bz + 0.375, 0.25, 1.0, 0.25, bname, False)
            elif kind == "torch":
                _emit_box(bx + 0.4375, float(by), bz + 0.4375, 0.125, 0.625, 0.125, bname, False)
            elif kind == "cross":
                # Crossed X-quad model (Minecraft flowers / grass / saplings)
                surf = atlas.get_face_surface(bname, "side")
                for a00, a10, a01, a11 in (
                    ((bx + 0.15, by + 0.85, bz + 0.15), (bx + 0.85, by + 0.85, bz + 0.85), (bx + 0.15, by, bz + 0.15), (bx + 0.85, by, bz + 0.85)),
                    ((bx + 0.85, by + 0.85, bz + 0.15), (bx + 0.15, by + 0.85, bz + 0.85), (bx + 0.85, by, bz + 0.15), (bx + 0.15, by, bz + 0.85)),
                ):
                    p00, p10, p01, p11 = project(*a00), project(*a10), project(*a01), project(*a11)
                    if p00 and p10 and p01 and p11:
                        z_avg = (p00[2] + p10[2] + p01[2] + p11[2]) * 0.25
                        quads.append((z_avg, surf, 0.04, (p00[0], p00[1]), (p10[0], p10[1]), (p01[0], p01[1]), (p11[0], p11[1]), True))

        # Painter's sort: farthest first
        quads.sort(key=lambda q: q[0], reverse=True)
        ctx.set_antialias(cairo.ANTIALIAS_NONE)

        for _z, surf, shade, (x00, y00), (x10, y10), (x01, y01), (x11, y11), is_trans in quads:
            tw, th = float(surf.get_width()), float(surf.get_height())
            xx, yx = (x10 - x00) / tw, (y10 - y00) / tw
            xy, yy = (x01 - x00) / th, (y01 - y00) / th
            if abs(xx * yy - xy * yx) < 1e-5:
                continue
            ctx.save()
            # Clip to exact projected 4-point quad (keeps perspective distortion accurate!)
            ctx.move_to(x00, y00)
            ctx.line_to(x10, y10)
            ctx.line_to(x11, y11)
            ctx.line_to(x01, y01)
            ctx.close_path()
            ctx.clip()

            ctx.transform(cairo.Matrix(xx, yx, xy, yy, x00, y00))
            pat = cairo.SurfacePattern(surf)
            pat.set_filter(cairo.FILTER_NEAREST)
            pat.set_extend(cairo.EXTEND_PAD)
            ctx.set_source(pat)
            ctx.paint_with_alpha(0.82 if is_trans else 1.0)
            if shade > 0.01:
                ctx.set_source_rgba(0.0, 0.0, 0.0, shade)
                if is_trans:
                    ctx.mask_surface(surf, 0, 0)
                else:
                    ctx.paint()
            ctx.restore()

        # HUD overlay
        ctx.set_antialias(cairo.ANTIALIAS_DEFAULT)
        ctx.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        ctx.set_font_size(11)
        focus_tag = "WASD Active" if self._has_kb_focus else "Click to Fly"
        chunk_cx, chunk_cz = int(math.floor(self.cam_x)) >> 4, int(math.floor(self.cam_z)) >> 4
        hud = f"[{focus_tag}] XYZ: {self.cam_x:.1f}, {self.cam_y:.1f}, {self.cam_z:.1f} • Chunk ({chunk_cx}, {chunk_cz})"
        ext = ctx.text_extents(hud)
        ctx.set_source_rgba(0.04, 0.06, 0.10, 0.62)
        ctx.rectangle(8, 8, ext.width + 14, 21)
        ctx.fill()
        ctx.set_source_rgba(0.55, 1.0, 0.65, 0.98) if self._has_kb_focus else ctx.set_source_rgba(1, 1, 1, 0.95)
        ctx.move_to(15, 22)
        ctx.show_text(hud)
