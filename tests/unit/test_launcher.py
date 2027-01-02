"""Unit tests for PiMC Launcher."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from pi_mc_launcher.core.accounts import (
    ensure_fresh_account,
    fetch_minecraft_profile,
    login_with_token,
    make_offline_account,
    offline_uuid,
    validate_username,
)
from pi_mc_launcher.content.prism_import import (
    import_prism_accounts,
    import_prism_instance,
    list_prism_instances,
)
from pi_mc_launcher.core.config import (
    LauncherPaths,
    Profile,
    load_config,
    parse_java_major,
    recommended_ram_mb,
    save_config,
)
from pi_mc_launcher.game.loaders import extract_loader_version, list_loader_versions, neoforge_prefix_for_mc
from pi_mc_launcher.content.mods import (
    ModSearchHit,
    add_local_mod,
    check_mod_updates,
    delete_mod,
    extract_mod_icon,
    fetch_remote_icon,
    install_curseforge_mod,
    install_modrinth_mod,
    is_mod_hit_installed,
    list_installed_mods,
    search_curseforge_paged,
    search_modrinth_paged,
    toggle_mod,
    update_all_mods,
)
from pi_mc_launcher.game.mojang import (
    PreparedLaunch,
    _extract_native_jar,
    _lwjgl_maven_version,
    _merge_version_jsons,
    _resolve_library_targets,
    maven_name_to_path,
    rules_allow,
    sha1_file,
)
from pi_mc_launcher.game.runner import BOX64_JVM_FLAGS, build_launch_command


JAVA = sys.executable  # any program that exists will do


class TestAccounts(unittest.TestCase):
    def test_offline_uuid_is_deterministic_v3(self) -> None:
        u1 = offline_uuid("PiPlayer")
        u2 = offline_uuid("PiPlayer")
        self.assertEqual(u1, u2)
        self.assertEqual(u1[14], "3")  # UUID v3
        self.assertNotEqual(u1, offline_uuid("OtherPlayer"))

    def test_validate_username(self) -> None:
        self.assertEqual(validate_username("  Steve_123 "), "Steve_123")
        with self.assertRaises(ValueError):
            validate_username("ab")
        with self.assertRaises(ValueError):
            validate_username("bad name!")
        acc = make_offline_account("Alex_99")
        self.assertEqual(acc.access_token, "0")
        self.assertEqual(acc.user_type, "legacy")

    def test_microsoft_token_profile_and_config_roundtrip(self) -> None:
        with mock.patch(
            "pi_mc_launcher.core.accounts._json_request",
            return_value={"id": "069a79f444e94726a5befca90e38aaf5", "name": "Notch"},
        ):
            acc = login_with_token("Bearer fake-mc-jwt-token")
        self.assertEqual(acc.username, "Notch")
        self.assertEqual(acc.uuid_str, "069a79f4-44e9-4726-a5be-fca90e38aaf5")
        self.assertEqual(acc.user_type, "msa")
        self.assertEqual(acc.access_token, "fake-mc-jwt-token")
        self.assertTrue(acc.is_microsoft)

        with tempfile.TemporaryDirectory() as tmp:
            paths = LauncherPaths(Path(tmp))
            cfg = load_config(paths)
            cfg.accounts.append(acc.username)
            cfg.msa_accounts[acc.username] = {"uuid": acc.uuid_str, "access_token": acc.access_token}
            cfg.active_account = acc.username
            save_config(paths, cfg)

            cfg2 = load_config(paths)
            resolved = cfg2.resolve_account()
            self.assertEqual(resolved.username, "Notch")
            self.assertEqual(resolved.user_type, "msa")
            self.assertEqual(resolved.access_token, "fake-mc-jwt-token")

    def test_microsoft_refresh_token_auto_refresh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            paths = LauncherPaths(Path(tmp))
            cfg = load_config(paths)
            cfg.accounts.append("SteveMSA")
            cfg.msa_accounts["SteveMSA"] = {
                "uuid": "069a79f4-44e9-4726-a5be-fca90e38aaf5",
                "access_token": "expired-token",
                "refresh_token": "old-refresh-token",
                "client_id": "11111111-2222-3333-4444-555555555555",
                "expires_at": 1,  # expired
            }
            cfg.active_account = "SteveMSA"
            save_config(paths, cfg)

            def fake_form(url, form, timeout=15):
                self.assertEqual(form["refresh_token"], "old-refresh-token")
                return {"access_token": "new-ms-token", "refresh_token": "rotated-refresh-token"}

            def fake_json(url, payload=None, headers=None, timeout=15):
                if "xboxlive.com/user/authenticate" in url:
                    return {"Token": "xbl-tok", "DisplayClaims": {"xui": [{"uhs": "uhs123"}]}}
                if "xsts/authorize" in url:
                    return {"Token": "xsts-tok"}
                if "login_with_xbox" in url:
                    return {"access_token": "fresh-mc-jwt", "expires_in": 86400}
                if "minecraft/profile" in url:
                    return {"id": "069a79f444e94726a5befca90e38aaf5", "name": "SteveMSA"}
                raise AssertionError(f"Unexpected URL: {url}")

            with mock.patch("pi_mc_launcher.core.accounts._form_post_json", side_effect=fake_form), mock.patch(
                "pi_mc_launcher.core.accounts._json_request", side_effect=fake_json
            ):
                acc = ensure_fresh_account(paths, cfg, username="SteveMSA")

            self.assertEqual(acc.access_token, "fresh-mc-jwt")
            self.assertEqual(acc.refresh_token, "rotated-refresh-token")
            self.assertFalse(acc.is_expired())
            reloaded = load_config(paths).resolve_account("SteveMSA")
            self.assertEqual(reloaded.refresh_token, "rotated-refresh-token")
            self.assertEqual(reloaded.access_token, "fresh-mc-jwt")

    def test_prism_import_accounts_and_instance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            prism_dir = tmp_p / "PrismLauncher"
            prism_dir.mkdir()
            (prism_dir / "accounts.json").write_text(
                json.dumps(
                    {
                        "formatVersion": 3,
                        "accounts": [
                            {
                                "active": True,
                                "type": "MSA",
                                "msa-client-id": "aaaa-bbbb-cccc",
                                "profile": {"id": "069a79f444e94726a5befca90e38aaf5", "name": "PrismPlayer"},
                                "ygg": {"token": "prism-mc-jwt", "exp": 9999999999},
                                "msa": {"refresh_token": "prism-rt-123"},
                            },
                            {
                                "active": False,
                                "type": "Offline",
                                "profile": {"id": "00000000000000000000000000000000", "name": "LocalGuy"},
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )

            inst_dir = prism_dir / "instances" / "MyFabricPack"
            (inst_dir / ".minecraft" / "mods").mkdir(parents=True)
            (inst_dir / ".minecraft" / "mods" / "sodium.jar").write_bytes(b"moddata")
            (inst_dir / ".minecraft" / "options.txt").write_text("fov:0.5\n", encoding="utf-8")
            (inst_dir / "instance.cfg").write_text(
                "name=My Fabric Pack\nMaxMemAlloc=2048\nMinecraftWinWidth=1280\nMinecraftWinHeight=720\n",
                encoding="utf-8",
            )
            (inst_dir / "mmc-pack.json").write_text(
                json.dumps(
                    {
                        "components": [
                            {"uid": "net.minecraft", "version": "1.21.4"},
                            {"uid": "net.fabricmc.fabric-loader", "version": "0.16.10"},
                        ]
                    }
                ),
                encoding="utf-8",
            )

            paths = LauncherPaths(tmp_p / "pimc")
            cfg = load_config(paths)

            imported_accs = import_prism_accounts(paths, cfg, prism_dir=prism_dir)
            self.assertEqual([a.username for a in imported_accs], ["PrismPlayer", "LocalGuy"])
            self.assertEqual(cfg.active_account, "PrismPlayer")
            resolved = cfg.resolve_account("PrismPlayer")
            self.assertTrue(resolved.can_refresh)
            self.assertEqual(resolved.refresh_token, "prism-rt-123")
            self.assertEqual(resolved.client_id, "aaaa-bbbb-cccc")

            found_insts = list_prism_instances(prism_dir)
            self.assertEqual(len(found_insts), 1)
            prof = import_prism_instance(found_insts[0].path, paths, cfg)
            self.assertEqual(prof.name, "My Fabric Pack")
            self.assertEqual(prof.mc_version, "1.21.4")
            self.assertEqual(prof.loader, "fabric")
            self.assertEqual(prof.loader_version, "0.16.10")
            self.assertEqual(prof.ram_mb, 2048)
            self.assertTrue((paths.game_dir(prof) / "mods" / "sodium.jar").is_file())
            self.assertTrue((paths.game_dir(prof) / "options.txt").is_file())

    def test_skin3d_builds_outer_layer_and_cape_faces(self) -> None:
        from pi_mc_launcher.ui.skin3d import build_player_faces

        # Default Steve fallback (6 inner boxes = 36 faces, no outer pixels on default Steve)
        faces, has_cape = build_player_faces(None, None, slim=False)
        self.assertEqual(len(faces), 36)
        self.assertFalse(has_cape)

        # Custom 64x64 skin with translucent outer hat pixel + 64x32 cape PNG
        import cairo

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            skin_png = tmp_p / "skin.png"
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 64, 64)
            ctx = cairo.Context(surf)
            ctx.set_source_rgba(0.2, 0.8, 0.3, 1.0)
            ctx.rectangle(0, 0, 64, 64)
            ctx.fill()
            # Semi-transparent outer hat region
            ctx.set_operator(cairo.OPERATOR_SOURCE)
            ctx.set_source_rgba(0.9, 0.1, 0.1, 0.5)
            ctx.rectangle(32, 0, 32, 16)
            ctx.fill()
            surf.write_to_png(str(skin_png))

            cape_png = tmp_p / "cape.png"
            csurf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 64, 32)
            cctx = cairo.Context(csurf)
            cctx.set_source_rgba(0.1, 0.2, 0.9, 1.0)
            cctx.rectangle(0, 0, 64, 32)
            cctx.fill()
            csurf.write_to_png(str(cape_png))

            faces2, has_cape2 = build_player_faces(skin_png, cape_png, slim=True)
            self.assertTrue(has_cape2)
            self.assertTrue(any(f.is_outer for f in faces2))
            cape_faces = [f for f in faces2 if f.is_cape]
            # 16 segments * (back + front + left + right) + top + bottom = 66 faces
            self.assertEqual(len(cape_faces), 66)

            # Verify wind phase actually waves the bottom of the cape
            from gi.repository import GdkPixbuf
            from pi_mc_launcher.ui.skin3d import _extract_cape_strip_textures, _rgba_image_from_pixbuf, build_wavy_cape_faces

            cpb = GdkPixbuf.Pixbuf.new_from_file(str(cape_png))
            cw, ch, crgba = _rgba_image_from_pixbuf(cpb)
            strips = _extract_cape_strip_textures(cw, ch, crgba)
            f_t0 = build_wavy_cape_faces(strips, phase=0.0, wind_boost=0.0)
            f_t1 = build_wavy_cape_faces(strips, phase=1.4, wind_boost=0.4)
            self.assertNotEqual(f_t0[-1].p01, f_t1[-1].p01)

    def test_skin_upload_and_cape_changer_api(self) -> None:
        from pi_mc_launcher.core.accounts import fetch_owned_capes, set_active_cape, upload_minecraft_skin

        with mock.patch(
            "pi_mc_launcher.core.accounts._json_request",
            return_value={
                "capes": [
                    {"id": "cape-1", "alias": "Pan", "state": "ACTIVE", "url": "https://example/pan.png"},
                    {"id": "cape-2", "alias": "Common", "state": "INACTIVE", "url": "https://example/common.png"},
                ]
            },
        ):
            capes = fetch_owned_capes("fake-token")
        self.assertEqual(len(capes), 2)
        self.assertTrue(capes[0].active)
        self.assertEqual(capes[1].alias, "Common")

        class _FakeResp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b"{}"

        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "skin.png"
            png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
            with mock.patch("urllib.request.urlopen", return_value=_FakeResp()) as m_open:
                upload_minecraft_skin("fake-token", png, variant="slim")
                req = m_open.call_args[0][0]
                self.assertEqual(req.get_method(), "POST")
                self.assertIn(b'name="variant"', req.data)
                self.assertIn(b"slim", req.data)

            with mock.patch("urllib.request.urlopen", return_value=_FakeResp()) as m_open:
                set_active_cape("fake-token", "cape-2")
                self.assertEqual(m_open.call_args[0][0].get_method(), "PUT")
                set_active_cape("fake-token", None)
                self.assertEqual(m_open.call_args[0][0].get_method(), "DELETE")


class TestConfigAndJava(unittest.TestCase):
    def test_parse_java_major(self) -> None:
        self.assertEqual(parse_java_major('openjdk version "21.0.4" 2024-07-16'), 21)
        self.assertEqual(parse_java_major('java version "1.8.0_412"'), 8)
        self.assertEqual(parse_java_major('openjdk version "25.0.5.1"'), 25)

    def test_recommended_ram_mb(self) -> None:
        self.assertEqual(recommended_ram_mb(1024), 768)
        self.assertEqual(recommended_ram_mb(2048), 1024)
        self.assertEqual(recommended_ram_mb(4096), 2048)
        self.assertEqual(recommended_ram_mb(8192), 4096)

    def test_config_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            paths = LauncherPaths(Path(tmp))
            cfg = load_config(paths)
            self.assertEqual(cfg.active_account, "PiPlayer")
            cfg.profiles.append(Profile(id="modded", name="Modded", mc_version="1.20.1", loader="fabric", ram_mb=1536))
            cfg.active_profile_id = "modded"
            save_config(paths, cfg)

            cfg2 = load_config(paths)
            self.assertEqual(cfg2.active_profile().id, "modded")
            self.assertEqual(cfg2.active_profile().ram_mb, 1536)
            self.assertFalse(cfg2.auto_close)
            cfg2.auto_close = True
            save_config(paths, cfg2)
            self.assertTrue(load_config(paths).auto_close)


class TestMojangAndArm64(unittest.TestCase):
    def test_rules_allow(self) -> None:
        osx_rule = [{"action": "allow", "os": {"name": "osx"}}]
        self.assertFalse(rules_allow(osx_rule, "linux", "arm64"))
        self.assertTrue(rules_allow(osx_rule, "osx", "arm64"))

        linux_arm_rule = [{"action": "allow", "os": {"name": "linux", "arch": "arm64"}}]
        self.assertTrue(rules_allow(linux_arm_rule, "linux", "arm64"))
        self.assertFalse(rules_allow(linux_arm_rule, "linux", "x86_64"))

        res_rule = [{"action": "allow", "features": {"has_custom_resolution": True}}]
        self.assertTrue(rules_allow(res_rule, "linux", "arm64", {"has_custom_resolution": True}))
        self.assertFalse(rules_allow(res_rule, "linux", "arm64", {"has_custom_resolution": False}))

    def test_maven_name_to_path(self) -> None:
        rel, grp, art, clf, ver = maven_name_to_path("org.lwjgl:lwjgl-glfw:3.3.3:natives-linux-arm64")
        self.assertEqual(rel, "org/lwjgl/lwjgl-glfw/3.3.3/lwjgl-glfw-3.3.3-natives-linux-arm64.jar")
        self.assertEqual((grp, art, clf, ver), ("org.lwjgl", "lwjgl-glfw", "natives-linux-arm64", "3.3.3"))

    def test_arm64_lwjgl_native_substitution(self) -> None:
        lib = {
            "name": "org.lwjgl:lwjgl-glfw:3.3.3:natives-linux",
            "downloads": {
                "artifact": {
                    "path": "org/lwjgl/lwjgl-glfw/3.3.3/lwjgl-glfw-3.3.3-natives-linux.jar",
                    "sha1": "deadbeef",
                    "url": "https://libraries.minecraft.net/org/lwjgl/lwjgl-glfw/3.3.3/lwjgl-glfw-3.3.3-natives-linux.jar",
                }
            },
            "rules": [{"action": "allow", "os": {"name": "linux"}}],
        }
        cp_t, nat_t = _resolve_library_targets(lib, "linux", "arm64", "natives-linux-arm64")
        assert cp_t and nat_t
        self.assertIn("natives-linux-arm64.jar", cp_t[0])
        self.assertTrue(cp_t[0].startswith("https://repo1.maven.org/maven2/"))
        self.assertEqual(cp_t, nat_t)

        # Wrong-arch netty x86_64 is skipped on arm64
        netty_x86 = {
            "name": "io.netty:netty-transport-native-epoll:4.1.115.Final:linux-x86_64",
            "rules": [{"action": "allow", "os": {"name": "linux"}}],
        }
        self.assertEqual(_resolve_library_targets(netty_x86, "linux", "arm64", "natives-linux-arm64"), (None, None))

    def test_lwjgl_26_4_mojang_suffix_arm64_substitution(self) -> None:
        self.assertEqual(_lwjgl_maven_version("3.4.3-mojang"), "3.4.3")
        self.assertEqual(_lwjgl_maven_version("3.4.3-mojang-2.15.0"), "3.4.3")
        self.assertEqual(_lwjgl_maven_version("3.3.3"), "3.3.3")

        lib = {
            "name": "org.lwjgl:lwjgl-freetype:3.4.3-mojang-2.15.0:natives-linux",
            "rules": [{"action": "allow", "os": {"name": "linux"}}],
        }
        cp_t, nat_t = _resolve_library_targets(lib, "linux", "arm64", "natives-linux-arm64")
        assert cp_t and nat_t
        self.assertEqual(
            cp_t[0],
            "https://repo1.maven.org/maven2/org/lwjgl/lwjgl-freetype/3.4.3/lwjgl-freetype-3.4.3-natives-linux-arm64.jar",
        )

    def test_extract_native_jar_filters_arch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            jar = tmp_p / "lwjgl.jar"
            with zipfile.ZipFile(jar, "w") as zf:
                zf.writestr("linux/arm64/org/lwjgl/liblwjgl.so", b"arm64-so")
                zf.writestr("linux/x64/org/lwjgl/liblwjgl.so", b"x64-so")
                zf.writestr("META-INF/MANIFEST.MF", b"Manifest-Version: 1.0")
            natives = tmp_p / "natives"
            natives.mkdir()
            _extract_native_jar(jar, natives, "arm64")
            extracted = natives / "liblwjgl.so"
            self.assertTrue(extracted.is_file())
            self.assertEqual(extracted.read_bytes(), b"arm64-so")

    def test_merge_version_jsons_preserves_parent_jar(self) -> None:
        parent = {
            "id": "1.21.4",
            "mainClass": "net.minecraft.client.main.Main",
            "libraries": [{"name": "org.ow2.asm:asm:9.6"}],
            "arguments": {"jvm": ["-Dvanilla=1"], "game": ["--username", "${auth_player_name}"]},
            "downloads": {"client": {"url": "https://example.com/client.jar", "sha1": "abc"}},
        }
        child = {
            "id": "fabric-loader-0.20.1-1.21.4",
            "inheritsFrom": "1.21.4",
            "mainClass": "net.fabricmc.loader.impl.launch.knot.KnotClient",
            "libraries": [{"name": "org.ow2.asm:asm:9.10.1", "url": "https://maven.fabricmc.net/"}],
            "arguments": {"jvm": ["-DFabricMcEmu=1"], "game": []},
        }
        merged = _merge_version_jsons(parent, child)
        self.assertEqual(merged["jar"], "1.21.4")
        self.assertEqual(merged["mainClass"], "net.fabricmc.loader.impl.launch.knot.KnotClient")
        # Child ASM 9.10.1 overrides parent ASM 9.6
        self.assertEqual(len(merged["libraries"]), 1)
        self.assertEqual(merged["libraries"][0]["name"], "org.ow2.asm:asm:9.10.1")
        self.assertEqual(merged["arguments"]["jvm"], ["-Dvanilla=1", "-DFabricMcEmu=1"])


class TestModsAndRunner(unittest.TestCase):
    def test_local_mods_toggle_delete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            src = tmp_p / "sodium.jar"
            src.write_bytes(b"jarbytes")
            mods_dir = tmp_p / "mods"

            dest = add_local_mod(src, mods_dir)
            mods = list_installed_mods(mods_dir)
            self.assertEqual(len(mods), 1)
            self.assertTrue(mods[0].enabled)

            disabled = toggle_mod(dest)
            self.assertTrue(disabled.name.endswith(".jar.disabled"))
            self.assertFalse(list_installed_mods(mods_dir)[0].enabled)

            reenabled = toggle_mod(disabled)
            self.assertTrue(reenabled.name.endswith(".jar"))

            delete_mod(reenabled)
            self.assertEqual(list_installed_mods(mods_dir), [])

    def test_modrinth_install_with_required_dependency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mods_dir = Path(tmp) / "mods"

            def fake_fetch(url: str, timeout: int = 15):
                if "/project/sodium/version" in url:
                    return [
                        {
                            "version_type": "release",
                            "files": [
                                {
                                    "primary": True,
                                    "filename": "sodium-0.6.jar",
                                    "url": "https://cdn.example/sodium-0.6.jar",
                                    "hashes": {},
                                }
                            ],
                            "dependencies": [
                                {"dependency_type": "required", "project_id": "P7dR8mSH"}
                            ],
                        }
                    ]
                if "/project/P7dR8mSH/version" in url:
                    return [
                        {
                            "version_type": "release",
                            "files": [
                                {
                                    "primary": True,
                                    "filename": "fabric-api-0.110.jar",
                                    "url": "https://cdn.example/fabric-api-0.110.jar",
                                    "hashes": {},
                                }
                            ],
                            "dependencies": [],
                        }
                    ]
                raise AssertionError(f"Unexpected URL: {url}")

            def fake_dl(url: str, dest: Path, expected_sha1=None):
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(b"modjar")
                return True

            with mock.patch("pi_mc_launcher.content.mods.fetch_json", side_effect=fake_fetch), mock.patch(
                "pi_mc_launcher.content.mods.download_file", side_effect=fake_dl
            ):
                installed = install_modrinth_mod("sodium", mods_dir, "1.21.4", "fabric")

            names = sorted(p.name for p in installed)
            self.assertEqual(names, ["fabric-api-0.110.jar", "sodium-0.6.jar"])

    def test_build_launch_command_offline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            paths = LauncherPaths(Path(tmp))
            paths.ensure()
            prof = Profile(
                id="p1",
                name="Test",
                mc_version="1.21.4",
                loader="fabric",
                ram_mb=1536,
                java_path=JAVA,
                mesa_gl_override=True,
            )
            acc = make_offline_account("PiCrafter")
            prep = PreparedLaunch(
                version_id="fabric-loader-0.20.1-1.21.4",
                resolved_json={
                    "type": "release",
                    "mainClass": "net.fabricmc.loader.impl.launch.knot.KnotClient",
                    "arguments": {
                        "jvm": ["-Djava.library.path=${natives_directory}", "-cp", "${classpath}"],
                        "game": ["--username", "${auth_player_name}", "--uuid", "${auth_uuid}", "--accessToken", "${auth_access_token}", "--userType", "${user_type}"],
                    },
                },
                client_jar=paths.versions_dir / "1.21.4" / "1.21.4.jar",
                classpath=[paths.libraries_dir / "a.jar", paths.versions_dir / "1.21.4" / "1.21.4.jar"],
                natives_dir=paths.natives_dir("fabric-loader-0.20.1-1.21.4"),
                assets_dir=paths.assets_dir,
                asset_index_id="19",
                java_major_required=21,
            )
            argv, env = build_launch_command(paths, prof, acc, prep)
            self.assertEqual(argv[0], JAVA)
            self.assertIn("-Xmx1536M", argv)
            self.assertIn("net.fabricmc.loader.impl.launch.knot.KnotClient", argv)
            self.assertIn("PiCrafter", argv)
            self.assertIn(acc.uuid_str, argv)
            self.assertIn("legacy", argv)
            self.assertEqual(env.get("MESA_GL_VERSION_OVERRIDE"), None if sys.platform == "win32" else "4.5")

    def test_bootstraplauncher_ignores_vanilla_client_jar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            paths = LauncherPaths(Path(tmp))
            paths.ensure()
            prof = Profile(
                id="neo",
                name="neo",
                mc_version="1.21.1",
                loader="neoforge",
                loader_version="21.1.268",
                ram_mb=2048,
                java_path=JAVA,
            )
            acc = make_offline_account("TestPlayer")
            prep = PreparedLaunch(
                version_id="neoforge-21.1.268",
                resolved_json={
                    "type": "release",
                    "mainClass": "cpw.mods.bootstraplauncher.BootstrapLauncher",
                    "arguments": {
                        "jvm": ["-DignoreList=client-extra,${version_name}.jar", "-cp", "${classpath}"],
                        "game": ["--username", "${auth_player_name}"],
                    },
                },
                client_jar=paths.versions_dir / "1.21.1" / "1.21.1.jar",
                classpath=[paths.libraries_dir / "a.jar"],
                natives_dir=paths.natives_dir("neoforge-21.1.268"),
                assets_dir=paths.assets_dir,
                asset_index_id="17",
                java_major_required=21,
            )
            argv, _ = build_launch_command(paths, prof, acc, prep)
            self.assertIn("-DignoreList=client-extra,neoforge-21.1.268.jar,1.21.1.jar", argv)

    def test_neoforge_prefix_and_profile_version_id(self) -> None:
        self.assertEqual(neoforge_prefix_for_mc("1.21.4"), "21.4.")
        self.assertEqual(neoforge_prefix_for_mc("1.21"), "21.0.")
        self.assertEqual(neoforge_prefix_for_mc("26.1"), "26.1.0.")
        self.assertEqual(neoforge_prefix_for_mc("26.1.2"), "26.1.2.")
        self.assertIsNone(neoforge_prefix_for_mc("1.19.4"))
        self.assertIsNone(neoforge_prefix_for_mc("1.20.1"))

        p = Profile(id="nf", name="NF", mc_version="1.21.4", loader="neoforge", loader_version="21.4.161")
        self.assertEqual(p.version_id, "neoforge-21.4.161")
        self.assertEqual(extract_loader_version("neoforge", "1.21.4", "neoforge-21.4.161"), "21.4.161")

        with mock.patch(
            "pi_mc_launcher.game.loaders.fetch_json",
            return_value={"versions": ["21.4.100-beta", "21.4.160", "21.4.161"]},
        ):
            vers = list_loader_versions("neoforge", "1.21.4")
        self.assertEqual([v["version"] for v in vers], ["21.4.161", "21.4.160", "21.4.100-beta"])
        self.assertTrue(vers[0]["stable"])
        self.assertFalse(vers[2]["stable"])

    def test_forge_profile_version_id_and_listing(self) -> None:
        p = Profile(id="fg", name="Forge", mc_version="1.20.1", loader="forge", loader_version="47.4.32")
        self.assertEqual(p.version_id, "1.20.1-forge-47.4.32")
        self.assertEqual(extract_loader_version("forge", "1.20.1", "1.20.1-forge-47.4.32"), "47.4.32")

        with mock.patch(
            "pi_mc_launcher.game.loaders.fetch_json",
            return_value={"promos": {"1.20.1-recommended": "47.4.0", "1.20.1-latest": "47.4.32"}},
        ), mock.patch("pi_mc_launcher.game.loaders.urllib.request.urlopen", side_effect=OSError("offline")):
            vers = list_loader_versions("forge", "1.20.1")
        self.assertEqual([v["version"] for v in vers], ["47.4.0", "47.4.32"])
        self.assertTrue(vers[0]["stable"])

    def test_check_and_update_mods_preserves_disabled_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mods_dir = Path(tmp) / "mods"
            mods_dir.mkdir()
            old_enabled = mods_dir / "sodium-0.6.0.jar"
            old_disabled = mods_dir / "lithium-0.14.0.jar.disabled"
            old_enabled.write_bytes(b"old-sodium")
            old_disabled.write_bytes(b"old-lithium")

            h_en = sha1_file(old_enabled)
            h_dis = sha1_file(old_disabled)

            fake_resp = {
                h_en: {
                    "id": "v2",
                    "project_id": "AANobbMI",
                    "version_number": "0.6.13",
                    "files": [
                        {
                            "primary": True,
                            "filename": "sodium-0.6.13.jar",
                            "url": "https://cdn.example/sodium-0.6.13.jar",
                            "hashes": {"sha1": "1" * 40},
                        }
                    ],
                },
                h_dis: {
                    "id": "v3",
                    "project_id": "gvQqBUqZ",
                    "version_number": "0.15.3",
                    "files": [
                        {
                            "primary": True,
                            "filename": "lithium-0.15.3.jar",
                            "url": "https://cdn.example/lithium-0.15.3.jar",
                            "hashes": {"sha1": "2" * 40},
                        }
                    ],
                },
            }

            def fake_dl(url: str, dest: Path, expected_sha1=None):
                dest.write_bytes(b"new-jar")
                return True

            with mock.patch("pi_mc_launcher.content.mods._post_json", return_value=fake_resp):
                updates = check_mod_updates(mods_dir, "1.21.4", "neoforge")

            self.assertEqual(len(updates), 2)
            self.assertEqual(updates[old_enabled].new_version_number, "0.6.13")

            with mock.patch("pi_mc_launcher.content.mods._post_json", return_value=fake_resp), mock.patch(
                "pi_mc_launcher.content.mods.download_file", side_effect=fake_dl
            ):
                updated = update_all_mods(mods_dir, "1.21.4", "neoforge")

            self.assertEqual(len(updated), 2)
            self.assertFalse(old_enabled.exists())
            self.assertFalse(old_disabled.exists())
            self.assertTrue((mods_dir / "sodium-0.6.13.jar").is_file())
            self.assertTrue((mods_dir / "lithium-0.15.3.jar.disabled").is_file())

    def test_extract_mod_icon_fabric_and_neoforge(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            cache_dir = tmp_p / "cache"
            png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24

            # Fabric mod with fabric.mod.json icon
            fab_jar = tmp_p / "fabmod.jar"
            with zipfile.ZipFile(fab_jar, "w") as zf:
                zf.writestr("fabric.mod.json", json.dumps({"id": "fabmod", "icon": "assets/fabmod/icon.png"}))
                zf.writestr("assets/fabmod/icon.png", png_bytes)
            fab_icon = extract_mod_icon(fab_jar, cache_dir)
            self.assertIsNotNone(fab_icon)
            assert fab_icon is not None
            self.assertTrue(fab_icon.is_file())
            self.assertEqual(fab_icon.read_bytes(), png_bytes)

            # NeoForge mod with META-INF/neoforge.mods.toml logoFile
            neo_jar = tmp_p / "neomod.jar"
            with zipfile.ZipFile(neo_jar, "w") as zf:
                zf.writestr("META-INF/neoforge.mods.toml", 'modLoader="javafml"\nlogoFile="logo.png"\n')
                zf.writestr("logo.png", png_bytes)
            neo_icon = extract_mod_icon(neo_jar, cache_dir)
            self.assertIsNotNone(neo_icon)
            assert neo_icon is not None
            self.assertEqual(neo_icon.read_bytes(), png_bytes)

    def test_curseforge_search_paged_and_install(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mods_dir = Path(tmp) / "mods"

            def fake_fetch(url: str, timeout: int = 15):
                if "/cf/mods/search" in url:
                    return {
                        "data": [
                            {
                                "id": 12345,
                                "slug": "jei",
                                "name": "JEI",
                                "summary": "Just Enough Items",
                                "downloadCount": 1000000,
                                "authors": [{"name": "mezz"}],
                                "logo": {"thumbnailUrl": "https://cdn.example/jei.png"},
                            }
                        ],
                        "pagination": {"index": 20, "pageSize": 20, "resultCount": 1, "totalCount": 55},
                    }
                if "/cf/mods/12345/files" in url:
                    return {
                        "data": [
                            {
                                "id": 999001,
                                "releaseType": 1,
                                "fileName": "jei-1.21.1-neoforge.jar",
                                "downloadUrl": "https://cdn.example/jei.jar",
                                "hashes": [{"algo": 1, "value": "a" * 40}],
                                "dependencies": [{"modId": 54321, "relationType": 3}],
                            }
                        ]
                    }
                if "/cf/mods/54321/files" in url:
                    return {
                        "data": [
                            {
                                "id": 999002,
                                "releaseType": 1,
                                "fileName": "dep-lib.jar",
                                "downloadUrl": "https://cdn.example/dep-lib.jar",
                                "hashes": [],
                                "dependencies": [],
                            }
                        ]
                    }
                raise AssertionError(f"Unexpected URL: {url}")

            def fake_dl(url: str, dest: Path, expected_sha1=None):
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(b"cfjar")
                return True

            with mock.patch("pi_mc_launcher.content.mods.fetch_json", side_effect=fake_fetch):
                res = search_curseforge_paged("jei", "1.21.1", "neoforge", page=2, page_size=20)
            self.assertEqual(res.page, 2)
            self.assertEqual(res.total_pages, 3)
            self.assertEqual(res.hits[0].source, "curseforge")
            self.assertEqual(res.hits[0].title, "JEI")
            self.assertEqual(res.hits[0].icon_url, "https://cdn.example/jei.png")

            with mock.patch("pi_mc_launcher.content.mods.fetch_json", side_effect=fake_fetch), mock.patch(
                "pi_mc_launcher.content.mods.download_file", side_effect=fake_dl
            ):
                installed = install_curseforge_mod("12345", mods_dir, "1.21.1", "neoforge")
            self.assertEqual(sorted(p.name for p in installed), ["dep-lib.jar", "jei-1.21.1-neoforge.jar"])

    def test_is_mod_hit_installed_and_remote_icon_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            mods_dir = tmp_p / "mods"
            mods_dir.mkdir()
            jar = mods_dir / "sodium-fabric-0.6.13.jar"
            with zipfile.ZipFile(jar, "w") as zf:
                zf.writestr("fabric.mod.json", json.dumps({"id": "sodium", "name": "Sodium"}))

            hit_sodium = ModSearchHit(
                source="modrinth",
                project_id="AANobbMI",
                slug="sodium",
                title="Sodium",
                description="Fast renderer",
                downloads=100,
                author="jellysquid3",
                icon_url="https://cdn.example/sodium.png",
            )
            hit_other = ModSearchHit(
                source="modrinth",
                project_id="OTHER123",
                slug="iris",
                title="Iris Shaders",
                description="Shaders",
                downloads=50,
                author="coderbot",
            )
            self.assertTrue(is_mod_hit_installed(hit_sodium, mods_dir))
            self.assertFalse(is_mod_hit_installed(hit_other, mods_dir))

            jar.unlink()
            self.assertFalse(is_mod_hit_installed(hit_sodium, mods_dir))

            cache_dir = tmp_p / "cache"
            with mock.patch("pi_mc_launcher.content.mods.download_file") as m_dl:
                def _write(url, dest, timeout=8):
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(b"png")
                    return True
                m_dl.side_effect = _write
                p1 = fetch_remote_icon("https://cdn.example/sodium.png", cache_dir)
                p2 = fetch_remote_icon("https://cdn.example/sodium.png", cache_dir)
            self.assertIsNotNone(p1)
            self.assertEqual(p1, p2)
            self.assertEqual(m_dl.call_count, 1)

    def test_mrpack_import_backups_packs_and_version_delete(self) -> None:
        from pi_mc_launcher.content.extras import (
            add_local_pack,
            backup_profile,
            backup_world,
            delete_installed_version,
            format_playtime,
            import_mrpack,
            list_pack_files,
            list_worlds,
            toggle_pack_file,
        )

        self.assertEqual(format_playtime(30), "0m")
        self.assertEqual(format_playtime(900), "15m")
        self.assertEqual(format_playtime(4500), "1h 15m")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            paths = LauncherPaths(tmp_p / "launcher")
            cfg = load_config(paths)

            # 1. .mrpack import
            mrpack = tmp_p / "coolpack.mrpack"
            with zipfile.ZipFile(mrpack, "w") as zf:
                zf.writestr(
                    "modrinth.index.json",
                    json.dumps(
                        {
                            "name": "Pi Optimized",
                            "dependencies": {"minecraft": "1.21.4", "fabric-loader": "0.16.10"},
                            "files": [
                                {
                                    "path": "mods/sodium.jar",
                                    "hashes": {"sha1": "a" * 40},
                                    "downloads": ["https://cdn.example/sodium.jar"],
                                    "env": {"client": "required"},
                                }
                            ],
                        }
                    ),
                )
                zf.writestr("overrides/options.txt", "gamma:1.0\n")

            def fake_dl(url: str, dest: Path, expected_sha1=None):
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(b"modjar")
                return True

            with mock.patch("pi_mc_launcher.content.extras.download_file", side_effect=fake_dl):
                prof = import_mrpack(mrpack, paths, cfg)

            self.assertEqual(prof.name, "Pi Optimized")
            self.assertEqual(prof.mc_version, "1.21.4")
            self.assertEqual(prof.loader, "fabric")
            self.assertEqual(prof.loader_version, "0.16.10")
            gdir = paths.game_dir(prof)
            self.assertTrue((gdir / "mods" / "sodium.jar").is_file())
            self.assertTrue((gdir / "options.txt").is_file())

            # 2. Resource/shader pack local management
            src_pack = tmp_p / "faithful.zip"
            src_pack.write_bytes(b"zipbytes")
            rp_dir = gdir / "resourcepacks"
            dest_p = add_local_pack(src_pack, rp_dir)
            self.assertEqual(len(list_pack_files(rp_dir)), 1)
            dis_p = toggle_pack_file(dest_p)
            self.assertFalse(list_pack_files(rp_dir)[0].enabled)
            toggle_pack_file(dis_p)
            self.assertTrue(list_pack_files(rp_dir)[0].enabled)

            # 3. World & profile backups
            world_dir = gdir / "saves" / "SurvivalWorld"
            world_dir.mkdir(parents=True)
            (world_dir / "level.dat").write_bytes(b"worlddata")
            worlds = list_worlds(gdir)
            self.assertEqual(len(worlds), 1)
            w_zip = backup_world(world_dir, paths.root / "backups")
            self.assertTrue(w_zip.is_file())
            p_zip = backup_profile(paths, prof)
            self.assertTrue(p_zip.is_file())

            # 4. Installed version deletion
            vdir = paths.versions_dir / "1.21.4"
            vdir.mkdir(parents=True)
            (vdir / "1.21.4.json").write_text("{}", encoding="utf-8")
            self.assertTrue(delete_installed_version(paths, "1.21.4"))
            self.assertFalse(vdir.exists())

    def test_mod_conflict_scanner_and_auto_fix(self) -> None:
        from pi_mc_launcher.game.diagnostics import auto_fix_mod_report, scan_mods_folder

        with tempfile.TemporaryDirectory() as tmp:
            mods_dir = Path(tmp) / "mods"
            mods_dir.mkdir()

            def _make_fabric_jar(fname: str, payload: dict) -> Path:
                p = mods_dir / fname
                with zipfile.ZipFile(p, "w") as zf:
                    zf.writestr("fabric.mod.json", json.dumps(payload))
                return p

            _make_fabric_jar(
                "sodium-0.5.jar",
                {"id": "sodium", "name": "Sodium", "version": "0.5", "depends": {"minecraft": "1.20.1"}},
            )
            _make_fabric_jar(
                "sodium-0.6.jar",
                {"id": "sodium", "name": "Sodium", "version": "0.6", "depends": {"minecraft": ">=1.21.4"}},
            )
            _make_fabric_jar(
                "iris-1.8.jar",
                {"id": "iris", "name": "Iris", "version": "1.8", "depends": {"minecraft": ">=1.21.4", "cloth-config": "*"}},
            )

            rep = scan_mods_folder(mods_dir, "1.21.4", "fabric")
            self.assertEqual(rep.total_enabled, 3)
            self.assertIn("sodium", rep.duplicates)
            self.assertIn("cloth-config", rep.missing_deps)
            self.assertTrue(any(m.version == "0.5" for m, _ in rep.version_mismatches))

            with mock.patch("pi_mc_launcher.game.diagnostics.install_modrinth_mod", return_value=[mods_dir / "cloth.jar"]):
                dups_f, deps_f, _notes = auto_fix_mod_report(rep, mods_dir, "1.21.4", "fabric")
            self.assertEqual(dups_f, 1)
            self.assertEqual(deps_f, 1)

    def test_dynamic_ram_and_jvm_tuner(self) -> None:
        from pi_mc_launcher.game import diagnostics
        from pi_mc_launcher.game.diagnostics import tune_jvm_for_profile

        light = tune_jvm_for_profile(total_ram_mb=4096, mod_count=8, java_major=21, arch="arm64")
        self.assertLessEqual(light.ram_mb, 2048)
        self.assertIn("-XX:+UseG1GC", light.jvm_args)

        modded = tune_jvm_for_profile(total_ram_mb=8192, mod_count=50, java_major=21, arch="arm64")
        self.assertEqual(modded.ram_mb, 3072)
        self.assertIn("MaxGCPauseMillis=40", modded.jvm_args)

        heavy = tune_jvm_for_profile(total_ram_mb=8192, mod_count=140, java_major=25, arch="arm64")
        self.assertEqual(heavy.ram_mb, 4096)
        self.assertIn("-XX:+UseG1GC", heavy.jvm_args)  # ZGC needs more memory than that computer can spare
        self.assertIn("-XX:+UseZGC", tune_jvm_for_profile(total_ram_mb=16000, mod_count=140, java_major=25, arch="x64").jvm_args)

        for old in diagnostics._OLD_G1:
            self.assertEqual(diagnostics.without_old_advice(old), diagnostics.G1_FLAGS)
        self.assertEqual(diagnostics.without_old_advice(old + " -Dmine=1"), diagnostics.G1_FLAGS + " -Dmine=1")
        mine = old.replace("MaxGCPauseMillis=200", "MaxGCPauseMillis=90")
        self.assertEqual(diagnostics.without_old_advice(mine), mine)

    def test_deduplicated_snapshots_and_shared_assets(self) -> None:
        from pi_mc_launcher.content.snapshots import (
            create_snapshot,
            disable_shared_assets,
            enable_shared_assets,
            is_shared_assets_enabled,
            list_snapshots,
            restore_snapshot,
        )

        with tempfile.TemporaryDirectory() as tmp:
            paths = LauncherPaths(Path(tmp) / "launcher")
            cfg = load_config(paths)
            prof = cfg.active_profile()
            gdir = paths.game_dir(prof)
            (gdir / "config").mkdir(exist_ok=True)
            cfg_file = gdir / "config" / "sodium.json"
            cfg_file.write_text('{"fps": true}', encoding="utf-8")
            (gdir / "options.txt").write_text("gamma:1.0\n", encoding="utf-8")

            snap1 = create_snapshot(paths, prof, label="first")
            self.assertEqual(snap1.file_count, 2)
            self.assertEqual(snap1.new_objects, 2)

            # Second identical snapshot should store 0 new objects (full deduplication)
            snap2 = create_snapshot(paths, prof, label="second")
            self.assertEqual(snap2.file_count, 2)
            self.assertEqual(snap2.new_objects, 0)
            self.assertGreaterEqual(len(list_snapshots(paths, prof)), 1)

            # Mutate file, then roll back
            cfg_file.write_text('{"fps": false}', encoding="utf-8")
            restored = restore_snapshot(paths, prof, snap1.manifest_path)
            self.assertEqual(restored, 2)
            self.assertEqual(cfg_file.read_text(encoding="utf-8"), '{"fps": true}')

            # Cross-instance shared assets enable/disable
            self.assertFalse(is_shared_assets_enabled(paths, prof))
            enable_shared_assets(paths, prof)
            self.assertTrue(is_shared_assets_enabled(paths, prof))
            self.assertTrue((gdir / "resourcepacks").is_symlink())
            self.assertTrue((gdir / "options.txt").is_symlink())
            self.assertEqual((gdir / "options.txt").read_text(encoding="utf-8"), "gamma:1.0\n")

            disable_shared_assets(paths, prof)
            self.assertFalse(is_shared_assets_enabled(paths, prof))
            self.assertFalse((gdir / "options.txt").is_symlink())
            self.assertEqual((gdir / "options.txt").read_text(encoding="utf-8"), "gamma:1.0\n")

    def test_server_slp_ping_and_direct_jump_args(self) -> None:
        import socket
        import struct
        import threading
        from pi_mc_launcher.game.servers import _pack_varint, ping_minecraft_server

        # Spin up a tiny localhost mock Minecraft SLP server
        srv_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv_sock.bind(("127.0.0.1", 0))
        port = srv_sock.getsockname()[1]
        srv_sock.listen(1)

        def _serve_once() -> None:
            try:
                conn, _ = srv_sock.accept()
                with conn:
                    conn.settimeout(2.0)
                    # Drain handshake + status request
                    conn.recv(4096)
                    body = json.dumps(
                        {
                            "version": {"name": "1.21.4", "protocol": 769},
                            "players": {"max": 20, "online": 7},
                            "description": {"text": "§aPi §lSMP"},
                        }
                    ).encode("utf-8")
                    pkt = b"\x00" + _pack_varint(len(body)) + body
                    conn.sendall(_pack_varint(len(pkt)) + pkt)
                    # Echo ping packet
                    ping_req = conn.recv(64)
                    if len(ping_req) >= 10:
                        conn.sendall(ping_req[:10])
            finally:
                srv_sock.close()

        t = threading.Thread(target=_serve_once, daemon=True)
        t.start()

        st = ping_minecraft_server(f"127.0.0.1:{port}", timeout=2.0)
        t.join(timeout=2.0)
        self.assertTrue(st.online)
        self.assertEqual(st.players_online, 7)
        self.assertEqual(st.players_max, 20)
        self.assertEqual(st.motd, "Pi SMP")
        self.assertEqual(st.version_name, "1.21.4")

        # Verify Direct Jump CLI flag in build_launch_command
        with tempfile.TemporaryDirectory() as tmp:
            paths = LauncherPaths(Path(tmp) / "launcher")
            paths.ensure()
            prof = Profile(id="p1", name="P1", mc_version="1.21.4", loader="fabric", java_path=JAVA)
            acc = make_offline_account("Steve")
            prepared = PreparedLaunch(
                version_id="1.21.4",
                resolved_json={"mainClass": "net.minecraft.client.main.Main", "arguments": {"jvm": [], "game": []}},
                classpath=[paths.root / "client.jar"],
                natives_dir=paths.natives_dir("1.21.4"),
                assets_dir=paths.assets_dir,
                asset_index_id="1.21",
                java_major_required=21,
                client_jar=paths.root / "client.jar",
            )
            argv, _env = build_launch_command(paths, prof, acc, prepared, quick_play_server="play.example.net:25565")
            self.assertIn("--quickPlayMultiplayer", argv)
            self.assertIn("play.example.net:25565", argv)

    def test_interactive_crash_log_translator(self) -> None:
        from pi_mc_launcher.game.diagnostics import analyze_crash_text

        oom = analyze_crash_text("java.lang.OutOfMemoryError: Java heap space")
        self.assertIn("Out of Memory", oom.title)

        segv = analyze_crash_text("# A fatal error has been detected by the Java Runtime Environment:\n#  SIGSEGV")
        self.assertIn("SIGSEGV", segv.title)

        with tempfile.TemporaryDirectory() as tmp:
            mods_dir = Path(tmp) / "mods"
            mods_dir.mkdir()
            bad_jar = mods_dir / "brokenmod-1.0.jar"
            with zipfile.ZipFile(bad_jar, "w") as zf:
                zf.writestr("fabric.mod.json", json.dumps({"id": "brokenmod", "name": "Broken Mod"}))

            report = "MixinApplyError: Mixin failed from mod brokenmod\nSuspected Mods: Broken Mod (brokenmod)"
            res = analyze_crash_text(report, mods_dir=mods_dir)
            self.assertEqual(res.offending_jar, bad_jar)
            self.assertIn("Broken Mod", res.title)

    def test_box64_and_fex_x86_wrapper_launch_command(self) -> None:
        from pi_mc_launcher.core.config import is_x86_64_elf

        with tempfile.TemporaryDirectory() as tmp:
            paths = LauncherPaths(Path(tmp) / "launcher")
            paths.ensure()

            # Create a fake 64-bit x86_64 ELF binary (EM_X86_64 = 62)
            fake_x86_java = paths.root / "x86_jdk" / "jdk-21" / "bin" / "java"
            fake_x86_java.parent.mkdir(parents=True)
            elf_hdr = b"\x7fELF\x02\x01\x01" + b"\x00" * 11 + b"\x3e\x00"
            fake_x86_java.write_bytes(elf_hdr + b"\x00" * 64)
            fake_x86_java.chmod(0o755)
            self.assertTrue(is_x86_64_elf(fake_x86_java))

            prof = Profile(
                id="x86test",
                name="Legacy x86",
                mc_version="1.20.1",
                loader="fabric",
                java_path=str(fake_x86_java),
                x86_wrapper="box64",
            )
            acc = make_offline_account("Steve")
            prepared = PreparedLaunch(
                version_id="1.20.1",
                resolved_json={"mainClass": "net.minecraft.client.main.Main", "arguments": {"jvm": [], "game": []}},
                classpath=[paths.root / "client.jar"],
                natives_dir=paths.natives_dir("1.20.1", suffix="-x86_64"),
                assets_dir=paths.assets_dir,
                asset_index_id="1.20",
                java_major_required=21,
                client_jar=paths.root / "client.jar",
            )

            with mock.patch("pi_mc_launcher.core.config.detect_x86_wrappers", return_value={"box64": "/usr/bin/box64", "fex": None}):
                argv, env = build_launch_command(paths, prof, acc, prepared)
            self.assertEqual(argv[0], "/usr/bin/box64")
            self.assertEqual(argv[1], str(fake_x86_java))
            self.assertIn("-Dorg.lwjgl.system.allocator=system", argv)
            self.assertIn("-XX:-TieredCompilation", argv)
            self.assertIn("-XX:-UseOnStackReplacement", argv)
            self.assertIn("-XX:UseAVX=0", argv)
            self.assertIn("-XX:UseSSE=2", argv)
            self.assertIn("-XX:-UseSHA", argv)
            self.assertIn("-XX:-UseCompressedOops", argv)
            self.assertEqual(env.get("BOX64_JVM"), "1")
            self.assertEqual(env.get("BOX64_DYNAREC"), "1")
            self.assertEqual(env.get("BOX64_DYNAREC_BIGBLOCK"), "0")
            self.assertEqual(env.get("BOX64_DYNAREC_STRONGMEM"), "2")
            self.assertEqual(env.get("BOX64_SSE42"), "0")
            self.assertEqual(env.get("BOX64_AVX"), "0")

            # Without Box64 the workarounds go away, but a single flag someone chose stays
            prof.x86_wrapper = "off"
            prof.jvm_args = "-Xss2M " + " ".join(BOX64_JVM_FLAGS)
            with mock.patch("pi_mc_launcher.game.runner.pick_best_java", return_value="java"):
                prof.java_path = ""
                argv, _env = build_launch_command(paths, prof, acc, prepared)
                self.assertIn("-Xss2M", argv)
                self.assertEqual(set(argv) & set(BOX64_JVM_FLAGS), {"-XX:+UnlockDiagnosticVMOptions"})
                prof.jvm_args = "-XX:-UseCompressedOops"
                self.assertIn("-XX:-UseCompressedOops", build_launch_command(paths, prof, acc, prepared)[0])
            prof.java_path = str(fake_x86_java)

            # Verify FEX-Emu wrapper selection
            prof.x86_wrapper = "fex"
            with mock.patch("pi_mc_launcher.core.config.detect_x86_wrappers", return_value={"box64": None, "fex": "/usr/bin/FEXInterpreter"}):
                argv_fex, _env_fex = build_launch_command(paths, prof, acc, prepared)
            self.assertEqual(argv_fex[0], "/usr/bin/FEXInterpreter")
            self.assertEqual(argv_fex[1], str(fake_x86_java))

    @unittest.skipIf(sys.platform == "win32", "Box64 and FEX-Emu are for Linux")
    def test_quick_x86_java_installer(self) -> None:
        import io
        import tarfile
        from pi_mc_launcher.content.extras import install_x86_java

        with tempfile.TemporaryDirectory() as tmp:
            paths = LauncherPaths(Path(tmp) / "launcher")
            # Build an in-memory .tar.gz containing jdk-21/bin/java with a valid x86_64 ELF header
            buf = io.BytesIO()
            elf_bytes = b"\x7fELF\x02\x01\x01" + b"\x00" * 11 + b"\x3e\x00" + b"\x00" * 64
            with tarfile.open(fileobj=buf, mode="w:gz") as tf:
                ti = tarfile.TarInfo("jdk-21.0.5+11-jre/bin/java")
                ti.size = len(elf_bytes)
                ti.mode = 0o755
                tf.addfile(ti, io.BytesIO(elf_bytes))
            tar_bytes = buf.getvalue()

            class _FakeResp:
                headers = {"Content-Length": str(len(tar_bytes))}

                def __init__(self) -> None:
                    self._stream = io.BytesIO(tar_bytes)

                def read(self, n: int = -1) -> bytes:
                    return self._stream.read(n)

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

            with mock.patch("pi_mc_launcher.content.extras.urllib.request.urlopen", return_value=_FakeResp()):
                java_bin = install_x86_java(paths, major=21)
            self.assertTrue(java_bin.is_file())
            self.assertEqual(java_bin.name, "java")
            self.assertIn("temurin-21-x64", str(java_bin))

    def test_forge_local_client_jar_with_empty_url_is_on_classpath(self) -> None:
        lib = {
            "name": "net.minecraftforge:forge:1.21.1-52.1.22:client",
            "downloads": {
                "artifact": {
                    "path": "net/minecraftforge/forge/1.21.1-52.1.22/forge-1.21.1-52.1.22-client.jar",
                    "url": "",
                    "sha1": "1a83ce5acc826f5d71c7f7ce29a3908df7251049",
                }
            },
        }
        cp_t, nat_t = _resolve_library_targets(lib, "linux", "arm64", "natives-linux-arm64")
        self.assertIsNotNone(cp_t)
        self.assertEqual(cp_t[0], "")
        self.assertEqual(cp_t[1], "net/minecraftforge/forge/1.21.1-52.1.22/forge-1.21.1-52.1.22-client.jar")
        self.assertIsNone(nat_t)

    def test_server_browser_world3d_mod_universe_and_settings_toggles(self) -> None:
        import gzip
        import struct
        from pi_mc_launcher.content.mod_universe import build_mod_galaxy
        from pi_mc_launcher.game.servers import filter_browser_servers
        from pi_mc_launcher.ui.world3d import build_voxel_chunk, read_level_dat_info

        # 1. Server Browser filtering
        all_srvs = filter_browser_servers()
        self.assertGreaterEqual(len(all_srvs), 8)
        pvp_srvs = filter_browser_servers(category="PvP")
        self.assertTrue(len(pvp_srvs) >= 1 and all(s.category == "PvP" for s in pvp_srvs))
        hyp = filter_browser_servers(query="hypixel")
        self.assertEqual(len(hyp), 1)
        self.assertEqual(hyp[0].address, "mc.hypixel.net")

        # 2. 3D World Preview level.dat NBT reader + voxel terrain builder
        with tempfile.TemporaryDirectory() as tmp:
            wdir = Path(tmp) / "MySurvival"
            wdir.mkdir()
            # Minimal gzipped NBT containing LevelName="PiWorld", seed=424242, GameType=1
            nbt = (
                b"\x0a\x00\x00"
                + b"\x08" + struct.pack(">H", 9) + b"LevelName" + struct.pack(">H", 7) + b"PiWorld"
                + b"\x04" + struct.pack(">H", 4) + b"seed" + struct.pack(">q", 424242)
                + b"\x03" + struct.pack(">H", 8) + b"GameType" + struct.pack(">i", 1)
                + b"\x00"
            )
            (wdir / "level.dat").write_bytes(gzip.compress(nbt))
            info = read_level_dat_info(wdir)
            self.assertEqual(info.name, "PiWorld")
            self.assertEqual(info.seed, 424242)
            self.assertEqual(info.game_type, "Creative")

            blocks = build_voxel_chunk(info.seed, radius=4)
            self.assertGreater(len(blocks), 80)
            self.assertIn("gold_block", blocks.values())

            # Verify superflat detection & right-side-up camera Up vector + block models
            from pi_mc_launcher.ui.world3d import WorldPreview3D, _block_model_kind, generate_procedural_chunk

            (wdir / "data" / "minecraft").mkdir(parents=True)
            (wdir / "data" / "minecraft" / "world_gen_settings.dat").write_bytes(gzip.compress(b"minecraft:flat"))
            info_flat = read_level_dat_info(wdir)
            self.assertTrue(info_flat.is_flat)
            flat_chunk = generate_procedural_chunk(0, 0, info_flat.seed, is_flat=True)
            self.assertEqual(flat_chunk[(0, -61, 0)], "grass_block")
            self.assertEqual(_block_model_kind("oak_slab"), "slab")
            self.assertEqual(_block_model_kind("oak_stairs"), "stairs")
            self.assertEqual(_block_model_kind("torch"), "torch")
            self.assertEqual(_block_model_kind("poppy"), "cross")

            wp = WorldPreview3D()
            _fwd, _right, up = wp._camera_vectors()
            self.assertGreater(up[1], 0.0)  # Never flipped upside-down!

            # 3. Mod Universe galaxy builder (planets, dependency links, missing ghost planet & warnings)
            mods_dir = Path(tmp) / "mods"
            mods_dir.mkdir()
            with zipfile.ZipFile(mods_dir / "core-1.0.jar", "w") as zf:
                zf.writestr("fabric.mod.json", json.dumps({"id": "corelib", "name": "Core Lib", "version": "1.0"}))
            with zipfile.ZipFile(mods_dir / "addon-1.0.jar", "w") as zf:
                zf.writestr(
                    "fabric.mod.json",
                    json.dumps({"id": "cooladdon", "name": "Cool Addon", "version": "1.0", "depends": {"corelib": "*", "missinglib": "*"}}),
                )

            planets, edges, _rep = build_mod_galaxy(mods_dir, "1.21.4", "fabric")
            by_id = {p.mod_id: p for p in planets}
            self.assertIn("corelib", by_id)
            self.assertIn("cooladdon", by_id)
            self.assertIn("missinglib", by_id)
            self.assertTrue(by_id["missinglib"].is_missing_ghost)
            self.assertTrue(len(by_id["cooladdon"].warnings) >= 1)
            self.assertIn(("cooladdon", "corelib", False), edges)
            self.assertIn(("cooladdon", "missinglib", True), edges)

            # 4. Settings toggles roundtrip in config.json
            paths = LauncherPaths(Path(tmp) / "cfg")
            cfg = load_config(paths)
            cfg.enable_server_browser = False
            cfg.enable_world_preview = False
            cfg.enable_mod_universe = False
            cfg.enable_wavy_cape = False
            save_config(paths, cfg)
            cfg2 = load_config(paths)
            self.assertFalse(cfg2.enable_server_browser)
            self.assertFalse(cfg2.enable_world_preview)
            self.assertFalse(cfg2.enable_mod_universe)
            self.assertFalse(cfg2.enable_wavy_cape)


if __name__ == "__main__":
    unittest.main()
