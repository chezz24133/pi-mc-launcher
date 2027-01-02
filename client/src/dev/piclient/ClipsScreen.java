package dev.piclient;

import com.mojang.blaze3d.platform.InputConstants;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.FileTime;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.stream.Stream;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.client.input.MouseButtonEvent;

/** Your clips and screenshots, the newest first, to show them to your party or to anyone by a link that ends after a day. */
final class ClipsScreen extends BaseScreen {
    private static final int ROW = 18;
    private static final int GAP = 4;
    private static final int MOST = 60;
    private final Screen back;
    private final List<Path> files = new ArrayList<>();
    private int scroll;
    private Path sure; // the one that the next click deletes

    ClipsScreen(Screen back) {
        super("Clips");
        this.back = back;
    }

    @Override
    protected void init() {
        load();
    }

    private void load() {
        record Found(Path file, FileTime time) {}
        List<Found> found = new ArrayList<>();
        for (Path folder : List.of(Clips.folder(minecraft), minecraft.gameDirectory.toPath().resolve("screenshots"))) {
            try (Stream<Path> all = Files.list(folder)) {
                for (Path file : all.filter(f -> f.toString().endsWith(clip(folder) ? ".webm" : ".png")).toList()) {
                    found.add(new Found(file, Files.getLastModifiedTime(file)));
                }
            } catch (IOException e) {
                // there are none yet
            }
        }
        files.clear();
        found.stream().sorted(Comparator.comparing(Found::time).reversed()).limit(MOST).forEach(f -> files.add(f.file));
    }

    private static boolean clip(Path file) {
        return file.endsWith("clips") || file.toString().endsWith(".webm");
    }

    private int panelW() {
        return Math.min(width - 8, 360);
    }

    private int rows() {
        return Math.clamp((height - 76) / (ROW + 2), 1, 9);
    }

    private int panelH() {
        return rows() * (ROW + 2) + 62;
    }

    private int left() {
        return (width - panelW()) / 2 + 8;
    }

    private int top() {
        return (height - panelH()) / 2;
    }

    private static String problem() {
        return !Friends.connected() ? "Turn on Friends to share" : !Clips.possible ? "The friends server is too old for that" : "";
    }

    private void share(Path file, boolean party) {
        String why = party ? Gifts.problem() : "";
        why = why.isEmpty() ? problem() : why;
        if (!why.isEmpty()) {
            Friends.notice(why);
            return;
        }
        Friends.notice("Sending it…");
        Gifts.file(minecraft, file, clip(file), party);
    }

    private List<Button> buttons() {
        List<Button> list = new ArrayList<>();
        int right = left() + panelW() - 16;
        list.add(new Button(right - 104, top() + 4, 104, 14, "Replay", true, null, 0, Feature.REPLAY.on(),
                Clips.canRecord() ? "Keeps the last 30 seconds in memory, so the key can save them" : "Needs a start with PiMC Launcher 1.31 or newer", () -> {
            Feature.REPLAY.set(!Feature.REPLAY.on());
            Settings.save();
        }));
        for (int i = 0; i < Math.min(rows(), files.size() - scroll); i++) {
            Path file = files.get(i + scroll);
            String name = file.getFileName().toString();
            int y = top() + 24 + i * (ROW + 2);
            int x = right;
            x -= 34;
            list.add(new Button(x, y, 34, ROW, "Open", false, "In the program you use for that", () -> Compat.openFolder(file)));
            if (clip(file)) {
                x -= 44 + 2;
                list.add(new Button(x, y, 44, ROW, file.equals(sure) ? "Sure?" : "Delete", file.equals(sure), "Deletes the file for good", () -> delete(file)));
            }
            boolean linked = !Clips.address(name).isEmpty();
            x -= 52 + 2;
            list.add(new Button(x, y, 52, ROW, linked ? "End link" : "Link", linked, linked ? "Nobody can open " + Clips.address(name) + " after that"
                    : "Copies an address that works for a day. Whoever has it sees this and your name", () -> {
                if (linked) {
                    Clips.unlink(name);
                } else {
                    share(file, false);
                }
            }));
            x -= 38 + 2;
            list.add(new Button(x, y, 38, ROW, "Party", false, "Shows it to your party", () -> share(file, true)));
        }
        return list;
    }

    private void delete(Path file) {
        if (!file.equals(sure)) {
            sure = file;
            return;
        }
        sure = null;
        Clips.unlink(file.getFileName().toString());
        try {
            Files.deleteIfExists(file);
        } catch (IOException e) {
            Friends.notice("It could not be deleted");
        }
        load();
    }

    /** "Clip 12-28 19:04" out of its name. */
    private static String title(Path file) {
        String name = file.getFileName().toString();
        String plain = name.substring(0, name.lastIndexOf('.'));
        String kind = clip(file) ? "Clip" : "Picture";
        return plain.matches("(clip-)?\\d{4}-\\d\\d-\\d\\d_\\d\\d\\.\\d\\d\\.\\d\\d.*")
                ? kind + "  " + plain.replace("clip-", "").substring(5, 16).replace('_', ' ').replace('.', ':') : kind + "  " + plain;
    }

    @Override
    protected void draw(Canvas g, int mx, int my) {
        Theme theme = Settings.theme;
        if (minecraft.level == null) {
            g.fill(0, 0, width, height, 0x70000000);
        }
        int x = left();
        scroll = Math.clamp(scroll, 0, Math.max(0, files.size() - rows()));
        g.fill(x - 8, top(), x - 8 + panelW(), top() + panelH(), theme.panel());
        g.outline(x - 8, top(), panelW(), panelH(), theme.border());
        g.text(font, "Clips and pictures", x, top() + 7, theme.accent(), false);
        String key = Compat.key(Settings.clipKey).getDisplayName().getString();
        String about = !Clips.canRecord() ? "" : Feature.REPLAY.on() ? "In a world, " + key + " saves the last 30 seconds. Clips have no sound"
                : "Turn on Replay, then " + key + " saves the last 30 seconds";
        int used = panelW() - 16;
        for (Button b : buttons()) {
            boolean hover = b.has(mx, my);
            b.draw(g, font, hover);
            about = hover ? b.about() : about;
            used = b.y() > top() + 20 ? Math.min(used, b.x() - x - 4) : used;
        }
        if (files.isEmpty()) {
            g.text(font, "Nothing here yet", x, top() + 30, theme.quietText(), false);
        }
        for (int i = 0; i < Math.min(rows(), files.size() - scroll); i++) {
            g.text(font, font.plainSubstrByWidth(title(files.get(i + scroll)), used), x, top() + 29 + i * (ROW + 2), theme.text(), false);
        }
        String notice = Friends.notice();
        g.text(font, font.plainSubstrByWidth(notice.isEmpty() ? about : notice, panelW() - 16), x, top() + panelH() - 13,
                notice.isEmpty() ? theme.quietText() : theme.accent(), false);
    }

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean doubleClick) {
        if (event.button() == InputConstants.MOUSE_BUTTON_LEFT) {
            for (Button b : buttons()) {
                if (b.has(event.x(), event.y())) {
                    b.click().run();
                    return true;
                }
            }
            sure = null;
        }
        return super.mouseClicked(event, doubleClick);
    }

    @Override
    public boolean mouseScrolled(double mx, double my, double dx, double dy) {
        scroll -= (int) Math.signum(dy);
        return true;
    }

    @Override
    public boolean keyPressed(KeyEvent event) {
        if (event.key() == Settings.clipKey) {
            onClose();
            return true;
        }
        return super.keyPressed(event);
    }

    @Override
    public void onClose() {
        Compat.setScreen(minecraft, back);
    }
}
