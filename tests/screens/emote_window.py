#!/usr/bin/env python3
"""Uses the launcher's emote window like a person would, and takes pictures of it. Needs a screen, for example xvfb-run.

Usage: emote_window.py SCREENSHOT_FOLDER
Not part of the unit tests.
"""
# ruff: noqa: E402, E701, E702

import array
import math
import os
import shutil
import sys
import tempfile
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
S = Path(sys.argv[1]).resolve()
S.mkdir(parents=True, exist_ok=True)
os.chdir(ROOT)
sys.path.insert(0, "src")

import gi

gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1"); gi.require_version("Gsk", "4.0")
from gi.repository import Adw, GLib, Gsk, Gtk

from pi_mc_launcher.ui import emote_window as ew
from pi_mc_launcher.content import emotes
from pi_mc_launcher.multimedia import media

ew.Track=lambda *a,**k: media.Track(*a,**k,sink="fakesink sync=true")
T=Path(tempfile.mkdtemp()); game=T/"game"; (game/"my-emotes").mkdir(parents=True)
shutil.copy("docs/examples/my-emote.piemote",game/"my-emotes/wave.piemote"); shutil.copy("docs/examples/backflip.piemote",game/"my-emotes")
emotes.add(game,open("docs/examples/robot.piemote").read(),None)
w=wave.open(str(T/"tone.wav"),"wb"); w.setnchannels(2); w.setsampwidth(2); w.setframerate(44100)
w.writeframes(array.array("h",(int(8000*math.sin(i/2/20)) for i in range(44100*2*3))).tobytes()); w.close()
app=Adw.Application(application_id="x.test.Emotes"); bad=[]
def shot(win,name):
    pa=Gtk.WidgetPaintable.new(win); n=None; c=GLib.MainContext.default(); end=time.monotonic()+1.5
    while n is None and time.monotonic()<end:
        c.iteration(False); W,H=pa.get_intrinsic_width(),pa.get_intrinsic_height(); s=Gtk.Snapshot(); pa.snapshot(s,W,H); n=s.to_node()
    if n is None: print("no picture",name); return
    r=Gsk.CairoRenderer(); r.realize(None); r.render_texture(n,None).save_to_png(str(S/f"{name}.png")); r.unrealize()
