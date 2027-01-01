package dev.piclient;

import com.mojang.blaze3d.platform.InputConstants;
import java.io.IOException;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import net.minecraft.client.gui.screens.ConfirmLinkScreen;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.client.input.MouseButtonEvent;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.world.entity.player.PlayerSkin;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/** Takes a .piemote file, and a sound if you like, and shows what comes out. It follows the files while you edit them. */
public final class AddEmoteScreen extends BaseScreen {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final boolean TEST = Boolean.getBoolean("piclient.test");
    private static final URI GUIDE = URI.create("https://github.com/chezz24133/pi-mc-launcher/blob/main/docs/piemote.md");
    private static final int ROW = 18;
    private static final int GAP = 4;
    private static final int RED = 0xFFFF6B6B;
    private static final int LOOK_EVERY = 10; // ticks between two looks at the files
    private static final double PAUSE = 1; // seconds between two rounds of an emote that ends

    private static Path file;
    private static Path soundFile;
    private PiEmote emote; // without its sound
    private PiEmote whole;
    private String problem = "";
    private Sound sound;
    private String soundAbout = "";
    private boolean soundWrong;
    private boolean reading;
    private boolean saving;
    private double heardStart = -1; // what was asked of it
    private double heardLength;
    private volatile int question; // the last one that was asked about a sound
    private String told = "";
    private long fileTime = -1;
    private long soundTime = -1;
    private long since;
    private int ticks;
    private boolean listed;
    private static boolean choosing; // the window stays open when this screen closes

    public AddEmoteScreen() {
        super("Add emote");
    }

    @Override
    protected void init() {
        look();
    }

    // Files

    private static long changed(Path path) {
        try {
            return path == null ? -1 : Files.getLastModifiedTime(path).toMillis();
        } catch (IOException e) {
            return -1; // an editor may be replacing it right now
        }
    }

    /** Reads what changed. */
    private void look() {
        long now = changed(file);
        if (now != fileTime && (now != -1 || emote == null)) {
            fileTime = now;
            read();
        }
        long then = changed(soundFile);
        if (then != soundTime && then != -1) {
            soundTime = then;
            hear();
        }
    }

    private void read() {
        if (file == null) {
            return;
        }
        emote = null;
        problem = "";
        try {
            if (Files.size(file) > PiEmote.MOST_TEXT) {
                throw new PiEmote.Problem("This is too big for a .piemote file");
            }
            emote = PiEmote.read(Files.readAllBytes(file));
        } catch (PiEmote.Problem e) {
            problem = e.getMessage();
        } catch (IOException e) {
            problem = "This file can't be read";
        }
        if (TEST) {
            LOG.info("Add emote: {} {}", file.getFileName(), emote == null ? problem : "is " + emote.name);
        }
        if (emote != null && (heardStart != emote.soundStart || heardLength != emote.soundWanted())) {
            hear();
        }
        join();
    }

    private void hear() {
        if (soundFile == null) {
            return;
        }
        int mine = ++question;
        reading = soundWrong = false;
        if (emote == null) { // they say which part of it is needed
            soundAbout = "Waits for the moves";
            heardStart = -1;
            return;
        }
        heardStart = emote.soundStart;
        heardLength = emote.soundWanted();
        reading = true;
        soundAbout = "Reading…";
        Added.sound(minecraft, soundFile, heardStart, heardLength, new Added.Hearing() {
            @Override
            public boolean wanted() {
                return mine == question;
            }

            @Override
            public void progress(double now) {
                if (wanted() && reading) {
                    soundAbout = "Reading… " + seconds(now);
                }
            }

            @Override
            public void done(Sound made, boolean more, String wrong) {
                if (!wanted()) {
                    return;
                }
                reading = false;
                sound = made;
                soundWrong = made == null;
                soundAbout = made == null ? wrong : seconds(made.pieces() * (double) PiEmote.PACKET / PiEmote.RATE) + (more ? " of it" : "");
                if (TEST) {
                    LOG.info("Add emote: sound {} {}", soundFile.getFileName(), soundAbout);
                }
                join();
            }
        });
    }

    @Override
    public void removed() {
        question++; // nobody waits for it any more
        if (reading) {
            reading = false;
            soundTime = -1; // again, if this one comes back
        }
        super.removed();
    }

