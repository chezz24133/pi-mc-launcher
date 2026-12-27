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
    KEYSTROKES(Tab.HUD, "Keystrokes", "Shows the movement keys you press", false),
    ARMOR(Tab.HUD, "Armor and tool", "Your armor and held item with their durability", false),

    ZOOM(Tab.CLIENT, "Zoom", "Hold the zoom key to look closer", true),
    SPRINT(Tab.CLIENT, "Always sprint", "Sprint without holding the sprint key", false),
    FULLBRIGHT(Tab.CLIENT, "Full brightness", "See in the dark. Some servers don't allow this", false),
    LOW_FIRE(Tab.CLIENT, "Hide fire overlay", "No flames across the screen while burning", false),
    NO_HURT_TILT(Tab.CLIENT, "No damage shake", "The camera doesn't tilt when you are hit", false),

    NO_PARTICLES(Tab.PERFORMANCE, "No particles", "Hides smoke, block dust, potion swirls and so on", false),
    NO_WEATHER(Tab.PERFORMANCE, "No rain or snow", "Weather still happens, it just isn't drawn", false),
    NO_CLOUDS(Tab.PERFORMANCE, "No clouds", "Clouds are not drawn", false),
    NO_SHADOWS(Tab.PERFORMANCE, "No entity shadows", "No round shadows under mobs and items", false),
    STILL_TEXTURES(Tab.PERFORMANCE, "Still textures", "Water, lava, fire and portals don't animate", false),
    NEAR_ENTITIES(Tab.PERFORMANCE, "Hide far mobs", "Mobs and items over 48 blocks away. Players stay visible", false),
    NEAR_BLOCKS(Tab.PERFORMANCE, "Hide far chests", "Chests, signs and similar over 32 blocks away", false),
    IDLE_FPS(Tab.PERFORMANCE, "Slow in background", "10 FPS while another window is in front", true);

    public enum Tab {
        HUD("HUD"), CLIENT("Client"), PERFORMANCE("Performance");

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
