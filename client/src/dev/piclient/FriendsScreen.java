package dev.piclient;

import com.mojang.blaze3d.platform.InputConstants;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import net.minecraft.client.Minecraft;
import net.minecraft.client.input.CharacterEvent;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.client.input.MouseButtonEvent;

/** Friends, chat, the party and the worlds you can join. */
public final class FriendsScreen extends BaseScreen {
    private static final int ROW = 18;
    private static final int GAP = 4;
    private static final int LONGEST_TEXT = 256;
    private static final int LONGEST_NAME = 16;
    private static final String[] INTRO = {
        "Add friends, chat, make a party and open your",
        "single-player worlds to others.",
        "",
        "Turning this on connects you to " + Friends.SERVER.replaceFirst("^wss?://", "").replaceFirst("[:/].*", "") + ". It checks",
        "your Minecraft name with Mojang and stores your friends.",
        "It never gets your login. Friends see when you play.",
        "",
        "It also learns who is on the same server as you, so that",
        "Pi Client players there see each other and their emotes.",
        "Calls pass through it. It never keeps sound or pictures.",
    };

    private enum Tab { FRIENDS, CHAT, PARTY, WORLDS }

    private static Tab tab = Tab.FRIENDS;
    private static String chat = "";
    private String draft = "";
    private String more = ""; // the friend whose Remove and Block buttons show
    private int scroll;
    private boolean typing;

    /** One line of the list: text on the left, buttons on the right. */
    private record Row(String text, boolean quiet, List<Action> actions) {}

    private record Action(String label, String about, Runnable click) {}

    public FriendsScreen() {
        super("Friends");
    }

    static boolean showsChat(Minecraft mc, String with) {
        return Compat.screen(mc) instanceof FriendsScreen && tab == Tab.CHAT && chat.equals(with);
    }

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

    private int inner() {
        return panelW() - 16;
    }

    /** Where the list starts, below the tabs and what is above it. */
    private int listY() {
        boolean switches = tab == Tab.FRIENDS || tab == Tab.PARTY || tab == Tab.WORLDS && minecraft.level != null && minecraft.getSingleplayerServer() != null;
        return top() + 48 + (switches ? ROW + 6 : 0);
    }

    private int visibleRows() {
        return Math.max(1, (top() + panelH() - 18 - listY()) / (ROW + 2));
    }

    private static String how(Friends.Person p) {
        return switch (p.status) {
            case "hosting" -> "hosting a world";
            case "game" -> "in the game";
            case "launcher" -> "in the launcher";
            default -> "offline";
        };
    }