    private void join() {
        whole = emote;
        try {
            if (emote != null && sound != null) {
                whole = emote.with(sound, "preview");
            }
        } catch (PiEmote.Problem e) {
            problem = e.getMessage();
        }
        since = System.nanoTime();
    }

    private void noSound() {
        question++;
        reading = false;
        soundFile = null;
        soundTime = -1;
        sound = null;
        soundAbout = "";
        soundWrong = false;
        join();
    }

    private static String seconds(double seconds) {
        long whole = (long) seconds;
        return whole < 60 ? String.format(Locale.ROOT, "%.1f s", seconds)
                : whole < 3600 ? String.format(Locale.ROOT, "%d:%02d min", whole / 60, whole % 60)
                : String.format(Locale.ROOT, "%d:%02d:%02d h", whole / 3600, whole / 60 % 60, whole % 60);
    }

    private void use(Path path, boolean isSound) {
        told = "";
        if (isSound) {
            soundFile = path;
            soundTime = changed(path);
            sound = null;
            hear();
        } else {
            file = path;
            fileTime = changed(path);
            read();
        }
    }

    private void choose(boolean isSound) {
        if (choosing) {
            return;
        }
        choosing = true;
        told = "";
        Compat.chooseFile(minecraft, isSound ? "Choose a sound" : "Choose a .piemote file", isSound ? null : "piemote", (path, wrong) -> minecraft.execute(() -> {
            choosing = false;
            if (path != null) {
                use(path, isSound);
            } else if (!wrong.isEmpty()) {
                LOG.info("Add emote: no window to choose files: {}", wrong);
                told = "No window to choose files here. Drag the file onto this one";
            }
        }));
    }

    @Override
    public void onFilesDrop(List<Path> files) {
        for (Path path : files) {
            use(path, !path.toString().toLowerCase(Locale.ROOT).endsWith(".piemote"));
        }
    }

    private void example() {
        try {
            use(Added.example(), false);
            Compat.openFolder(file.getParent());
            told = "Edit the file, this follows along";
        } catch (IOException e) {
            LOG.warn("Could not write the example", e);
            told = "The example could not be written";
        }
    }

    private void add() {
        if (whole == null || reading || saving) {
            return;
        }
        saving = true;
        told = "Saving…";
        Added.add(minecraft, whole, wrong -> {
            saving = false;
            told = wrong;
            if (wrong.isEmpty()) {
                file = soundFile = null;
                EmoteScreen.showAdded();
                if (Compat.screen(minecraft) == this) {
                    Compat.setScreen(minecraft, new EmoteScreen());
                }
            }
        });
    }

    @Override
    public void tick() {
        if (++ticks % LOOK_EVERY == 0) {
            look();
        }
    }

    // Preview

    /** In seconds since the emote began, this time around. */
    private double age() {
        double age = (System.nanoTime() - since) / 1e9;
        return whole.loop ? age : age % (whole.length + PAUSE);
    }

    /** What it sounds like, or null. */
    Jingles.Now playing() {
        return whole == null || whole.soundPieces() == 0 || !whole.loop && age() > whole.length ? null : new Jingles.Now("preview", whole, age() * 1000, 0.8f);
    }

    private void preview(Canvas g, int x1, int y1, int x2, int y2) {
        g.fill(x1, y1, x2, y2, 0xFF000000 | Settings.theme.button());
        double now = System.nanoTime() / 1e9;
        PlayerSkin skin = FaceScreen.skin(minecraft);
        AvatarRenderState s = Lobby.standing(skin, now);
        s.bodyRot = 180 - 15;
        if (whole != null && (whole.loop || age() < whole.length)) {
            ((Emotes.Holder) s).piclient$look(new Emotes.Look(whole.emote.pose(age() * 20), 1));
        }
        AvatarRenderState all = Lobby.standing(skin, now);
        ((Emotes.Holder) all).piclient$cast(List.of(new Lobby.Actor(s, Lobby.under(new AvatarRenderState(), s), 0, -0.2f, 0, 0.9f)));
        g.players(all, (y2 - y1) / 2.9f, x1, y1, x2, y2);
    }

    // Drawing

    private int panelW() {
        return Math.min(width - 8, 320);
    }

    private int panelH() {
        return Math.min(height - 8, 210);
    }

    private int left() {
        return (width - panelW()) / 2 + 8;
    }

    private int top() {
        return (height - panelH()) / 2;
    }

    private int wide() { // of the left side
        return (panelW() - 16) * 62 / 100;
    }

