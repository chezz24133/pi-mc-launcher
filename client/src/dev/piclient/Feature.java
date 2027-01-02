package dev.piclient;

/** Everything that can be switched on or off in the Pi Client menu. */
public enum Feature {
    FPS(Tab.HUD, "FPS", "Frames per second", true),
    COORDS(Tab.HUD, "Coordinates", "Your position in the world", true),
    DIRECTION(Tab.HUD, "Direction", "Which way you are facing", false),
    PING(Tab.HUD, "Ping", "Delay to the server (multiplayer only)", false),
    SPEED(Tab.HUD, "Speed", "How fast you are moving", false),
    CPS(Tab.HUD, "Clicks per second", "Left and right clicks in the last second", false),
    CLOCK(Tab.HUD, "Clock", "The real time of day", false),
    SESSION(Tab.HUD, "Play time", "Time since you started the game", false),
    MEMORY(Tab.HUD, "Memory", "How much of the game's memory is in use", false),
    HEAT(Tab.HUD, "Processor heat", "How hot and how fast the processor is, and if it is slowed down. Not on Windows", false),
    KEYSTROKES(Tab.HUD, "Keystrokes", "Shows the movement keys you press", false),
    MOUSE(Tab.HUD, "Mouse buttons", "Shows the mouse buttons you press and your clicks per second", false),
    ARMOR(Tab.HUD, "Armor and tool", "Your armor and held item with their durability", false),
    EFFECTS(Tab.HUD, "Potion effects", "Your effects and how long they last", false),
    BIOME(Tab.HUD, "Biome", "The biome you are in", false),
    DAY(Tab.HUD, "Day and time", "The day and time in the world", false),
    TARGET(Tab.HUD, "Block you look at", "The name of the block under the crosshair", false),
    COMPASS(Tab.HUD, "Compass", "A bar with the directions and your places", false),
    FRAME_GRAPH(Tab.HUD, "Frame graph", "A bar for each frame. High bars are the stutters you feel", false),
    LIGHT(Tab.HUD, "Light level", "Mobs can appear where both numbers are 0", false),
    NETHER(Tab.HUD, "Nether coordinates", "Where a portal here comes out on the other side", false),
    HELD(Tab.HUD, "Item count", "How many of the held item you carry in total", false),
    SLOTS(Tab.HUD, "Free slots", "How many empty slots your inventory has", false),
    SATURATION(Tab.HUD, "Saturation", "How long until you get hungry again", false),
    MUSIC(Tab.HUD, "Music", "What plays on your phone (KDE Connect) or this computer", false),
    STREAMING(Tab.HUD, "Streaming", "A red light while OBS or your webcam shows your camera or game", true),

    BLOOM(Tab.LOOK, "Bloom", "Bright things glow. Costs some FPS", false),
    HUD_BACK(Tab.LOOK, "HUD background", "A dark box behind each part of the HUD", true),
    HUD_COLOR(Tab.LOOK, "Colored HUD text", "HUD text in the color of the theme", false),
    HUD_SHADOW(Tab.LOOK, "HUD text shadow", "A shadow under the HUD text", true),
    CROSSHAIR(Tab.LOOK, "Own crosshair", "Choose the shape, size and color below", false),
    BLOCK_OUTLINE(Tab.LOOK, "Colored block outline", "The block you look at, in the color of the theme", false),

