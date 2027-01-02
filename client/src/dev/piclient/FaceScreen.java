package dev.piclient;

import com.mojang.blaze3d.platform.InputConstants;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.input.MouseButtonEvent;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.client.Minecraft;
import net.minecraft.client.resources.DefaultPlayerSkin;
import net.minecraft.world.entity.player.PlayerSkin;
import net.minecraft.world.item.component.ResolvableProfile;

/** Paint over your face where eyes, brows and mouth are, and see how they move. */
public final class FaceScreen extends BaseScreen {
    private static final int ROW = 16;
    private static final int GAP = 4;
    private static final int CELL = 13;
    private static final int GRID = CELL * Face.SIZE;
    private static final String[] TOOLS = {"Eyes", "Brows", "Mouth", "Erase"};
    private static final char[] MARKS = {Face.EYE, Face.BROW, Face.MOUTH, Face.NONE};
    private static final int[] SHOWN = {0xFF4AA8FF, 0xFF6FE07A, 0xFFFF6A6A};
    private static final String[] BROWS = {"Brows: still", "Brows: usual", "Brows: lively"};
    private static final String[] BLINKS = {"Blinking: never", "Blinking: usual", "Blinking: often"};
    private static final String[] MOUTHS = {"Mouth: small", "Mouth: usual", "Mouth: big"};
    private static final int[] COLORS = {0xF5D3B5, 0xD9A27E, 0xA8704B, 0x6E4630, 0x2B1B14, 0x111111, 0xF2E6C8, 0xB5472B, 0x7A1E24, 0x5C5C66};

    private final Screen back;
    private final UUID me = Emotes.me();
    private Face face; // null until the skin is there
    private boolean own; // it was changed, or made before
    private int tool;
    private boolean talks = true;
    private boolean painting;
    private boolean sliding;
    private Face.Mood mood = new Face.Mood(7);

    public FaceScreen(Screen back) {
        super("Face");
        this.back = back;
        face = Face.read(Settings.face);
        own = face != null;
    }

    private PlayerSkin skin() {
        return skin(minecraft);
    }

    /** Yours. */
    static PlayerSkin skin(Minecraft minecraft) {
        UUID me = Emotes.me();
        if (minecraft.player != null) {
            return minecraft.player.getSkin();
        }
        try {
            return minecraft.playerSkinRenderCache().lookup(ResolvableProfile.createResolved(minecraft.getGameProfile())).getNow(java.util.Optional.empty())
                    .map(info -> info.playerSkin()).orElseGet(() -> DefaultPlayerSkin.get(me));
        } catch (RuntimeException e) {
            return DefaultPlayerSkin.get(me);
        }
    }

    private int panelW() {
        return Math.min(width - 8, 316);
    }

    private int panelH() {
        return Math.min(height - 8, 226);
    }

    private int left() {
        return (width - panelW()) / 2 + 8;
    }

    private int top() {
        return (height - panelH()) / 2;
    }

    private int gridY() {
        return top() + 24;
    }

    private int color() {
        return tool == 0 ? face.lid : tool == 1 ? face.brow : face.mouth;
    }

    private void color(int color) {
        switch (tool) {
            case 0 -> face.lid = color;
            case 1 -> face.brow = color;
            case 2 -> face.mouth = color;
            default -> {
                return;
            }
        }
        own = true;
    }

    private List<Button> buttons() {
        List<Button> list = new ArrayList<>();
        int x = left();
        int w = panelW() - 16;
        int bottom = top() + panelH();
        list.add(new Button(x + w - 44, top() + 4, 44, 14, "Done", true, "Saves it. Everyone in your party and your calls sees it", this::onClose));
        if (face == null) {
            return list;
        }
        for (int i = 0; i < Settings.FACES.length; i++) {
            boolean free = Settings.FACES[i].isEmpty();
            int at = i;
            list.add(new Button(slotX(i), top() + 4, 14, 14, free ? "+" : String.valueOf(i + 1), !free && Settings.FACES[i].equals(face.text()),
                    free ? "Keeps this face here" : "Wear this face. Right click to forget it", () -> keepOrWear(at)));
        }
        int toolW = (GRID - 2) / 2;
        for (int i = 0; i < TOOLS.length; i++) {
            int to = i;
            String about = i == 3 ? "Paint over marks to take them away" : "Mark them on the left with the mouse. Right click a pixel to take its color";
            list.add(new Button(x + i % 2 * (toolW + 2), gridY() + GRID + 6 + i / 2 * (ROW + 2), toolW, ROW, TOOLS[i], i == tool, about, () -> tool = to));
        }
        int rx = x + GRID + 10;
        int half = (w - GRID - 10 - GAP) / 2;
        int y = gridY() + GRID + 6;
        list.add(new Button(rx, y, half, ROW, BROWS[face.brows], false, "How much they move", () -> {
            face.brows = (face.brows + 1) % 3;
            own = true;
        }));
        list.add(new Button(rx + half + GAP, y, half, ROW, BLINKS[face.blinks], false, "", () -> {
            face.blinks = (face.blinks + 1) % 3;
            own = true;
        }));
        list.add(new Button(rx, y + ROW + 2, half, ROW, MOUTHS[face.talk], false, "How far it opens", () -> {
            face.talk = (face.talk + 1) % 3;
            own = true;
        }));
        list.add(new Button(rx + half + GAP, y + ROW + 2, half, ROW, talks ? "Talking" : "Quiet", talks, "Only in this preview", () -> talks = !talks));
        list.add(new Button(x, bottom - 31, GRID, ROW, "Find it for me", !own, "Forgets your changes and looks for the face in your skin", () -> {
            face = null;
            own = false;
        }));
        return list;
    }