    private List<Row> rows() {
        List<Row> rows = new ArrayList<>();
        Friends.State s = Friends.state;
        switch (tab) {
            case FRIENDS -> {
                for (Friends.Person p : s.requests) {
                    rows.add(new Row(p.name + " wants to be friends", false, List.of(order("Accept", "", "accept", p), order("No", "", "decline", p))));
                }
                for (Friends.Person p : s.friends) {
                    rows.add(new Row(p.name + "  " + how(p), !p.online(), friendActions(s, p)));
                }
                for (Friends.Person p : s.sent) {
                    rows.add(new Row("Asked " + p.name, true, List.of(order("Take back", "", "decline", p))));
                }
                for (Friends.Person p : s.blocked) {
                    rows.add(new Row("Blocked: " + p.name, true, List.of(order("Unblock", "", "unblock", p))));
                }
            }
            case PARTY -> {
                for (Friends.Person p : s.invites) {
                    rows.add(new Row(p.name + " invites you", false, List.of(order("Join", "You leave your party for this one", "enter", p),
                            order("No", "", "refuse", p))));
                }
                boolean leader = !s.party.isEmpty() && s.party.getFirst().id.equals(Friends.me);
                for (Friends.Person p : s.party) {
                    boolean self = p.id.equals(Friends.me);
                    boolean talks = s.group != null && s.group.voice.contains(p.id);
                    List<Action> actions = self ? List.of(new Action(talks ? "Leave voice" : "Voice", "Talk to everyone in the party who joins too", () -> {
                        if (talks) {
                            Call.hangUp();
                        } else {
                            Friends.send("voice", "on", true);
                        }
                    }), new Action("Chat", "", () -> openChat(Friends.PARTY)), order("Leave", "", "leave", p))
                            : leader ? List.of(order("Remove", "", "kick", p)) : List.of();
                    rows.add(new Row(p.name + (p == s.party.getFirst() ? "  leader" : self ? "  you" : "  " + how(p)) + (talks ? ", in voice" : "")
                            + (p.song == null ? "" : "  \u266a " + p.song.title), false, actions));
                }
                for (Friends.Party p : s.parties) {
                    rows.add(new Row(p.name + "'s public party  " + p.members + "/" + p.most, false, List.of(new Action("Join",
                            "It takes you to the servers its leader joins", () -> Friends.send("join", "code", p.code)))));
                }
            }
            case WORLDS -> {
                if (Friends.hosting) {
                    for (Friends.Person p : Friends.guests(minecraft)) {
                        UUID id = Friends.uuid(p.id);
                        if (more.equals(p.id)) {
                            List<Action> roles = new ArrayList<>(List.of(new Action("Back", "", () -> more = "")));
                            for (Guests.Role role : Guests.Role.values()) {
                                roles.add(new Action(role.title, role.about, () -> {
                                    Guests.role(minecraft, id, role);
                                    more = "";
                                }));
                            }
                            rows.add(new Row(p.name, false, roles));
                            continue;
                        }
                        List<Action> actions = new ArrayList<>(List.of(
                                new Action(Guests.role(id).title + "…", "What they may do. " + Guests.role(id).about, () -> more = p.id),
                                new Action("Kick", "They can come back while they see your world", () -> Friends.kick(minecraft, p))));
                        if (Friends.connected()) {
                            actions.add(new Action("Block", "They can't see you or your worlds any more", () -> {
                                Friends.send("block", "id", p.id);
                                Friends.kick(minecraft, p);
                            }));
                        }
                        rows.add(new Row(p.name, false, actions));
                    }
                }
                if (Friends.hosting && !Friends.worldLink.isEmpty()) {
                    rows.add(new Row("Invite with a link", true, List.of(new Action("Copy link", "Whoever has it can join until you close the world", () -> {
                        minecraft.keyboardHandler.setClipboard(Friends.worldLink);
                        Friends.notice("Copied. Whoever opens it can join your world");
                    }))));
                }
                for (Friends.World w : Friends.worlds()) {
                    String about = w.home ? "Straight through your home network" : w.friend ? "" : "Public world of a player you don't know";
                    rows.add(new Row((w.home ? "At home: " : "") + w.title + "  " + w.name + ", " + w.players + "/" + w.most + (w.fits() ? "" : ", needs " + w.version), !w.fits(),
                            w.fits() ? List.of(new Action("Join", about, () -> Friends.join(minecraft, w))) : List.of()));
                }
                if (Feature.FRIENDS.on()) {
                    rows.add(new Row("Home network", true, List.of(new Action(Home.on() ? "Turn off" : "Turn on",
                            Home.on() ? "Games at home don't see you any more" : "No server needed. Everyone in this Wi-Fi sees your name",
                            () -> Feature.HOME.set(!Home.on())))));
                }
            }
            case CHAT -> { }
        }
        return rows;
    }

    private List<Action> friendActions(Friends.State s, Friends.Person p) {
        if (more.equals(p.id)) {
            return List.of(new Action("Back", "", () -> more = ""), order("Remove", "They are no longer your friend", "remove", p),
                    order("Block", "They can't write to you or see your worlds", "block", p));
        }
        List<Action> actions = new ArrayList<>();
        s.worlds.stream().filter(w -> w.host.equals(p.id) && w.fits()).findFirst()
                .ifPresent(w -> actions.add(new Action("Join", "Join the world " + w.title, () -> Friends.join(minecraft, w))));
        if (p.online() && s.party.stream().noneMatch(m -> m.id.equals(p.id))) {
            actions.add(order("Party", "Invite to your party", "invite", p));
        }
        actions.add(new Action(Friends.UNREAD.contains(p.id) ? "Chat *" : "Chat", "", () -> openChat(p.id)));
        actions.add(new Action("…", "Remove or block", () -> more = p.id));
        return actions;
    }

    private Action order(String label, String about, String kind, Friends.Person p) {
        return new Action(label, about, () -> {
            more = "";
            Friends.send(kind, "id", p.id);
        });
    }

