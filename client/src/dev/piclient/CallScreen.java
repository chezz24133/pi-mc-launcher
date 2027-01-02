package dev.piclient;

import com.mojang.blaze3d.platform.InputConstants;
import java.net.URI;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.client.input.CharacterEvent;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.client.input.MouseButtonEvent;

/** Who you talk to, what you let them see, the video on the screens, and the camera and screens in the world. */
public final class CallScreen extends BaseScreen {
    private static final int ROW = 18;
    private static final int GAP = 4;
    private static final int LONGEST = 2000;
    private static String address = ""; // only kept until the game closes, it could hold a secret
    private int scroll;
    private boolean typing;

    private record Person(String text, boolean quiet, List<Button> buttons) {}

    public CallScreen() {
        super("Call");
    }

    private int panelW() {
        return Math.min(width - 8, 320);
    }

    private int panelH() {
        return Math.min(height - 8, 248);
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
        return Math.max(1, (panelH() - 22 - 110) / (ROW + 2));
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
            if (!busy && !p.status.equals("offline")) {
                list.add(new Person(p.name, true, List.of(action(right, rowY(list.size()), Call.active() ? "Add" : "Call", false,
                        "Rings in their game or launcher. Voice first, pictures only if you want", () -> Friends.send("call", "id", p.id)))));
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
        int y = top() + panelH() - 108;
        int fifth = (w - 4 * GAP) / 5;
        list.add(new Button(x + w - (Call.active() ? 172 : 52), top() + 4, 52, 14, "Stream", Broadcast.obs() || Broadcast.webcam(),
                "Your camera or game for OBS" + (Broadcast.webcamPossible() ? ", or as a webcam" : ""), () -> Compat.setScreen(minecraft, new StreamScreen(this))));
        if (Call.active()) {
            list.add(new Button(x + w - 60, top() + 4, 60, 14, Call.party() ? "Leave" : "Hang up", false, "", Call::hangUp));
            list.add(new Button(x + w - 116, top() + 4, 52, 14, "My face", false, "How your face moves while you talk",
                    () -> Compat.setScreen(minecraft, new FaceScreen(this))));
            int i = 0;
            for (Call.Show s : Call.Show.values()) {
                String about = switch (s) {
                    case NOTHING -> "The others only hear you";
                    case WEBCAM -> Webcam.POSSIBLE ? "The others see you through your webcam" : "Webcams need Minecraft 26.3 or newer";
                    case GAME -> "The others see your game, without your chat and menus";
                    case WORLD -> "The others see what the camera below films";
                    case VIDEO -> Video.on() && Video.owner().isEmpty() ? "The others see and hear the video below" : "Play a video below first";
                };
                list.add(new Button(x + i++ * (fifth + GAP), y, fifth, ROW, s.title, Call.show == s, about, () -> choose(s)));
            }
            list.add(new Button(x, y + 22, w, ROW, "Microphone", true, null, 0, Call.mic, "Off closes it. Use headphones against echo",
                    () -> Call.mic(!Call.mic)));
        }
        if (minecraft.player != null) {
            list.add(new Button(x + w - 50, y + 44, 50, ROW, Video.on() ? "Stop" : offered() != null ? "Watch" : "Play", Video.on(),
                    offered() != null ? "The video that " + Shared.name(offered().from) + " shows, from " + site(offered().video.url)
                            + (Shared.strange(offered().video.url) ? ". That site sees your internet address" : "")
                            : "YouTube, a video, live stream or radio, on your screens", this::playOrStop));
            if (!Queue.waiting().isEmpty()) {
                list.add(new Button(x + w - 50 - GAP - 40, y + 44, 40, ROW, "Skip", false, "Next: " + Queue.waiting().getFirst().name(), () -> {
                    Video.stop();
                    Queue.next();
                }));
            }
            int third = (w - 2 * GAP) / 3;
            list.add(new Button(x, y + 66, third, ROW, Props.camera(minecraft) == null ? "Put camera" : "Move camera", false,
                    "Here, and it films what you see right now", () -> {
                Props.putCamera(minecraft);
                onClose();
            }));
            list.add(new Button(x + third + GAP, y + 66, third, ROW, "Put screen", false, "Where you look. Shows your video, or the others in the call", () -> {
                Props.putScreen(minecraft);
                onClose();
            }));
            list.add(new Button(x + 2 * (third + GAP), y + 66, third, ROW, "Remove both", false, "Takes away the camera and all " + Props.screens() + " screens", () -> {
                Queue.clear();
                if (Video.owner().isEmpty()) {
                    Video.stop();
                }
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
        if (s == Call.Show.VIDEO && !(Video.on() && Video.owner().isEmpty())) {
            return;
        }
        Call.show(s);
    }

    private void playOrStop() {
        if (Video.on()) {
            if (!Video.owner().isEmpty()) {
                Shared.leave(Video.owner(), Video.number());
            }
            Queue.clear();
            Video.stop();
        } else if (!Video.possible()) {
            PiClient.flash("Start the game with PiMC Launcher 1.13 or newer to play videos", 5);
            Video.status = "Needs PiMC Launcher 1.13 or newer";
        } else if (offered() != null) {
            Shared.accept(offered());
        } else if (!address.isBlank()) {
            Video.start(address);
            setTyping(false);
            if (Props.screens() == 0) {
                Props.putScreen(minecraft);
            }
        }
    }

    private String hint() {
        if (!Queue.waiting().isEmpty()) {
            return Queue.waiting().size() + " waiting. Next: " + Queue.waiting().getFirst().name();
        }
        Shared.Player p = offered();
        return p == null ? "Paste a YouTube, video or stream address"
                : Shared.name(p.from) + "'s video is on " + site(p.video.url) + (Shared.strange(p.video.url) ? ", which sees your address" : "");
    }

    /** What someone else shows here, while you don't want to play something yourself. */
    private Shared.Player offered() {
        return address.isBlank() ? Shared.offer(minecraft) : null;
    }

    private static String site(String address) {
        try {
            String host = URI.create(address).getHost();
            return host == null ? "the web" : host;
        } catch (IllegalArgumentException e) {
            return "the web";
        }
    }

    private void setTyping(boolean on) {
        if (typing != on) {
            typing = on;
            Compat.setTyping(minecraft, this, on);
        }
    }

    private int boxY() {
        return top() + panelH() - 108 + 44;
    }

    private int boxW() {
        return inner() - 50 - GAP - (Queue.waiting().isEmpty() ? 0 : 40 + GAP);
    }

    private void drawBox(Canvas g, Theme theme) {
        int x = left();
        g.fill(x, boxY(), x + boxW(), boxY() + ROW, theme.button());
        g.outline(x, boxY(), boxW(), ROW, typing ? theme.accent() : theme.border());
        boolean blank = address.isEmpty() && !typing;
        String shown = address + (typing && System.currentTimeMillis() / 500 % 2 == 0 ? "_" : "");
        while (font.width(shown) > boxW() - 10) {
            shown = shown.substring(shown.offsetByCodePoints(0, 1)); // the end is what you are typing
        }
        g.text(font, blank ? font.plainSubstrByWidth(hint(), boxW() - 10) : shown, x + 5, boxY() + 5, blank ? theme.quietText() : theme.text(), false);
    }

    private List<Button> buttons() {
        List<Button> all = new ArrayList<>();
        if (!Feature.FRIENDS.on()) {
            all.add(new Button(left() + inner() / 2 - 60, top() + 44, 120, ROW, "Open Friends", true, "Calls need Friends",
                    () -> Compat.setScreen(minecraft, new FriendsScreen())));
            all.addAll(controls());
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
            g.fill(0, 0, width, height, 0x70000000);
        }
        int x = left();
        int bottom = top() + panelH();
        g.fill(x - 8, top(), x - 8 + panelW(), bottom, theme.panel());
        g.outline(x - 8, top(), panelW(), panelH(), theme.border());
        g.text(font, "Call", x, top() + 7, theme.accent(), false);
        g.text(font, font.plainSubstrByWidth(Call.safety(), inner() - 40), x + font.width("Call") + 8, top() + 7, theme.quietText(), false);
        String about = "";
        List<Person> people = Feature.FRIENDS.on() ? people() : List.of();
        scroll = Math.clamp(scroll, 0, Math.max(0, people.size() - visibleRows()));
        for (Button b : buttons()) {
            boolean hover = b.has(mx, my);
            b.draw(g, font, hover);
            about = hover ? b.about() : about;
        }
        if (minecraft.player != null) {
            drawBox(g, theme);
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
        about = about.isEmpty() ? Video.status : about;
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
            setTyping(minecraft.player != null && event.x() >= left() && event.x() < left() + boxW() && event.y() >= boxY() && event.y() < boxY() + ROW);
        }
        return super.mouseClicked(event, doubleClick);
    }

    @Override
    public boolean keyPressed(KeyEvent event) {
        int key = event.key();
        if (typing && key != InputConstants.KEY_ESCAPE) {
            if (key == InputConstants.KEY_RETURN || key == InputConstants.KEY_NUMPADENTER) {
                if (Video.on()) {
                    playOrStop();
                }
                playOrStop();
            } else if (key == InputConstants.KEY_BACKSPACE && !address.isEmpty()) {
                address = event.hasControlDown() ? "" : address.substring(0, address.offsetByCodePoints(address.length(), -1));
            } else if (event.isPaste()) {
                address = ""; // a pasted address is a whole one
                minecraft.keyboardHandler.getClipboard().strip().codePoints().filter(c -> c > ' ' && c != 127).forEach(c -> type(Character.toString(c)));
            }
            return true;
        }
        if (event.key() == Settings.callKey) {
            onClose();
            return true;
        }
        return super.keyPressed(event);
    }

    private void type(String letter) {
        if (address.length() + letter.length() <= LONGEST) {
            address += letter;
        }
    }

    @Override
    public boolean charTyped(CharacterEvent event) {
        if (!typing) {
            return super.charTyped(event);
        }
        if (event.isAllowedChatCharacter()) {
            type(event.codepointAsString());
        }
        return true;
    }

    @Override
    public void removed() {
        setTyping(false);
        super.removed();
    }
}