    private List<Button> buttons() {
        List<Button> list = new ArrayList<>();
        int x = left();
        int w = wide();
        int y = top() + 35;
        list.add(new Button(x, y, w, ROW, choosing ? "Choose it in the other window" : "Choose a .piemote file", false, "Or drag it onto this window", () -> choose(false)));
        y += 59;
        int half = soundFile == null ? w : w - 54;
        list.add(new Button(x, y, half, ROW, "Choose a sound", false, "Any sound or video file, as long as you like", () -> choose(true)));
        if (soundFile != null) {
            list.add(new Button(x + w - 50, y, 50, ROW, "No sound", false, "Without a sound", this::noSound));
        }
        int bottom = top() + panelH() - 36;
        int guide = 92;
        int third = (panelW() - 16 - 3 * GAP - guide) / 3;
        int next = x + guide + GAP;
        list.add(new Button(x, bottom, guide, ROW, "How to make one", false, "Opens the guide in your browser", () -> ConfirmLinkScreen.confirmLinkNow(this, GUIDE)));
        list.add(new Button(next, bottom, third, ROW, "Example", false, "Puts a file to start from into the folder my-emotes", this::example));
        list.add(new Button(next + third + GAP, bottom, third, ROW, "Back", false, "", () -> Compat.setScreen(minecraft, new EmoteScreen())));
        boolean ready = whole != null && !reading && !saving;
        list.add(new Button(next + 2 * (third + GAP), bottom, third, ROW, "Add", ready, ready ? "Puts it into your emotes" : "Choose a file first", this::add));
        return list;
    }

    /** In two lines if it has to be. */
    private void about(Canvas g, String text, int y, int color) {
        String first = font.plainSubstrByWidth(text, wide());
        if (first.length() < text.length() && first.lastIndexOf(' ') > 0) {
            first = first.substring(0, first.lastIndexOf(' '));
        }
        g.text(font, first, left(), y, color, false);
        g.text(font, font.plainSubstrByWidth(text.substring(first.length()).strip(), wide()), left(), y + 10, color, false);
    }

    @Override
    protected void draw(Canvas g, int mx, int my) {
        Theme theme = Settings.theme;
        if (minecraft.level == null) {
            g.fill(0, 0, width, height, 0x70000000);
        }
        int x = left();
        int bottom = top() + panelH();
        g.fill(x - 8, top(), x - 8 + panelW(), bottom, theme.panel());
        g.outline(x - 8, top(), panelW(), panelH(), theme.border());
        g.text(font, "Add emote", x, top() + 7, theme.accent(), false);
        g.text(font, "1. The moves", x, top() + 24, theme.text(), false);
        g.text(font, "2. A sound, if you like", x, top() + 83, theme.text(), false);
        String help = told;
        for (Button b : buttons()) {
            boolean hover = b.has(mx, my);
            b.draw(g, font, hover);
            help = hover && !b.about().isEmpty() ? b.about() : help;
        }
        if (file != null) {
            about(g, emote == null ? problem : emote.name + (emote.author.isEmpty() ? "" : " by " + emote.author) + ", " + seconds(emote.length)
                    + (emote.loop ? ", again and again" : ", once"), top() + 57, emote == null ? RED : theme.quietText());
        }
        if (soundFile != null) {
            about(g, soundWrong || reading ? soundAbout : soundFile.getFileName() + ", " + soundAbout, top() + 116, soundWrong ? RED : theme.quietText());
        }
        preview(g, x + wide() + 8, top() + 22, x + panelW() - 16, bottom - 42);
        g.text(font, font.plainSubstrByWidth(help, panelW() - 16), x, bottom - 13, theme.quietText(), false);
        if (TEST && ticks >= 5 && !listed) {
            listed = true;
            buttons().forEach(b -> LOG.info("Add emote button: {} {} {}", b.label(), b.x() + b.w() / 2, b.y() + b.h() / 2));
        }
    }

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean doubleClick) {
        for (Button b : buttons()) {
            if (event.button() == InputConstants.MOUSE_BUTTON_LEFT && b.has(event.x(), event.y())) {
                b.click().run();
                return true;
            }
        }
        return super.mouseClicked(event, doubleClick);
    }

    @Override
    public boolean keyPressed(KeyEvent event) {
        if (event.key() == Settings.emoteKey) {
            onClose();
            return true;
        }
        return super.keyPressed(event);
    }
}