    private void openChat(String with) {
        chat = with;
        go(Tab.CHAT);
    }

    private void go(Tab to) {
        tab = to;
        scroll = 0;
        draft = "";
        more = "";
        setTyping(to == Tab.CHAT);
    }

    private void setTyping(boolean on) {
        if (typing != on) {
            typing = on;
            Compat.setTyping(minecraft, this, on);
        }
    }

    /** Everyone you can write to: the party, friends who wrote, then the others. */
    private static List<String> chats() {
        List<String> list = new ArrayList<>();
        if (!Friends.state.party.isEmpty()) {
            list.add(Friends.PARTY);
        }
        Friends.state.friends.stream().filter(p -> Friends.CHATS.containsKey(p.id)).forEach(p -> list.add(p.id));
        Friends.state.friends.stream().filter(p -> !Friends.CHATS.containsKey(p.id)).forEach(p -> list.add(p.id));
        return list;
    }

    private static String nameOf(String id) {
        return id.equals(Friends.PARTY) ? "Party" : Friends.state.friends.stream().filter(p -> p.id.equals(id)).map(p -> p.name).findFirst().orElse("?");
    }

    private List<Button> buttons() {
        List<Button> list = new ArrayList<>();
        int x = left();
        int w = inner();
        int bottom = top() + panelH();
        if (!Feature.FRIENDS.on() && !Home.on()) {
            list.add(new Button(x + w / 2 - 104, bottom - 44, 100, ROW, "Turn on", true, "You can turn it off again at any time", () -> Feature.FRIENDS.set(true)));
            list.add(new Button(x + w / 2 + 4, bottom - 44, 100, ROW, "Only at home", false, "No server. Everyone in this Wi-Fi sees your name", () -> Feature.HOME.set(true)));
            return list;
        }
        boolean online = Feature.FRIENDS.on();
        if (!online) {
            tab = Tab.WORLDS;
            list.add(new Button(x + w - 50, top() + 4, 50, 14, "Turn off", false, "Games at home don't see you any more", () -> {
                Friends.stopHosting(minecraft);
                Feature.HOME.set(false);
            }));
            list.add(new Button(x + w - 104, top() + 4, 50, 14, "Friends", false, "Chat, parties and worlds over the internet", () -> Feature.FRIENDS.set(true)));
        }
        if (online) {
            list.add(new Button(x + w - 50, top() + 4, 50, 14, "Turn off", false, "Disconnects. Your friends are kept", Friends::turnOff));
            list.add(new Button(x + w - 104, top() + 4, 50, 14, "Call" + (Call.CALLERS.isEmpty() ? "" : " *"), Call.active(), "Talk to friends, with pictures if you want",
                    () -> Compat.setScreen(minecraft, new CallScreen())));
            int asks = Friends.state.requests.size();
            int invites = Friends.state.invites.size();
            String[] titles = {"Friends" + (asks > 0 ? " (" + asks + ")" : ""), "Chat" + (Friends.UNREAD.isEmpty() ? "" : " *"),
                "Party" + (invites > 0 ? " (" + invites + ")" : ""), "Worlds"};
            int tabW = (w - 3 * GAP) / 4;
            for (Tab t : Tab.values()) {
                list.add(new Button(x + t.ordinal() * (tabW + GAP), top() + 22, tabW, ROW, titles[t.ordinal()], t == tab, "", () -> go(t)));
            }
        }
        if (tab == Tab.FRIENDS) {
            list.add(new Button(x + w - 50, top() + 48, 50, ROW, "Add", !draft.isEmpty(), "Sends a friend request", this::enter));
        }
        if (tab == Tab.PARTY && Friends.connected()) {
            Friends.Group group = Friends.state.group;
            int half = (w - GAP) / 2;
            if (group == null || Friends.leads()) {
                boolean open = group != null && group.open;
                int most = group == null ? 4 : group.most;
                list.add(new Button(x, top() + 48, half, ROW, "Public party", true, null, 0, open, "On: everyone here can see and join it. Strangers too",
                        () -> Friends.send("party", "public", !open, "most", most)));
                if (group != null) {
                    list.add(new Button(x + half + GAP, top() + 48, half, ROW, "Up to " + most + " players", false, "How many can be in it",
                            () -> Friends.send("party", "public", open, "most", most >= 8 ? 2 : most + 1)));
                }
            } else {
                list.add(new Button(x, top() + 48, half, ROW, "Follow the leader", true, null, 0, Feature.FOLLOW.on(),
                        "Go along when the leader joins a server or world", () -> Feature.FOLLOW.set(!Feature.FOLLOW.on())));
            }
        }
        if (tab == Tab.WORLDS && minecraft.level != null && minecraft.getSingleplayerServer() != null) {
            int half = (w - GAP) / 2;
            int part = (w - 2 * GAP) / 3;
            list.add(new Button(x, top() + 48, Friends.hosting ? part : half, ROW, Friends.hosting ? "Stop hosting" : "Host this world", Friends.hosting,
                    Friends.hosting ? "Everyone else has to leave" : !online ? "Everyone in your home network can join" : Home.on() ? "Friends, your party and your home network can join" : "Friends and your party can join", () -> {
                if (Friends.hosting) {
                    Friends.stopHosting(minecraft);
                } else if (Friends.connected() || Home.on()) {
                    Friends.host(minecraft);
                }
            }));
            if (Friends.hosting) {
                if (online) {
                    list.add(new Button(x + part + GAP, top() + 48, part, ROW, "Public", true, null, 0, Friends.open,
                            "On: every player here can see and join it. Strangers too", () -> Friends.open = !Friends.open));
                }
                list.add(new Button(x + 2 * (part + GAP), top() + 48, part, ROW, "New: " + Settings.newGuests.title, false,
                        "Whoever joins is that first. " + Settings.newGuests.about, Guests::nextForNew));
            }
        }
        if (tab == Tab.CHAT) {
            List<String> chats = chats();
            if (!chats.contains(chat)) {
                chat = chats.isEmpty() ? "" : chats.getFirst();
            }
            Friends.UNREAD.remove(chat);
            int fit = (panelH() - 66) / (ROW + 2);
            for (int i = 0; i < Math.min(fit, chats.size()); i++) {
                String id = chats.get(i);
                String title = font.plainSubstrByWidth(nameOf(id) + (Friends.UNREAD.contains(id) ? " *" : ""), 72);
                list.add(new Button(x, top() + 48 + i * (ROW + 2), 80, ROW, title, id.equals(chat), "", () -> openChat(id)));
            }
            if (!chat.isEmpty() && Friends.connected()) {
                boolean safe = Keys.safe(chat);
                String label = safe ? "Encrypted" : "Not encrypted";
                int size = font.width(label) + 12;
                list.add(new Button(x + w - size, top() + 48, size, ROW, label, false, aboutSafety(safe), this::compare));
            }
            if (chat.equals(Friends.PARTY)) {
                list.add(new Button(x + w - 78, top() + panelH() - 18 - ROW, 78, ROW, "Show a picture", false, "Of the game behind this. Your party can open it for half an hour",
                        this::showPicture));
            }
            return list;
        }
        List<Row> rows = rows();
        scroll = Math.clamp(scroll, 0, Math.max(0, rows.size() - visibleRows()));
        for (int i = 0; i < Math.min(visibleRows(), rows.size() - scroll); i++) {
            int right = x + w;
            for (Action a : rows.get(i + scroll).actions.reversed()) {
                int size = font.width(a.label) + 12;
                right -= size;
                list.add(new Button(right, listY() + i * (ROW + 2), size, ROW, a.label, false, a.about, a.click));
                right -= 2;
            }
        }
        return list;
    }