    ZOOM(Tab.CLIENT, "Zoom", "Hold the zoom key to look closer, scroll to change how close", true),
    SPRINT(Tab.CLIENT, "Always sprint", "Sprint without holding the sprint key", false),
    FREE_LOOK(Tab.CLIENT, "Look all around", "Look past straight up and down, until you are upside down", false),
    LOOK_AROUND(Tab.CLIENT, "Look without turning", "Hold the look key: the camera turns, you go on straight ahead", false),
    LEAN(Tab.CLIENT, "Lean into curves", "The view tips to the side when you turn or walk sideways", false),
    FAR_CAMERA(Tab.CLIENT, "Far camera", "The camera behind you is much further away", false),
    LIMP(Tab.CLIENT, "Ragdolls", "Go limp with the Limp key, and when you die. Others with Pi Client see it too", true),
    KNOCKED(Tab.CLIENT, "Knocked over", "Explosions and hard falls make you a ragdoll for some seconds. Needs Ragdolls", false),
    BIG_HEADS(Tab.CLIENT, "Big heads", "All players have huge heads. Only on your screen", false),
    PAPER(Tab.CLIENT, "Paper players", "All players are as flat as paper. Only on your screen", false),
    FULLBRIGHT(Tab.CLIENT, "Full brightness", "See in the dark. Some servers don't allow this", false),
    LOW_FIRE(Tab.CLIENT, "Hide fire overlay", "No flames across the screen while burning", false),
    NO_HURT_TILT(Tab.CLIENT, "No damage shake", "The camera doesn't tilt when you are hit", false),
    NO_BOSS_BAR(Tab.CLIENT, "Hide boss bars", "No health bars of bosses at the top", false),
    NO_SCOREBOARD(Tab.CLIENT, "Hide scoreboard", "No scoreboard at the side of the screen", false),
    DEATH_COORDS(Tab.CLIENT, "Tell where I died", "Writes the place in your chat. Only you see it", true),
    POSTCARD(Tab.CLIENT, "Postcard when I die", "Saves a picture of it with the cause and the place, next to your screenshots", false),
    LOW_TOOL(Tab.CLIENT, "Tool warning", "Tells you when the held tool is about to break", true),
    CHAT_TIME(Tab.CLIENT, "Time in chat", "The time in front of each new message", false),
    NO_OVERLAYS(Tab.CLIENT, "Hide pumpkin and frost", "Nothing over your view from pumpkins or powder snow", false),
    FRIENDS(Tab.CLIENT, "Friends", "Friends, chat, parties and shared worlds. Open it from the pause menu", false),
    PEERS(Tab.CLIENT, "Pi Client players", "\u03c0 in the Tab list. They see you and your emotes too. Needs Friends or Home network", true),
    HOME(Tab.CLIENT, "Home network", "Games in your home find each other without the server: worlds, emotes, ragdolls. Everyone in this Wi-Fi sees your name", false),
    LOBBY(Tab.CLIENT, "Lobby title screen", "You and your party stand on the title screen. Grab, throw and emote", true),
    READY_WORLD(Tab.CLIENT, "World ready on title", "Loads the world of your title screen's place there already, so that Play here is quick", true),
    PLAY_COPY(Tab.CLIENT, "Play here in a copy", "Play here opens a mini world of the place, also if it is in one of your own worlds", false),
    LOADING(Tab.CLIENT, "Loading screen", "Pi Client's own instead of Mojang's. Choose its animation below", true),
    FACES(Tab.CLIENT, "Talking faces", "Mouth, brows and eyes move while someone in your call talks", true),
    EMOTE_SOUND(Tab.CLIENT, "Emote music", "Hear the music of emotes, yours and those of others", true),
    OTHERS_EMOTES(Tab.CLIENT, "Emotes others added", "See and hear emotes that other players added. Off: only those of Pi Client", true),
    FOLLOW(Tab.CLIENT, "Follow the party", "Go along when the leader of your party joins a server or world. You can say no each time", true),
    CALLS(Tab.CLIENT, "Calls", "Friends and your party can call you. Off: it never rings. Needs Friends", true),
    CALL_PICTURES(Tab.CLIENT, "Call pictures", "Small pictures of the others at the side during a call", true),
    SCREENS(Tab.CLIENT, "Shared screens", "Others with Pi Client see your screens, camera and video, and you see theirs", true),
    REPLAY(Tab.CLIENT, "Replay", "Keeps the last 30 seconds of what you see in memory. The Clip key saves them as a video. Costs some FPS", false),
    SHARE_SONG(Tab.CLIENT, "Share what I hear", "Your party sees the title of the song or video that plays on your phone or computer", false),
    PARTY_SONGS(Tab.CLIENT, "Party songs", "While your screen plays something, your party can add songs that come after it", true),
    ASK_LINKS(Tab.CLIENT, "Ask before links", "Videos of friends from less known sites wait for your OK: such a site sees your internet address", true),
    PARTY_PING(Tab.CLIENT, "Party marks", "The Mark key shows your party where you look. Twice: danger. Needs Friends", true),
    PING_CLICK(Tab.CLIENT, "Mark with middle click", "The middle mouse button marks a place instead of picking the block", false),
    NO_PORTAL(Tab.CLIENT, "Hide portal swirl", "No purple over the screen inside a portal", false),

    PLACES(Tab.PLACES, "Show in the world", "Marks your places where they are, with the distance", true),
    DEATH_PLACE(Tab.PLACES, "Save where I died", "Keeps your last death as a place", true),

    NO_PARTICLES(Tab.PERFORMANCE, "No particles", "Hides smoke, block dust, potion swirls and so on", false),
    NO_WEATHER(Tab.PERFORMANCE, "No rain or snow", "Weather still happens, it just isn't drawn", false),
    NO_CLOUDS(Tab.PERFORMANCE, "No clouds", "Clouds are not drawn", false),
    NO_SHADOWS(Tab.PERFORMANCE, "No entity shadows", "No round shadows under mobs and items", false),
    STILL_TEXTURES(Tab.PERFORMANCE, "Still textures", "Water, lava, fire and portals don't animate", false),
    NEAR_ENTITIES(Tab.PERFORMANCE, "Hide far mobs", "Mobs and items over 48 blocks away. Players stay visible", false),
    NEAR_BLOCKS(Tab.PERFORMANCE, "Hide far chests", "Chests, signs and similar over 32 blocks away", false),
    IDLE_FPS(Tab.PERFORMANCE, "Slow in background", "10 FPS while another window is in front", true),
    COOL_DOWN(Tab.PERFORMANCE, "Cool down when hot", "No bloom and a shorter view while the processor is too hot or the memory is full", false);

    public enum Tab {
        HUD("HUD"), LOOK("Look"), CLIENT("Client"), PLACES("Places"), PERFORMANCE("Performance"), TUNE("Tune");

        public final String title;

        Tab(String title) {
            this.title = title;
        }
    }

    public final Tab tab;
    public final String title;
    public final String about;
    public final boolean byDefault;
    private boolean on;

    Feature(Tab tab, String title, String about, boolean byDefault) {
        this.tab = tab;
        this.title = title;
        this.about = about;
        this.byDefault = byDefault;
        this.on = byDefault;
    }

    public boolean on() {
        return on;
    }

    public void set(boolean value) {
        on = value;
    }
}