    private int slotX(int i) {
        return left() + 104 + i * 16;
    }

    private void keepOrWear(int i) {
        if (Settings.FACES[i].isEmpty()) {
            Settings.FACES[i] = face.text();
        } else {
            face = Face.read(Settings.FACES[i]);
            own = true;
        }
    }

    /** The slider for the height of the brows: x1, y1, x2, y2. */
    private int[] slider() {
        int y = gridY() + GRID + 6 + 2 * (ROW + 2);
        return new int[] {left() + GRID + 10, y, left() + panelW() - 16, y + ROW};
    }

    private boolean onSlider(double mx, double my) {
        int[] s = slider();
        return face != null && mx >= s[0] && mx < s[2] && my >= s[1] && my < s[3];
    }

    private void slide(double mx) {
        int[] s = slider();
        int to = (int) Math.clamp(Math.round((mx - s[0] - 4) / (s[2] - s[0] - 8) * Face.HIGHEST), 0, Face.HIGHEST);
        if (to != face.height) {
            face.height = to;
            own = true;
        }
    }

    /** Colors to choose from, for the lids, brows or mouth. */
    private int swatch(double mx, double my) {
        int x = left() + GRID + 10;
        int y = top() + panelH() - 29;
        for (int i = 0; i < COLORS.length; i++) {
            if (mx >= x + i * 14 && mx < x + i * 14 + 12 && my >= y && my < y + 12) {
                return i;
            }
        }
        return -1;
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
        g.text(font, "Your face in calls", x, top() + 7, theme.accent(), false);
        PlayerSkin skin = skin();
        int[][] pixels = Faces.pixels(skin);
        if (face == null && pixels != null) {
            face = Faces.found(skin, pixels).copy();
        }
        String about = "";
        for (Button b : buttons()) {
            boolean hover = b.has(mx, my);
            b.draw(g, font, hover);
            about = hover ? b.about() : about;
        }
        if (face == null || pixels == null) {
            g.text(font, "This skin has another size, so its face can't move", x, gridY() + 4, theme.quietText(), false);
            return;
        }
        int[] seen = Faces.seen(pixels);
        for (int i = 0; i < 64; i++) {
            int cx = x + i % 8 * CELL;
            int cy = gridY() + i / 8 * CELL;
            g.fill(cx, cy, cx + CELL, cy + CELL, 0xFF000000 | seen[i]);
            for (int t = 0; t < 3; t++) {
                if (face.marks[i] == MARKS[t]) {
                    g.outline(cx + 1, cy + 1, CELL - 2, CELL - 2, 0xFF000000);
                    g.outline(cx + 2, cy + 2, CELL - 4, CELL - 4, SHOWN[t]);
                    g.outline(cx + 3, cy + 3, CELL - 6, CELL - 6, SHOWN[t]);
                }
            }
        }
        if (pixel(mx, my) >= 0) {
            int i = pixel(mx, my);
            g.outline(x + i % 8 * CELL, gridY() + i / 8 * CELL, CELL, CELL, 0xFFFFFFFF);
            about = tool == 3 ? "Takes the mark away" : "Left: mark, " + TOOLS[tool].toLowerCase() + ". Right: take this color";
        }
        int rx = x + GRID + 10;
        int right = x + panelW() - 16;
        g.fill(rx, gridY(), right, gridY() + GRID, 0xFF000000 | theme.button());
        preview(g, skin, pixels, rx, gridY(), right, gridY() + GRID, mx, my);
        int[] s = slider();
        boolean slides = sliding || onSlider(mx, my);
        g.fill(s[0], s[1], s[2], s[3], slides ? theme.hover() : theme.button());
        int knob = s[0] + 4 + (s[2] - s[0] - 8) * face.height / Face.HIGHEST;
        g.fill(s[0], s[1], knob, s[3], theme.selected());
        g.fill(knob - 2, s[1], knob + 2, s[3], 0xFFFFFFFF);
        String high = "Brow height: " + (face.height == Face.USUAL ? "usual" : String.format(java.util.Locale.ROOT, "%+.2f", (face.height - Face.USUAL) / 4f));
        g.text(font, high, (s[0] + s[2] - font.width(high)) / 2, s[1] + 4, theme.text(), false);
        about = slides ? "Drag it: to the right they go up, away from the eyes" : about;
        if (tool < 3) {
            int sy = bottom - 29;
            for (int i = 0; i < COLORS.length; i++) {
                g.fill(rx + i * 14, sy, rx + i * 14 + 12, sy + 12, 0xFF000000 | COLORS[i]);
            }
            g.fill(right - 14, sy - 1, right, sy + 13, theme.text());
            g.fill(right - 13, sy, right - 1, sy + 12, 0xFF000000 | color());
            about = swatch(mx, my) >= 0 ? "Color of the " + (tool == 0 ? "eyelids" : tool == 1 ? "brows" : "mouth") : about;
        }
        g.text(font, font.plainSubstrByWidth(about, panelW() - 16), x, bottom - 12, theme.quietText(), false);
    }