    private String aboutSafety(boolean safe) {
        String missing = Keys.missing(chat);
        if (!safe) {
            return "The friends server could read this. " + (missing.isEmpty() ? "It is too old" : missing + " needs a newer PiMC Launcher");
        }
        return !missing.isEmpty() ? missing + " can't read it: too old a version" : chat.equals(Friends.PARTY) ? "Only your party can read this" : "Only you two can read this. Click for your code";
    }

    private void compare() {
        if (Keys.safe(chat) && !chat.equals(Friends.PARTY)) {
            Friends.tell(chat, "Your code with " + nameOf(chat) + ": " + Keys.code(chat) + ". If they see the same one, nobody is in between");
            scroll = 0;
        }
    }

    /** Without this window in it. */
    private void showPicture() {
        if (!Gifts.problem().isEmpty()) {
            Friends.notice(Gifts.problem());
            return;
        }
        Compat.setScreen(minecraft, null);
        Gifts.soon();
    }

    private void enter() {
        String text = draft.strip();
        if (!text.isEmpty() && tab == Tab.FRIENDS) {
            Friends.send("add", "name", text);
        } else if (!text.isEmpty() && !chat.isEmpty()) {
            Keys.say(chat, text);
        }
        draft = "";
    }

    @Override
    protected void draw(Canvas g, int mx, int my) {
        Theme theme = Settings.theme;
        if (minecraft.level == null) {
            g.fill(0, 0, width, height, 0x70000000);
        }
        int x = left();
        int w = inner();
        int bottom = top() + panelH();
        g.fill(x - 8, top(), x + w + 8, bottom, theme.panel());
        g.outline(x - 8, top(), panelW(), panelH(), theme.border());
        g.text(font, "Friends", x, top() + 7, theme.accent(), false);
        String about = "";
        for (Button b : buttons()) {
            boolean hover = b.has(mx, my);
            b.draw(g, font, hover);
            about = hover ? b.about() : about;
        }
        if (!Feature.FRIENDS.on() && !Home.on()) {
            for (int i = 0; i < INTRO.length; i++) {
                g.text(font, INTRO[i], x, top() + 30 + i * 12, theme.text(), false);
            }
        } else {
            g.text(font, font.plainSubstrByWidth(Feature.FRIENDS.on() ? Friends.status : "Home network only", w - 164), x + 50, top() + 7, theme.quietText(), false);
            if (!Feature.FRIENDS.on()) {
                g.text(font, "Worlds, emotes and ragdolls, without the server", x, top() + 27, theme.quietText(), false);
            }
            if (tab == Tab.CHAT) {
                drawChat(g, theme);
            } else {
                drawRows(g, theme);
            }
        }
        String notice = Friends.notice();
        g.text(font, font.plainSubstrByWidth(notice.isEmpty() ? about : notice, w), x, bottom - 13, notice.isEmpty() ? theme.quietText() : theme.accent(), false);
    }