def check(ok,what): print("ok  " if ok else "BAD ",what); bad.extend([] if ok else [what])
def steps(win):
    e=lambda: win.emote
    yield 800; shot(win,"1-new")
    check(not win.changed(),"new is unchanged")
    win.open(game/"my-emotes/wave.piemote"); check(win.playing,"plays"); check(win.noted,"has notes"); yield 1300
    check(win.now>0.9,"time goes on %.2f"%win.now); win._seek(0.25); check(not win.playing,"stops"); check(len(e().frames)==4,"4 frames")
    win.parts["left_leg"].set_expanded(True); win.parts["left_leg"].sliders[0].set_value(60); yield 300
    check(len(e().frames)==5 and e().frames[1].parts=={"left_leg":(60,0)} and e().frames[0].parts["left_leg"]==(0,0),"slider makes a frame")
    win.parts["left_leg"].sliders[0].set_value(70); check(len(win._before)==1,"one undo for one drag")
    win.parts["right_fingers"]._shape(type("D",(),{"get_selected":lambda s:6,"set_selected":lambda s,n:None})(),None)
    check(e().frames[1].parts["right_fingers"]==(90,0,0,90,90,18),"hand shape"); yield 200; shot(win,"2-edit")
    win._forget_part("right_fingers"); check("right_fingers" not in e().frames[1].parts,"forget")
    win.undo(); win.undo(); win.undo(); check(len(e().frames)==4 and not win.changed(),"undo all"); win.redo(); check(len(e().frames)==5,"redo")
    n=win._move_frame(1,0.7); check(e().frames[n].time==0.7 and n==2,"move a frame"); win._seek(0.7); win._delete_frame(); check(len(e().frames)==4,"delete")
    win._seek(0); win._mirror(); check(e().frames[0].parts["left_arm"]==(0,165,0),"mirror")
    win.length_row.set_value(1); check(e().length==1.5 and abs(win.length_row.get_value()-1.5)<.001,"length stops at last frame")
    win.length_row.set_value(4); win.name_row.set_text("Test One"); yield 200
    win._read_sound(T/"tone.wav"); yield 1500
    check(win.sound is not None and abs(win.sound.seconds-3)<.1,"sound read"); check(win.playing and win.track is not None,"sound plays")
    yield 800; check(win.track.played>16000,"samples go out %d"%win.track.played); print("gain",round(win.gain,2))
    win.start_row.set_value(1); yield 2500; check(win.sound and abs(win.sound.seconds-2)<.1,"sound starts later"); shot(win,"3-sound")
    check(len(list(T.glob("cache/*.pcm")))==1,"one temporary file")
    win.add(); yield 1500
    names=[(a.name,round(a.seconds)) for a in emotes.added(game)]; check(names==[("Robot",0),("Test One",2)],f"in the game {names}")
    check(not win.changed() and win.source and not list(T.glob("cache/*.pcm")),"clean after adding")
    win.name_row.set_text("Test Two"); win.add(); yield 800
    names=[(a.name,round(a.seconds)) for a in emotes.added(game)]; check(names==[("Robot",0),("Test Two",2)],f"replaced {names}")
    win.play(); yield 500; check(win.track and win.track.played>5000,"packed sound plays"); yield 200; shot(win,"4-game")
    win._write(T/"saved.piemote"); check(emotes.Emote.read((T/"saved.piemote").read_text())==e(),"saved")
    (T/"bad.piemote").write_text('{"name":"x",,}'); check(not win.open(T/"bad.piemote"),"bad file"); check(e().name=="Test Two","stays"); yield 300; shot(win,"5-bad")
    win.open(game/"my-emotes/backflip.piemote"); yield 2700; check(win.now<1.3,"once, then again %.2f"%win.now)
    t=[]; l=time.monotonic()
    big='{"name":"Big","loop":true,"frames":['+",".join('{"time":%g,"right_arm":[%d,20],"head":%d,"ease":"linear"}'%(i/30,i%90,i%40) for i in range(9000))+"]}"
    (T/"big.piemote").write_text(big); win.open(T/"big.piemote"); print("open big %.2f s"%(time.monotonic()-l)); yield 600
    l=time.monotonic(); win._seek(100.0); win._set_part("head",(5,0,0)); print("change big %.2f s"%(time.monotonic()-l)); yield 200; shot(win,"6-big")
    win.undo(); c=os.times(); yield 100; win.play(); c=os.times(); yield 3000; d=os.times(); print("cpu while playing %.0f%%"%((d.user+d.system-c.user-c.system)/3*100))
    win.new(); yield 200; win.name_row.set_text("Lost?"); win.close(); yield 500; check(not win.closed,"asks before closing"); shot(win,"7-ask"); win._close_now(); yield 200; check(win.closed,"closed")
    # And from the launcher itself
    os.environ["PI_MC_DIR"] = str(T / "launcher")
    from pi_mc_launcher.core import config
    from pi_mc_launcher.ui import gui_gtk
    paths = config.LauncherPaths(T / "launcher"); cfg = config.load_config(paths)
    cfg.check_updates = cfg.discord = cfg.background = False; config.save_config(paths, cfg)
    main = gui_gtk.PiMcLauncherWindow(app, T / "launcher"); main.present(); yield 2000
    check(main.emotes_row.get_visible() == main.ed_client_row.get_sensitive(), "the row is there with Pi Client only")
    main.emotes_row.activate() if main.emotes_row.get_visible() else main._open_emotes(); yield 600
    opened = main.emote_window
    check(opened is not None and opened.get_mapped() and opened.game == paths.game_dir(main.cfg.active_profile()), "the launcher opens it")
    main._open_emotes(); check(main.emote_window is opened, "only once"); opened.close(); yield 300
    main._open_emotes(); check(main.emote_window is not opened, "and again after it was closed"); yield 300; shot(main, "8-launcher")
    main.emote_window.close(); yield 300
    # Links: a web page can open them, so each one asks first
    gui_gtk.modpack_facts = lambda project: (f"Pack {project}", "About it")
    installed = []; main._install_modpack = lambda project, title: installed.append((project, title))
    main.on_order({"do": "modpack", "project": "some-pack"}); yield 900
    ask = main.get_visible_dialog()
    check(ask is not None and ask.get_heading() == "Install Pack some-pack?" and not installed, "a modpack link asks"); shot(main, "9-modpack-link")
    ask.emit("response", "install"); ask.force_close(); yield 500
    check(installed == [("some-pack", "Pack some-pack")], "and installs after a yes")
    page, sent = main.friends_page, []
    main.cfg.friends = True; page.state = {"parties": []}; page.do = lambda kind, **more: sent.append((kind, more))
    page.join_party("abcdefghijkl", world=True); yield 700
    ask = main.get_visible_dialog(); check(ask is not None and ask.get_heading() == "Join this world?" and not sent, "a world link asks"); shot(main, "9-world-link")
    ask.emit("response", "join"); ask.force_close(); yield 300
    check(sent == [("knock", {"code": "abcdefghijkl"})], "and knocks after a yes")
def go(a):
    win=ew.EmoteWindow(None,game,"Test",T/"cache"); win.set_application(a); win.present(); it=steps(win)
    def nxt():
        try: GLib.timeout_add(next(it),nxt)
        except StopIteration: app.quit()
        except Exception:
            import traceback; traceback.print_exc(); bad.append("crash"); app.quit()
        return False
    nxt()
app.connect("activate",go); GLib.timeout_add(50000,app.quit); app.run([]); shutil.rmtree(T)
print("Everything worked" if not bad else f"FAILED: {bad}")
raise SystemExit(bool(bad))