    private void preview(Canvas g, PlayerSkin skin, int[][] pixels, int x1, int y1, int x2, int y2, int mx, int my) {
        double now = System.nanoTime() / 1e9;
        double pause = Math.sin(now * 0.9) > -0.5 ? 1 : 0; // between two sentences
        double loud = Call.active() ? Call.loud(me) : talks ? pause * (0.55 + 0.45 * Math.sin(now * 8.3) * Math.sin(now * 2.1)) : 0;
        double side = Math.atan((mx - (x1 + x2) / 2.0) / 90);
        double up = Math.atan(((y1 + y2) / 2.0 - my) / 90);
        AvatarRenderState s = Lobby.standing(skin, now);
        s.bodyRot = (float) (180 - side * 15);
        s.yRot = (float) (-side * 25);
        s.xRot = (float) (-up * 20);
        ((Emotes.Holder) s).piclient$face(mood.look(face, pixels[0], pixels[1], loud, now));
        AvatarRenderState all = Lobby.standing(skin, now);
        ((Emotes.Holder) all).piclient$cast(List.of(new Lobby.Actor(s, Lobby.under(new AvatarRenderState(), s), 0, -0.68f, 0, 0.9f)));
        g.players(all, (y2 - y1) / 0.85f, x1, y1, x2, y2);
    }

    /** Which pixel of the face the mouse is on, or -1. */
    private int pixel(double mx, double my) {
        int x = (int) Math.floor((mx - left()) / CELL);
        int y = (int) Math.floor((my - gridY()) / CELL);
        return x >= 0 && x < 8 && y >= 0 && y < 8 ? y * 8 + x : -1;
    }

    private void paint(int pixel) {
        if (face.marks[pixel] != MARKS[tool]) {
            face.marks[pixel] = MARKS[tool];
            own = true;
        }
    }

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean doubleClick) {
        boolean left = event.button() == InputConstants.MOUSE_BUTTON_LEFT;
        for (Button b : buttons()) {
            if (left && b.has(event.x(), event.y())) {
                b.click().run();
                return true;
            }
        }
        for (int i = 0; event.button() == InputConstants.MOUSE_BUTTON_RIGHT && i < Settings.FACES.length; i++) {
            if (event.x() >= slotX(i) && event.x() < slotX(i) + 14 && event.y() >= top() + 4 && event.y() < top() + 18) {
                Settings.FACES[i] = "";
                return true;
            }
        }
        if (left && onSlider(event.x(), event.y())) {
            sliding = true;
            slide(event.x());
            return true;
        }
        int pixel = face == null ? -1 : pixel(event.x(), event.y());
        int swatch = face == null || tool == 3 ? -1 : swatch(event.x(), event.y());
        if (left && swatch >= 0) {
            color(COLORS[swatch]);
            return true;
        }
        if (pixel >= 0 && left) {
            painting = true;
            paint(pixel);
            return true;
        }
        int[][] pixels = pixel < 0 ? null : Faces.pixels(skin());
        if (pixels != null && event.button() == InputConstants.MOUSE_BUTTON_RIGHT) {
            color(Faces.seen(pixels)[pixel]);
            return true;
        }
        return super.mouseClicked(event, doubleClick);
    }

    @Override
    public boolean mouseDragged(MouseButtonEvent event, double dx, double dy) {
        if (sliding && face != null) {
            slide(event.x());
            return true;
        }
        int pixel = face == null || !painting ? -1 : pixel(event.x(), event.y());
        if (pixel >= 0) {
            paint(pixel);
            return true;
        }
        return super.mouseDragged(event, dx, dy);
    }

    @Override
    public boolean mouseReleased(MouseButtonEvent event) {
        painting = false;
        sliding = false;
        return super.mouseReleased(event);
    }

    @Override
    public void onClose() {
        Compat.setScreen(minecraft, back);
    }

    @Override
    public void removed() {
        String made = own && face != null ? face.text() : "";
        if (!made.equals(Settings.face)) {
            Settings.face = made;
            Friends.send("face", "face", made);
        }
        super.removed();
    }
}