    private void drawRows(Canvas g, Theme theme) {
        int x = left();
        List<Row> rows = rows();
        if (tab == Tab.FRIENDS) {
            box(g, theme, x, top() + 48, inner() - 50 - GAP, "Add a friend by Minecraft name");
        }
        String empty = !Friends.connected() && !Home.on() ? "" : switch (tab) {
            case FRIENDS -> "No friends yet";
            case PARTY -> "No party yet. Invite a friend, or make a public one";
            default -> Friends.hosting ? "Open. Nobody has joined yet" : "No open worlds right now";
        };
        if (rows.isEmpty()) {
            g.text(font, empty, x, listY() + 5, theme.quietText(), false);
        }
        for (int i = 0; i < Math.min(visibleRows(), rows.size() - scroll); i++) {
            Row row = rows.get(i + scroll);
            int used = row.actions.stream().mapToInt(a -> font.width(a.label) + 14).sum();
            g.text(font, font.plainSubstrByWidth(row.text, inner() - used - 4), x, listY() + i * (ROW + 2) + 5, row.quiet ? theme.quietText() : theme.text(), false);
        }
        int hidden = rows.size() - visibleRows();
        if (hidden > 0) {
            int track = visibleRows() * (ROW + 2) - 2;
            int bar = track * visibleRows() / rows.size();
            int barY = listY() + (track - bar) * scroll / hidden;
            g.fill(x + inner() + 2, barY, x + inner() + 5, barY + bar, theme.accent());
        }
    }

    private void drawChat(Canvas g, Theme theme) {
        int x = left() + 88;
        int w = inner() - 88;
        int boxY = top() + panelH() - 18 - ROW;
        if (chat.isEmpty()) {
            g.text(font, "Add a friend to write to them", x, top() + 53, theme.quietText(), false);
            return;
        }
        box(g, theme, x, boxY, chat.equals(Friends.PARTY) ? w - 82 : w, "Write to " + nameOf(chat));
        List<ChatLine> lines = chatLines();
        int fit = (boxY - top() - 52 - ROW) / 10; // below the button about encryption
        scroll = Math.clamp(scroll, 0, Math.max(0, lines.size() - fit));
        int end = lines.size() - scroll;
        int y = boxY - 12;
        for (int i = end - 1; i >= Math.max(0, end - fit); i--) {
            g.text(font, lines.get(i).text, x, y, lines.get(i).gift == null ? theme.text() : theme.accent(), false);
            y -= 10;
        }
    }

