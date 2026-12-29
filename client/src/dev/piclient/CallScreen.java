package dev.piclient;

import com.mojang.blaze3d.platform.InputConstants;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.client.input.MouseButtonEvent;

/** Who you talk to, what you let them see, and the camera and screens in the world. */
public final class CallScreen extends BaseScreen {
    private static final int ROW = 18;
    private static final int GAP = 4;
    private int scroll;

    private record Person(String text, boolean quiet, List<Button> buttons) {}

    public CallScreen() {
        super("Call");
    }

    private int panelW() {
        return Math.min(width - 8, 320);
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

    private int inner() {
        return panelW() - 16;
    }

    private int visibleRows() {
        return Math.max(1, (panelH() - 22 - 88) / (ROW + 2));
    }

    private Button action(int right, int y, String label, boolean lit, String about, Runnable click) {
        int w = font.width(label) + 12;
        return new Button(right - w, y, w, ROW, label, lit, about, click);
    }

    /** Callers first, then who is in the call, then friends you could call. */
    private List<Person> people() {
        List<Person> list = new ArrayList<>();
        int right = left() + inner();
        Call.CALLERS.forEach((id, name) -> {
            int y = rowY(list.size());
            Button no = action(right, y, "No", false, "", () -> Call.reject(id));
            Button yes = action(no.x() - 2, y, "Answer", true, "They hear you right away. They see nothing until you choose it", () -> Call.answer(id));
            list.add(new Person(name + " is calling", false, List.of(no, yes)));
        });
        for (Call.Member m : Call.members()) {
            String shows = m.shows.isEmpty() ? "" : Call.Show.title(m.shows);
            list.add(new Person((m.id.equals(Friends.me) ? "You" : m.name) + (shows.isEmpty() ? "" : "  shows: " + shows.toLowerCase())
                    + (m.mic ? "" : "  muted"), false, List.of()));
        }
        Call.ringing().forEach(m -> list.add(new Person(m.name + "  ringing…", true, List.of())));
        List<Friends.Person> known = new ArrayList<>(Friends.state.friends);
        Friends.state.party.stream().filter(p -> known.stream().noneMatch(k -> k.id.equals(p.id)) && !p.id.equals(Friends.me)).forEach(known::add);
        for (Friends.Person p : known) {
            boolean busy = Call.CALLERS.containsKey(p.id) || Call.members().stream().anyMatch(m -> m.id.equals(p.id))
                    || Call.ringing().stream().anyMatch(m -> m.id.equals(p.id));
            if (!busy && (p.status.equals("game") || p.status.equals("hosting"))) {
                list.add(new Person(p.name, true, List.of(action(right, rowY(list.size()), Call.active() ? "Add" : "Call", false,
                        "Rings in their game. Voice first, pictures only if you want", () -> Friends.send("call", "id", p.id)))));
            }
        }
        return list;
    }

    private int rowY(int index) {
        return top() + 22 + (index - scroll) * (ROW + 2);
    }

    private boolean shows(int index) {
        return index >= scroll && index < scroll + visibleRows();
    }

    private List<Button> controls() {
        List<Button> list = new ArrayList<>();
        int x = left();
        int w = inner();
        int y = top() + panelH() - 86;
        int four = (w - 3 * GAP) / 4;
        if (Call.active()) {
            list.add(new Button(x + w - 60, top() + 4, 60, 14, "Hang up", false, "", Call::hangUp));
            int i = 0;
            for (Call.Show s : Call.Show.values()) {
                String about = switch (s) {
                    case NOTHING -> "The others only hear you";
                    case WEBCAM -> Webcam.POSSIBLE ? "The others see you through your webcam" : "Webcams need Minecraft 26.3 or newer";
                    case GAME -> "The others see your game, without your chat and menus";
                    case WORLD -> "The others see what the camera below films";
                };
                list.add(new Button(x + i++ * (four + GAP), y, four, ROW, s.title, Call.show == s, about, () -> choose(s)));
            }
            list.add(new Button(x, y + 22, w, ROW, "Microphone", true, null, 0, Call.mic, "Off: it is closed, not only quiet. Use headphones against echo",
                    () -> Call.mic(!Call.mic)));
        }
        if (minecraft.player != null) {
            int third = (w - 2 * GAP) / 3;
            list.add(new Button(x, y + 44, third, ROW, Props.camera(minecraft) == null ? "Put camera" : "Move camera", false,
                    "Here, and it films what you see right now", () -> {
                Props.putCamera(minecraft);
                onClose();
            }));
            list.add(new Button(x + third + GAP, y + 44, third, ROW, "Put screen", false, "Where you look. Shows the others in the call", () -> {
                Props.putScreen(minecraft);
                onClose();
            }));
            list.add(new Button(x + 2 * (third + GAP), y + 44, third, ROW, "Remove both", false, "Takes away the camera and all " + Props.screens() + " screens", () -> {
                if (Call.show == Call.Show.WORLD) {
                    Call.show(Call.Show.NOTHING);
                }
                Props.clear();
            }));
        }
        return list;
    }

    private void choose(Call.Show s) {
        if (s == Call.Show.WEBCAM && !Webcam.POSSIBLE) {
            return;
        }
        if (s == Call.Show.WORLD && minecraft.player != null && Props.camera(minecraft) == null) {
            Props.putCamera(minecraft);
        }
        Call.show(s);
    }

    private List<Button> buttons() {
        List<Button> all = new ArrayList<>();
        if (!Feature.FRIENDS.on()) {
            all.add(new Button(left() + inner() / 2 - 60, top() + panelH() - 44, 120, ROW, "Open Friends", true, "Calls need Friends",
                    () -> Compat.setScreen(minecraft, new FriendsScreen())));
            return all;
        }
        List<Person> people = people();
        for (int i = 0; i < people.size(); i++) {
            if (shows(i)) {
                all.addAll(people.get(i).buttons);
            }
        }
        all.addAll(controls());
        return all;
    }

    @Override
    protected void draw(Canvas g, int mx, int my) {
        Theme theme = Settings.theme;
        if (minecraft.level == null) {
            g.fill(0, 0, width, height, 0xFF000000 | theme.button());
        }
        int x = left();
        int bottom = top() + panelH();
        g.fill(x - 8, top(), x - 8 + panelW(), bottom, theme.panel());
        g.outline(x - 8, top(), panelW(), panelH(), theme.border());
        g.text(font, "Call", x, top() + 7, theme.accent(), false);
        String about = "";
        List<Person> people = Feature.FRIENDS.on() ? people() : List.of();
        scroll = Math.clamp(scroll, 0, Math.max(0, people.size() - visibleRows()));
        for (Button b : buttons()) {
            boolean hover = b.has(mx, my);
            b.draw(g, font, hover);
            about = hover ? b.about() : about;
        }
        if (people.isEmpty()) {
            String none = !Feature.FRIENDS.on() ? "Turn on Friends to call someone" : !Friends.connected() ? Friends.status : "No friends are in the game right now";
            g.text(font, none, x, top() + 28, theme.quietText(), false);
        }
        for (int i = 0; i < people.size(); i++) {
            if (shows(i)) {
                Person p = people.get(i);
                int used = p.buttons.stream().mapToInt(b -> b.w() + 4).sum();
                g.text(font, font.plainSubstrByWidth(p.text, inner() - used), x, rowY(i) + 5, p.quiet ? theme.quietText() : theme.text(), false);
            }
        }
        String notice = Friends.notice();
        g.text(font, font.plainSubstrByWidth(notice.isEmpty() ? about : notice, inner()), x, bottom - 13, notice.isEmpty() ? theme.quietText() : theme.accent(), false);
    }

    @Override
    public boolean mouseScrolled(double mx, double my, double dx, double dy) {
        scroll -= (int) Math.signum(dy); // kept in range while drawing
        return true;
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
        }
        return super.mouseClicked(event, doubleClick);
    }

    @Override
    public boolean keyPressed(KeyEvent event) {
        if (event.key() == Settings.callKey) {
            onClose();
            return true;
        }
        return super.keyPressed(event);
    }
}