    private record ChatLine(String text, Gifts.Gift gift) {}

    private List<ChatLine> chatLines() {
        int w = inner() - 88;
        List<ChatLine> lines = new ArrayList<>();
        for (Friends.Line line : Friends.CHATS.getOrDefault(chat, List.of())) {
            String rest = line.from().isEmpty() ? line.text() : line.gift() == null ? line.from() + ": " + line.text() : line.from() + " " + line.text() + ". Click to open it";
            while (!rest.isEmpty()) {
                String part = font.plainSubstrByWidth(rest, w);
                int space = part.length() < rest.length() ? part.lastIndexOf(' ') : -1;
                part = space > 0 ? part.substring(0, space + 1) : part.isEmpty() ? rest : part;
                lines.add(new ChatLine(part, line.gift()));
                rest = rest.substring(part.length());
            }
        }
        return lines;
    }

    /** What is written there can be opened, or null. */
    private Gifts.Gift gift(double mx, double my) {
        int boxY = top() + panelH() - 18 - ROW;
        if (tab != Tab.CHAT || mx < left() + 88 || mx >= left() + inner() || my >= boxY - 2 || my < top() + 48) {
            return null;
        }
        List<ChatLine> lines = chatLines();
        int i = lines.size() - scroll - 1 - (int) ((boxY - 3 - my) / 10);
        return i >= 0 && i < lines.size() ? lines.get(i).gift : null;
    }

    private void box(Canvas g, Theme theme, int x, int y, int w, String hint) {
        g.fill(x, y, x + w, y + ROW, theme.button());
        g.outline(x, y, w, ROW, typing ? theme.accent() : theme.border());
        boolean blank = draft.isEmpty() && !typing;
        String shown = draft + (typing && System.currentTimeMillis() / 500 % 2 == 0 ? "_" : "");
        while (font.width(shown) > w - 10) {
            shown = shown.substring(shown.offsetByCodePoints(0, 1)); // the end is what you are typing
        }
        g.text(font, blank ? hint : shown, x + 5, y + 5, blank ? theme.quietText() : theme.text(), false);
    }

    @Override
    public boolean mouseScrolled(double mx, double my, double dx, double dy) {
        scroll += (int) Math.signum(dy) * (tab == Tab.CHAT ? 1 : -1); // kept in range while drawing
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
            Gifts.Gift gift = gift(event.x(), event.y());
            if (gift != null) {
                Gifts.open(gift, this);
                return true;
            }
            boolean box = tab == Tab.FRIENDS && event.y() >= top() + 48 && event.y() < top() + 48 + ROW;
            setTyping(Feature.FRIENDS.on() && (box || tab == Tab.CHAT));
        }
        return super.mouseClicked(event, doubleClick);
    }

    @Override
    public boolean keyPressed(KeyEvent event) {
        int key = event.key();
        if (!typing || key == InputConstants.KEY_ESCAPE) {
            return super.keyPressed(event);
        }
        if (key == InputConstants.KEY_RETURN || key == InputConstants.KEY_NUMPADENTER) {
            enter();
        } else if (key == InputConstants.KEY_BACKSPACE && !draft.isEmpty()) {
            draft = draft.substring(0, draft.offsetByCodePoints(draft.length(), -1));
        } else if (event.isPaste()) {
            minecraft.keyboardHandler.getClipboard().codePoints().filter(c -> c >= ' ' && c != 127).forEach(c -> type(Character.toString(c)));
        }
        return true;
    }

    private void type(String letter) {
        if (draft.length() + letter.length() <= (tab == Tab.CHAT ? LONGEST_TEXT : LONGEST_NAME)) {
            draft += letter;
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
    protected void init() {
        setTyping(tab == Tab.CHAT && Feature.FRIENDS.on());
    }

    @Override
    public void removed() {
        setTyping(false);
        super.removed();
    }
}
