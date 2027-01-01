package dev.piclient;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * The emotes. Moves, names and music are Pi Client's own. ticks: how long it takes, or 0 for one that goes on until you
 * move. A move gets the time in beats of its music, and for short ones also how far it is, from 0 to 1.
 */
record Emote(String id, String title, Kind kind, int ticks, Tune tune, Move move) {
    enum Kind { DANCE, TRICK, MOOD, ADDED }

    interface Move {
        void at(Pose p, double beat, double part);
    }

    static final Map<String, Emote> ALL = new LinkedHashMap<>();
    private static final double PI = Math.PI;
    private static final double UP = 2.9; // an arm almost straight up

    static List<Emote> of(Kind kind) {
        return ALL.values().stream().filter(e -> e.kind == kind).toList();
    }

    boolean endless() {
        return ticks == 0;
    }

    Pose pose(double age) {
        Pose p = new Pose();
        move.at(p, age / tune.beatTicks(), endless() ? 0 : Math.clamp(age / ticks, 0, 1));
        return p.finish();
    }

    private static void dance(String id, String title, Tune tune, Move move) {
        ALL.put(id, new Emote(id, title, Kind.DANCE, 0, tune, move));
    }

    private static void add(Kind kind, String id, String title, int ticks, Tune tune, Move move) {
        ALL.put(id, new Emote(id, title, kind, ticks, tune, move));
    }

    // Shapes that moves are made of

    /** Back and forth between -1 and 1, once in this many beats. */
    private static double wave(double beat, double beats) {
        return Math.sin(2 * PI * beat / beats);
    }

    /** The same, but it waits at both ends. */
    private static double snap(double beat, double beats) {
        return Math.clamp(2.5 * wave(beat, beats), -1, 1);
    }

    /** Up to 1 and back to 0 on every beat, like something that bounces. */
    private static double bounce(double beat) {
        return Math.abs(Math.sin(PI * beat));
    }

    /** From 0 to 1 between two points in time, slow at both ends. */
    private static double ramp(double t, double from, double to) {
        double x = Math.clamp((t - from) / (to - from), 0, 1);
        return x * x * (3 - 2 * x);
    }

    /** 0, then 1 between the middle two times, then 0 again. */
    private static double hold(double t, double a, double b, double c, double d) {
        return ramp(t, a, b) - ramp(t, c, d);
    }

    /** Which part of a dance it is, when it has parts of this many beats. */
    private static int section(double beat, int beats, int sections) {
        return (int) (beat / beats) % sections;
    }

    private static double positive(double x) {
        return Math.max(0, x);
    }

    static {
        dances();
        tricks();
        moods();
    }

    private static void dances() {
        dance("pixel_bounce", "Pixel Bounce",
                new Tune(2, "bit", 3, false, "5.3.5.8.7.5.3...4.2.4.7.6.4.2...", "1144", "x...x.o.", "b.h.c.h."), (p, b, t) -> {
            p.bothHands(Pose.FIST, 1);
            double side = snap(b, 2);
            p.up(3 * bounce(b)).body(0.1, 0.25 * side, 0.12 * side).head(0.15 * bounce(b), 0, -0.2 * side);
            p.right(0.9 + 0.7 * side, 0.2, 0.2).left(0.9 - 0.7 * side, 0.2, 0.2).elbows(1.3, 1.3).legs(0, 0.12).squat(0.4 * (1 - bounce(b)));
        });
        dance("lava_shuffle", "Lava Shuffle",
                new Tune(2, "pling", 0, true, "1.1.3..15.4.3.1.1.1.3..17.5.4.3.", "1167", "x..x..x.", "k.h.s.hh"), (p, b, t) -> {
            p.bothHands(Pose.FIST, 1);
            double step = wave(b, 1);
            p.rightLeg(0.7 * step, 0.05).leftLeg(-0.7 * step, 0.05).up(1.5 * bounce(2 * b)).body(0.25, 0.3 * step, 0);
            p.elbows(1.4, 1.4).knees(0.2 + positive(-step), 0.2 + positive(step));
            p.right(0.3 - 0.8 * step, 0.15, 0.3).left(0.3 + 0.8 * step, 0.15, 0.3).head(-0.15, 0, 0.1 * wave(b, 2)).spin(0.5 * wave(b, 8));
        });
        dance("redstone_robot", "Redstone Robot",
                new Tune(3, "bit", 5, true, "1...1.5.1...7...1...1.5.4.3.2...", "1155", "x.......", "k..hs..h"), (p, b, t) -> {
            p.bothHands(Pose.FLAT, 1);
            double a = Math.floor(b * 2) / 2 + ramp(b * 2 % 1, 0, 0.35) / 2; // moves in jerks
            double other = (1 + Math.clamp(6 * wave(b, 2), -1, 1)) / 2;
            p.body(0, 0.5 * wave(a, 4), 0).head(0, -0.7 * wave(a, 4), 0);
            p.right(1.57 * other, 0.1, 0).left(1.57 * (1 - other), 0.1, 0).elbows(1.57, 1.57).legs(0, 0.08).hips(1.2 * wave(a, 2), 0);
        });
        dance("sneaky_creep", "Sneaky Creep",
                new Tune(4, "bass", 7, true, "1..1..2.3..3..2.1..1..7.6..5..5.", "1165", "........", "k...h..."), (p, b, t) -> {
            p.bothHands(Pose.CLAW, 1);
            double step = wave(b, 2);
            p.body(0.55, 0.2 * step, 0).head(-0.45, 0.5 * wave(b, 4), 0).rightLeg(positive(step) * 0.8, 0).leftLeg(positive(-step) * 0.8, 0);
            p.right(0.7 + 0.3 * step, 0.1, 0.1).left(0.7 - 0.3 * step, 0.1, 0.1).elbows(1.3, 1.3).knees(0.3 + 0.9 * positive(step), 0.3 + 0.9 * positive(-step));
        });
        dance("slime_hop", "Slime Hop",
                new Tune(2, "xylophone", 2, false, "1.3.5.3.8...5...2.4.6.4.9...6...", "1122", "x...o...", "k...h...s...h..."), (p, b, t) -> {
            double air = bounce(b / 2);
            double squash = positive(1 - 3 * air);
            p.up(9 * air).legs(-0.2 * air, 0.1 + 0.15 * squash).knees(0.6 * air, 0.6 * air).squat(0.85 * squash).arms(0.3, 0.3 + 1.9 * air, 0).elbows(0.9 * squash, 0.9 * squash).head(0.25 * squash, 0, 0).spin(Math.floor(b / 2) * PI / 2 + ramp(b / 2 % 1, 0.15, 0.85) * PI / 2);
        });
        dance("nether_stomp", "Nether Stomp",
                new Tune(3, "guitar", 0, true, "1.11..3.1.11..2.1.11..5.4.3.2...", "1161", "x.xx..x.", "k...s...k.k.s..."), (p, b, t) -> {
            p.bothHands(Pose.FIST, 1);
            double r = positive(wave(b, 2));
            double l = positive(-wave(b, 2));
            p.rightLeg(1.2 * r, 0.25).leftLeg(1.2 * l, 0.25).body(0.2, 0, 0.18 * (l - r)).head(0.35 * bounce(b), 0, 0);
            p.right(0.2 + 0.9 * l, 0.4, 0.5).left(0.2 + 0.9 * r, 0.4, 0.5).elbows(1.4, 1.4).knees(1.5 * r, 1.5 * l);
        });
        dance("midnight_sway", "Midnight Sway",
                new Tune(4, "chime", 4, true, "5...8...7.5.....4...7...5.3.....", "1643", "x.......", "h...h..."), (p, b, t) -> {
            double s = wave(b, 4);
            p.hips(2.5 * s, 0).body(0, 0.15 * s, -0.25 * s).head(-0.1, 0, 0.3 * s);
            p.right(0, 2.2 + 0.3 * s, -1.57).left(0, 2.2 - 0.3 * s, -1.57).elbows(0.8 - 0.3 * s, 0.8 + 0.3 * s);
        });
        dance("pickaxe_groove", "Pickaxe Groove",
                new Tune(2, "banjo", 7, false, "1.3.5.6.5.3.1...4.6.8.6.5.3.2...", "1415", "x...o...", "k.h.s.h."), (p, b, t) -> {
            p.bothHands(Pose.FIST, 1);
            double swing = ramp(b % 1, 0, 0.35) - ramp(b % 1, 0.5, 1);
            double side = Math.clamp(4 * wave(b, 8), -1, 1);
            p.body(0.1 + 0.35 * swing, 0.4 * side, 0).arms(2.4 - 1.7 * swing, -0.05, 0.35).elbows(0.9 - 0.7 * swing, 0.9 - 0.7 * swing).head(0.1, -0.3 * side, 0).legs(0, 0.2).hips(1.5 * side * wave(b, 2), 0);
        });
        dance("boat_rower", "Boat Rower",
                new Tune(3, "flute", 0, false, "1..3..5.6..5..3.4..3..2.3..2..1.", "1415", "x...x...", "k..hk..h"), (p, b, t) -> {
            p.bothHands(Pose.FIST, 1);
            double pull = wave(b, 2);
            double other = Math.cos(PI * b);
            p.legs(1.9, 0.12).knees(0.8, 0.8).body(0.25 * other, 0, 0).head(0.1 * other, 0, 0);
            p.arms(0.75 + 0.75 * other + 0.15 * pull, 0.25, 0.1).elbows(0.9 - 0.8 * other, 0.9 - 0.8 * other);
        });
        dance("chicken_strut", "Chicken Strut",
                new Tune(2, "cow_bell", 5, false, "1.1.5...1.1.6...1.1.5.4.3.2.1...", "1145", "x.o.x.o.", "k.h.s.h."), (p, b, t) -> {
            double step = wave(b, 2);
            p.body(0.3, 0, 0).head(-0.3 + 0.35 * snap(b, 1), 0.35 * snap(b, 4), 0).arms(0, 0.95 + 0.35 * wave(b, 0.5), 1.57).elbows(2.1, 2.1);
            p.rightLeg(1.1 * positive(step), 0).leftLeg(1.1 * positive(-step), 0).knees(0.3 + 1.1 * positive(step), 0.3 + 1.1 * positive(-step));
        });
        dance("windmill", "Windmill",
                new Tune(2, "harp", 2, false, "1.5.8.5.6.5.3.5.2.6.9.6.7.6.4.6.", "1625", "x..x..x.", "b.h.c.hh"), (p, b, t) -> {
            double turn = PI * b;
            p.right(turn, 0.15, 0).left(turn + PI, 0.15, 0).body(0.05, 0.3 * Math.sin(turn), 0).legs(0, 0.22).hips(1.5 * wave(b, 2), 0).up(bounce(b));
        });
        dance("side_slide", "Side Slide",
                new Tune(2, "pling", 5, false, "5..5..6.8...6.5.3..3..5.6.......", "4151", "x..x..o.", "k.h.s.h.k.k.s.h."), (p, b, t) -> {
            p.bothHands(Pose.OPEN, 0.8);
            double s = snap(b, 4);
            p.hips(3.5 * s, 0).body(0, 0, -0.2 * s).head(0, 0.6 * s, 0).rightLeg(0, 0.15 + 0.3 * positive(s)).leftLeg(0, 0.15 + 0.3 * positive(-s));
            p.right(1.57 * positive(-s), 0.3 + 1.2 * positive(-s), 0).left(1.57 * positive(s), 0.3 + 1.2 * positive(s), 0);
        });
        dance("hip_check", "Hip Check",
                new Tune(3, "bit", 0, false, "3.35..6.5.3.....2.24..5.4.2.....", "1625", "x..x.x..", "k...s..hk.k.s..."), (p, b, t) -> {
            double s = snap(b, 1);
            p.hips(2.8 * s, 0).body(0, -0.2 * s, -0.3 * s).head(0, 0, 0.2 * s).arms(-0.2, 0.75, 1.1).elbows(1.5, 1.5).legs(0, 0.1);
        });
        dance("disco_miner", "Disco Miner",
                new Tune(2, "pling", 7, true, "1.1...3...4.3...1.1...5...4.3.1.", "1465", "x.o.x.o.", "b.h.b.h.b.h.c.h."), (p, b, t) -> {
            p.bothHands(Pose.POINTING, 1);
            double high = (1 + snap(b, 2)) / 2;
            double right = (1 + Math.clamp(5 * wave(b, 16), -1, 1)) / 2; // which hand points
            double left = 1 - right;
            double lift = 0.5 + 2.0 * high;
            double out = -0.9 - 0.5 * high;
            double in = 0.4 * (1 - high) - 0.8;
            p.hips((left - right) * (2 * high - 1), 0).legs(0, 0.2).head(-0.35 * high, (left - right) * 0.5 * high, 0);
            p.right(0.1 + lift * right, 0.7 + out * right, 0.8 + in * right).left(0.1 + lift * left, 0.7 + out * left, 0.8 + in * left).elbows(1.4 * left, 1.4 * right);
        });
        dance("party_line", "Party Line",
                new Tune(2, "xylophone", 0, false, "1.2.3...1.2.3...4.3.2.1.2.......", "1154", "x..x..x.", "k..k..s."), (p, b, t) -> {
            double kick = positive(wave(b % 4, 1)) * (b % 4 >= 3 ? 1 : 0);
            boolean left = section(b, 4, 2) == 1;
            double step = b % 4 < 3 ? wave(b, 1) * 0.35 : 0;
            p.arms(1.5, 0, 0).body(0.1, 0, 0.12 * wave(b, 2)).head(0, 0, 0.15 * wave(b, 2));
            p.rightLeg(step, left ? 0 : 1.1 * kick).leftLeg(-step, left ? 1.1 * kick : 0);
        });
        dance("shoulder_pop", "Shoulder Pop",
                new Tune(3, "bass", 5, true, "8.8.7.8...5...6.6.5.6...4...3...", "1164", "........", "k..ks..."), (p, b, t) -> {
            p.bothHands(Pose.FIST, 1);
            double s = snap(b, 1);
            double slow = wave(b, 8);
            p.body(0.08 + 0.08 * bounce(b), 0.35 * s, 0).head(0.1, -0.35 * s + 0.4 * slow, 0).right(0.3 + 0.25 * s, 0.25, 0.6).left(0.3 - 0.25 * s, 0.25, 0.6).elbows(1.5, 1.5).legs(0, 0.15).hips(0, 0.8 * s).squat(0.2 * bounce(b));
        });
        dance("jelly_legs", "Jelly Legs",
                new Tune(2, "didgeridoo", 0, false, "1.5.1.5.3.5.3.5.4.8.4.8.5.9.5...", "1145", "x...x...", "h.k.h.s."), (p, b, t) -> {
            double w = (1 + wave(b, 1)) / 2;
            p.rightLeg(0, 0.1 + 0.5 * w).leftLeg(0, 0.1 + 0.5 * (1 - w)).body(0, 0, 0.2 * wave(b, 1)).head(0, 0, -0.3 * wave(b, 1));
            p.right(0, 1.1 + 0.3 * wave(b, 0.5), -1.57).left(0, 1.1 - 0.3 * wave(b, 0.5), 1.57).elbows(1.2, 1.2).squat(0.35 * bounce(2 * b));
        });
        dance("star_spinner", "Star Spinner",
                new Tune(2, "bell", 4, false, "1.3.5.8.a.8.5.3.2.4.6.9.b.9.6.4.", "1425", "x...o...", "k.h.k.h.k.h.s.s."), (p, b, t) -> {
            p.bothHands(Pose.OPEN, 1);
            double open = hold(b % 8, 0, 1, 6, 7.5);
            p.spin(2 * PI * (Math.floor(b / 8) * 3 + 3 * ramp(b % 8, 0.5, 7))).arms(0.3, 0.2 + 1.3 * open, 0.8 * (1 - open)).elbows(1.5 * (1 - open), 1.5 * (1 - open)).knees(0, 0.8 * open).leftLeg(-0.2 * open, 0.45 * open).head(-0.15 * open, 0, 0).up(bounce(b));
        });
        dance("drum_solo", "Drum Solo",
                new Tune(2, "snare", 0, false, ".", "1", ".", "k.hhs.hhk.k.s.hhk.sss.kks.s.ssss"), (p, b, t) -> {
            p.bothHands(Pose.FIST, 1);
            double fast = section(b, 4, 2) == 1 ? 0.5 : 1;
            double hit = wave(b, fast);
            p.right(0.5 + 0.2 * hit, 0.15, 0.3).left(0.5 - 0.2 * hit, 0.15, 0.3).elbows(1.2 + 0.5 * hit, 1.2 - 0.5 * hit).body(0.15, 0.3 * wave(b, 4), 0).head(0.35 * bounce(b), 0.2 * wave(b, 4), 0);
            p.rightLeg(0.35 * bounce(b), 0.2).leftLeg(0, 0.2);
        });
        dance("air_guitar", "Air Guitar",
                new Tune(2, "guitar", 0, true, "1.1.3.4.1.1.5.4.1.1.3.4.8.7.5.4.", "1161", "x.x.x.x.", "k.h.s.h.k.k.s.h."), (p, b, t) -> {
            p.rightHand(Pose.FIST, 0.7).leftHand(Pose.CLAW, 1 + 0.3 * wave(b, 1));
            double strum = wave(b, 0.5);
            double lean = hold(b % 8, 3, 4, 7, 8);
            p.right(0.15, 0.3, 0.8).left(0.55, 0.75, 0.1).elbows(1.35 + 0.3 * strum, 1.3 + 0.2 * wave(b, 2)).body(0.2 - 0.55 * lean, -0.2, 0);
            p.head(0.4 * bounce(b) - 0.3 * lean, 0.2, 0).rightLeg(0.3, 0.2).leftLeg(-0.2, 0.2).squat(0.35 * lean);
        });
        dance("cheer_squad", "Cheer Squad",
                new Tune(2, "trumpet", 2, false, "1.1.5...3.3.5...4.4.3.2.1.......", "1141", "x...x...", "k.k.s...k.k.s.s."), (p, b, t) -> {
            p.bothHands(Pose.FIST, 1);
            double s = section(b, 1, 4);
            double out = s == 0 ? 2.5 : s == 1 ? 1.57 : s == 2 ? 2.5 : 0.5;
            double from = s == 0 ? 0.5 : s == 1 ? 2.5 : s == 2 ? 1.57 : 2.5;
            double now = from + (out - from) * ramp(b % 1, 0, 0.3);
            p.arms(0, now, 0).up(4 * bounce(b)).legs(0, 0.1 + 0.2 * bounce(b)).squat(0.45 * (1 - bounce(b))).head(-0.15, 0, 0);
        });
        dance("zombie_wobble", "Zombie Wobble",
                new Tune(4, "didgeridoo", 3, true, "1.....2.3.....2.1.....7.5.......", "1111", "x.......", "k.....s."), (p, b, t) -> {
            p.bothHands(Pose.CLAW, 0.8);
            double s = wave(b, 2);
            p.arms(1.5, 0, 0.1).right(1.5 + 0.15 * s, 0, 0.1).left(1.5 - 0.25 * s, 0, 0.1).body(0.1, 0, 0.25 * s).head(0.1, 0, 0.45 * wave(b + 0.3, 2));
            p.rightLeg(0.4 * positive(s), 0).leftLeg(0.4 * positive(-s), 0);
        });
        dance("lets_run", "Going Nowhere",
                new Tune(2, "bit", 5, false, "1.3.5.6.8.6.5.3.1.3.5.6.9.8.6.5.", "1645", "x.x.x.x.", "k.h.s.h."), (p, b, t) -> {
            p.bothHands(Pose.FIST, 1);
            double s = wave(b, 1);
            p.rightLeg(1.2 * s, 0).leftLeg(-1.2 * s, 0).right(-1.1 * s, 0.1, 0.2).left(1.1 * s, 0.1, 0.2).elbows(1.5, 1.5).knees(0.4 + 1.1 * positive(-s), 0.4 + 1.1 * positive(s)).body(0.25, 0.15 * s, 0).up(2 * bounce(2 * b)).head(-0.2, 0.7 * snap(b, 8), 0);
        });
        dance("crab_step", "Crab Step",
                new Tune(2, "banjo", 0, false, "3.3.1.3.5...3...4.4.2.4.6...4...", "1155", "x..x..o.", "k.h.k.h.k.h.s.h."), (p, b, t) -> {
            p.bothHands(Pose.CLAW, 1 + 0.6 * wave(b, 1));
            double s = wave(b, 1);
            p.legs(0, 0.55).hips(3 * wave(b, 4), 0).rightLeg(0.3 * positive(s), 0.55).leftLeg(0.3 * positive(-s), 0.55);
            p.arms(0, 1.4, -1.57).elbows(1.5 + 0.4 * s, 1.5 - 0.4 * s).head(0, 0.6 * wave(b, 4), 0);
        });
        dance("wave_rider", "Wave Rider",
                new Tune(3, "iron_xylophone", 2, false, "5.6.8...6.5.3...4.5.6...5.3.2...", "1425", "x..o..x.", "k..hs..h"), (p, b, t) -> {
            // The wave starts in the right hand and leaves through the left one
            p.right(0, 1.5 + 0.45 * wave(b - 0.25, 2), -1.57).elbows(0.7 * wave(b, 2), -0.7 * wave(b - 1.05, 2)).body(0, 0, 0.18 * wave(b - 0.4, 2)).left(0, 1.5 - 0.45 * wave(b - 0.8, 2), -1.57);
            p.head(0, 0.5 * wave(b - 0.4, 2), 0).hips(1.5 * wave(b - 0.4, 2), 0).legs(0, 0.15);
        });
        dance("lamp_flicker", "Lamp Flicker",
                new Tune(2, "pling", 4, true, "8...7...8.7.5...6...5...6.5.3...", "1637", "x...x.x.", "b...c...b.b.c..."), (p, b, t) -> {
            p.bothHands(Pose.OPEN, 1);
            boolean left = section(b, 1, 2) == 1;
            double open = ramp(b % 1, 0, 0.25);
            double r = left ? 1 - open : open;
            p.right(0, 0.3 + 1.9 * r, 0).left(0, 0.3 + 1.9 * (1 - r), 0).rightLeg(0, 0.1 + 0.4 * r).leftLeg(0, 0.1 + 0.4 * (1 - r));
            p.body(0, 0, 0.2 * (1 - 2 * r)).head(0, 0.8 * (1 - 2 * r), 0);
        });
        dance("elytra_dream", "Elytra Dream",
                new Tune(4, "flute", 0, false, "5...6.8.9...8...6...5.3.5.......", "4156", "x...o...", "h...h.h."), (p, b, t) -> {
            p.bothHands(Pose.FLAT, 1);
            p.arms(0, 1.6 + 0.12 * wave(b, 1), 0).body(0.5, 0, 0.35 * wave(b, 8)).head(-0.5, 0.4 * wave(b, 8), 0).spin(0.7 * wave(b, 8)).leftLeg(-0.75, 0).up(0.8 + 0.8 * wave(b, 2));
        });
        dance("cake_walk", "Cake Walk",
                new Tune(2, "harp", 5, false, "1..3..5.8..5..3.2..4..6.9..6..4.", "1122", "x.....o.", "k.h.s.h."), (p, b, t) -> {
            double s = wave(b, 2);
            p.arms(0.6, 0.2, 0).elbows(1.1, 1.1).knees(0.2 + 1.1 * positive(s), 0.2 + 1.1 * positive(-s)).body(-0.15, 0, 0).head(-0.1, 0.3 * wave(b, 4), 0).rightLeg(0.9 * positive(s), 0).leftLeg(0.9 * positive(-s), 0).spin(2 * PI * ramp(b % 16, 12, 16));
        });
    }

    private static void tricks() {
        add(Kind.TRICK, "backflip", "Backflip", 24, Tune.sound(2, "bit", 0, "1.2.3.5.8..5", "........k..."), (p, b, t) -> {
            double turn = ramp(t, 0.25, 0.75);
            double air = Math.sin(PI * Math.clamp((t - 0.22) / 0.56, 0, 1));
            double crouch = hold(t, 0, 0.15, 0.2, 0.28) + hold(t, 0.76, 0.82, 0.86, 1);
            p.tumble(-2 * PI * turn, 0, 14).up(22 * air).legs(1.7 * air, 0.1).knees(2 * air, 2 * air).squat(0.75 * crouch).arms(0.3 + 1.2 * air, 0.2, 0).elbows(0.7 * air, 0.7 * air).body(0.3 * crouch, 0, 0);
        });
        add(Kind.TRICK, "front_roll", "Front Flip", 24, Tune.sound(2, "bit", 0, "8.5.3.2.1..5", "........k..."), (p, b, t) -> {
            double air = Math.sin(PI * Math.clamp((t - 0.22) / 0.56, 0, 1));
            double crouch = hold(t, 0, 0.15, 0.2, 0.28) + hold(t, 0.76, 0.82, 0.86, 1);
            p.tumble(2 * PI * ramp(t, 0.25, 0.75), 0, 14).up(22 * air).legs(1.8 * air, 0.1).knees(2.1 * air, 2.1 * air).squat(0.75 * crouch).arms(1.2 * air, 0.1, 0.3).elbows(0.9 * air, 0.9 * air).body(0.4 * crouch + 0.4 * air, 0, 0);
        });
        add(Kind.TRICK, "cartwheel", "Cartwheel", 30, Tune.sound(2, "xylophone", 3, "1.3.5.8.a.8.5.8", "k.....k.......s"), (p, b, t) -> {
            p.bothHands(Pose.OPEN, 1);
            double turn = ramp(t, 0.12, 0.88);
            double open = hold(t, 0, 0.15, 0.85, 1);
            p.tumble(0, 2 * PI * turn, 13).arms(0, 0.1 + 2.5 * open, 0).legs(0, 0.65 * open).up(10 * Math.pow(Math.sin(PI * turn), 2));
        });
        add(Kind.TRICK, "twirl", "Twirl", 32, Tune.sound(2, "chime", 5, "1.2.3.4.5.6.8...", "."), (p, b, t) -> {
            double up = hold(t, 0, 0.15, 0.85, 1);
            p.spin(6 * PI * ramp(t, 0.1, 0.9)).arms(0, 2.2 * up, -1.57 * up).elbows(0.9 * up, 0.9 * up).rightLeg(1.1 * up, 0.4 * up).knees(1.7 * up, 0).up(1.5 * up).head(-0.2 * up, 0, 0);
        });
        add(Kind.TRICK, "star_jump", "Star Jumps", 0, new Tune(2, "bit", 2, false, "1...5...", "1", ".", "k...s..."), (p, b, t) -> {
            p.bothHands(Pose.OPEN, 1);
            double open = bounce(b / 2);
            p.arms(0, 0.15 + 2.6 * open, 0).legs(0, 0.05 + 0.5 * open).squat(0.35 * (1 - bounce(b))).up(5 * bounce(b));
        });
        add(Kind.TRICK, "push_ups", "Push-ups", 0, new Tune(3, "bass", 0, false, "1...5...", "1", ".", "k...h..."), (p, b, t) -> {
            p.bothHands(Pose.FIST, 1);
            double down = (1 - Math.cos(PI * b)) / 2;
            // Hands and toes stay on the ground
            p.tumble(1.12 + 0.24 * down, 0, 0).up(2).arms(1.32 - 1.01 * down, 0.1, -0.1).elbows(1.67 * down, 1.67 * down).head(-0.5, 0, 0);
        });
        add(Kind.TRICK, "head_spin", "Head Spin", 0, new Tune(2, "didgeridoo", 5, true, "1.1.4.3.1.1.5.4.", "1", "x...x...", "k.h.s.hhk.k.s.h."), (p, b, t) ->
                p.tumble(PI, 0, 16).spin(PI * b).arms(0.4, 1.2, 0).rightLeg(0.3 * wave(b, 2), 0.6).leftLeg(-0.3 * wave(b, 2), 0.6).knees(0.7 + 0.7 * wave(b, 2), 0.7 - 0.7 * wave(b, 2)).elbows(1, 1));
        add(Kind.TRICK, "hand_stand", "Handstand", 0, new Tune(3, "xylophone", 0, false, "1.3.5.3.4.3.2...", "14", "x...", "k.h."), (p, b, t) -> {
            p.bothHands(Pose.OPEN, 1);
            double s = wave(b, 2);
            p.tumble(PI, 0.06 * s, 16).up(4).right(PI, -0.1, 0).left(PI, -0.1, 0).head(-0.5, 0, 0).rightLeg(0.35 * s, 0.05).leftLeg(-0.35 * s, 0.05);
        });
        add(Kind.TRICK, "levitate", "Levitate", 0, new Tune(4, "chime", 7, false, "1...5...8...5...2...6...9...6...", "1425", "x.......", "."), (p, b, t) ->
                p.up(9 + 2.5 * wave(b, 4)).legs(1.45, 0.6).knees(2, 2).arms(0.35, 0.35, 0.1).elbows(0.9, 0.9).head(0.15, 0, 0).spin(PI * b / 8));
        add(Kind.TRICK, "timber", "Timber!", 60, Tune.sound(3, "flute", 0, "8.7.6.5.4.3.2.1.....", "................b..."), (p, b, t) -> {
            double fall = Math.pow(Math.clamp((t - 0.25) / 0.45, 0, 1), 2.2) * (1 - ramp(t, 0.9, 1));
            p.tumble(-1.57 * fall, 0, 0).up(2 * fall).arms(0, 0.12 + 1.2 * ramp(t, 0.7, 0.74) * (1 - ramp(t, 0.9, 1)), 0).body(0, 0, 0.06 * wave(t, 0.12) * (1 - ramp(t, 0.2, 0.3)));
        });
        add(Kind.TRICK, "moon_jump", "Moon Jump", 40, Tune.sound(2, "bell", 5, "1.2.3.4.5.6.7.8.7.5.3.1", "k......................k"), (p, b, t) -> {
            double air = Math.sin(PI * Math.clamp((t - 0.12) / 0.76, 0, 1));
            double crouch = hold(t, 0, 0.08, 0.1, 0.16) + hold(t, 0.86, 0.9, 0.93, 1);
            p.up(30 * air).rightLeg(0.8 * air, 0.05).leftLeg(-0.2 * air, 0.05).knees(1.1 * air, 0.9 * air).squat(0.75 * crouch);
            p.arms(0, 0.3 + 1.5 * air, -1.57 * air).elbows(0.6 * air, 0.6 * air).head(-0.3 * air, 0, 0);
        });
    }

    private static void moods() {
        add(Kind.MOOD, "wave", "Wave", 40, Tune.sound(3, "bell", 5, "5..8..5..8", "."), (p, b, t) -> {
            p.rightHand(Pose.OPEN, hold(t, 0, 0.12, 0.88, 1));
            double up = hold(t, 0, 0.12, 0.88, 1);
            p.right(0, 1.7 * up, -1.57 * up).elbows(up * (1.1 + 0.5 * wave(t, 0.25)), 0).head(0, 0, -0.15 * up).body(0, 0, -0.05 * up);
        });
        add(Kind.MOOD, "clap", "Clap", 0, new Tune(2, "harp", 0, false, ".", "1", ".", "s...s...s.s.s..."), (p, b, t) -> {
            p.bothHands(Pose.FLAT, 1);
            double open = bounce(b);
            p.arms(0.6, 0.1, 0.62 - 0.55 * open).elbows(1.1, 1.1).head(0.05, 0, 0.08 * wave(b, 4)).up(0.4 * open);
        });
        add(Kind.MOOD, "salute", "Salute", 40, Tune.sound(2, "trumpet", 0, "1.1.5...8", "s.s.s...k"), (p, b, t) -> {
            p.rightHand(Pose.FLAT, 1);
            double up = hold(t, 0, 0.15, 0.8, 0.95);
            p.right(1.35 * up, 0.55 * up, 0.35 * up).elbows(1.6 * up, 0).body(-0.05 * up, 0, 0).head(-0.05 * up, 0, 0);
        });
        add(Kind.MOOD, "bow", "Bow", 44, Tune.sound(4, "harp", 0, "5.4.3.2.1", "."), (p, b, t) -> {
            p.bothHands(Pose.FLAT, 1);
            double down = hold(t, 0.05, 0.35, 0.6, 0.95);
            p.body(0.95 * down, 0, 0).head(0.25 * down, 0, 0).right(0.3 * down, 0.1, 1.2 * down).left(-0.7 * down, 0.3 * down, 0).elbows(1.55 * down, 0.4 * down).leftLeg(-0.3 * down, 0);
        });
        add(Kind.MOOD, "face_palm", "Facepalm", 50, Tune.sound(4, "bass", 5, "..3.2.1", "..s"), (p, b, t) -> {
            p.rightHand(Pose.OPEN, 0.7);
            double up = hold(t, 0.03, 0.17, 0.85, 1);
            p.right(1.45 * up, 0, 0.62 * up).elbows(1.35 * up, 0).head(0.5 * up, 0.18 * wave(t, 0.3) * hold(t, 0.25, 0.35, 0.75, 0.85), 0).body(0.15 * up, 0, 0);
        });
        add(Kind.MOOD, "shrug", "Shrug", 36, Tune.sound(3, "banjo", 0, "3.4.2", "."), (p, b, t) -> {
            p.bothHands(Pose.OPEN, hold(t, 0.05, 0.25, 0.7, 0.95));
            double up = hold(t, 0.05, 0.25, 0.7, 0.95);
            p.arms(0.1 * up, 0.35 * up, -0.75 * up).elbows(1.6 * up, 1.6 * up).head(0, 0, 0.3 * up).body(-0.05 * up, 0, 0);
        });
        add(Kind.MOOD, "point", "Over There", 40, Tune.sound(3, "pling", 5, "5.8", "."), (p, b, t) -> {
            p.rightHand(Pose.POINTING, 1);
            double up = hold(t, 0, 0.12, 0.85, 1);
            p.right((1.57 + 0.12 * wave(t, 0.25)) * up, 0, 0).body(0.08 * up, 0.35 * up, 0).head(0, -0.3 * up, 0).rightLeg(0.3 * up, 0).leftLeg(-0.25 * up, 0);
        });
        add(Kind.MOOD, "flex", "Flex", 60, Tune.sound(3, "guitar", 0, "1.1.5...1.1.6...8", "k...s...k...s...k"), (p, b, t) -> {
            p.bothHands(Pose.FIST, hold(t, 0, 0.1, 0.9, 1));
            double up = hold(t, 0, 0.1, 0.9, 1);
            double other = ramp(t, 0.45, 0.55);
            // One fist up, the other one down, and then the other way around
            p.right(0, 1.5 * up, up * (1.57 - 3.14 * (1 - other))).left(0, 1.5 * up, up * (1.57 - 3.14 * other)).elbows(1.75 * up, 1.75 * up);
            p.body(-0.1 * up, (0.35 - 0.7 * other) * up, 0).head(0, (0.7 * other - 0.35) * up, 0).legs(0, 0.2 * up).up(0.5 * up * bounce(t * 8));
        });
        add(Kind.MOOD, "cry", "Cry", 0, new Tune(4, "flute", 5, true, "5.4.3...4.3.2...", "14", "x.......", "."), (p, b, t) -> {
            p.bothHands(Pose.FIST, 0.8);
            double sob = bounce(b * 2);
            p.arms(1.4, 0, 0.55).elbows(1.3 + 0.08 * sob, 1.3 + 0.08 * sob).head(0.45 + 0.1 * sob, 0, 0).body(0.3 + 0.06 * sob, 0, 0).legs(0, 0.05);
        });
        add(Kind.MOOD, "laugh", "Laugh", 60, Tune.sound(2, "xylophone", 7, "8.7.8.7.....8.7.8.7.....6.5.6.5.", "."), (p, b, t) -> {
            double on = hold(t, 0, 0.1, 0.9, 1);
            double shake = wave(t, 0.09);
            p.body((-0.2 + 0.08 * shake) * on, 0, 0).head((-0.35 + 0.12 * shake) * on, 0, 0.1 * on).arms(0.35 * on, 0.15 * on, 1.05 * on).elbows(1.5 * on, 1.5 * on).squat(0.15 * on).up(0.5 * on * Math.abs(shake));
        });
        add(Kind.MOOD, "think", "Hmm", 0, new Tune(4, "bass", 0, false, "1...3...2.......", "1", ".", "h...h..."), (p, b, t) -> {
            p.rightHand(Pose.POINTING, 0.9).leftHand(Pose.FIST, 0.6);
            p.right(0.95, 0, 0.5).left(0.45, 0.05, 1.15).elbows(1.75, 1.5).head(0.1, 0.25 * snap(b, 8), 0.15).hips(0.8 * wave(b, 8), 0).rightLeg(0.12 * bounce(b), 0.05);
        });
        add(Kind.MOOD, "nod", "Yes", 24, Tune.sound(3, "bell", 7, "1.5", "."), (p, b, t) ->
                p.head(0.4 * hold(t, 0, 0.1, 0.9, 1) * Math.sin(6 * PI * t), 0, 0));
        add(Kind.MOOD, "no_way", "No Way", 30, Tune.sound(3, "bass", 7, "5.1", "."), (p, b, t) -> {
            double on = hold(t, 0, 0.15, 0.85, 1);
            p.head(0.1 * on, 0.6 * on * Math.sin(6 * PI * t), 0).right(0.35 * on, 0.05 * on, 1.15 * on).left(0.6 * on, 0.05 * on, 1.15 * on).elbows(1.5 * on, 1.5 * on);
        });
        add(Kind.MOOD, "blow_kiss", "Blow a Kiss", 40, Tune.sound(3, "chime", 5, "..5..8.a", "."), (p, b, t) -> {
            p.rightHand(Pose.FLAT, 1);
            double to = hold(t, 0, 0.2, 0.35, 0.5);
            double out = hold(t, 0.35, 0.55, 0.8, 1);
            p.right(1.4 * to + 1.5 * out, 0.1 * out, 0.6 * to - 0.3 * out).elbows(1.25 * to, 0).knees(0, 0.6 * out).head(0.1 * to - 0.15 * out, 0, -0.15 * out).body(0.1 * out, 0, 0).leftLeg(-0.5 * out, 0);
        });
        add(Kind.MOOD, "thumbs_up", "Thumbs Up", 44, Tune.sound(2, "bell", 5, "..1.5.8", "..s"), (p, b, t) -> {
            double up = hold(t, 0, 0.15, 0.85, 1);
            double push = hold(t, 0.15, 0.25, 0.3, 0.4);
            p.right((0.75 + 0.35 * push) * up, 0.1 * up, 0.1 * up).elbows((0.95 - 0.35 * push) * up, 0.15).rightHand(Pose.THUMB, up);
            p.head(0.18 * wave(t, 0.3) * hold(t, 0.3, 0.4, 0.7, 0.8), 0, 0.12 * up).body(0.05 * up, 0, 0);
        });
        add(Kind.MOOD, "peace", "Peace", 50, Tune.sound(3, "chime", 7, "1.3.5.8", "."), (p, b, t) -> {
            double up = hold(t, 0, 0.15, 0.85, 1);
            p.right(0.15 * up, 1.05 * up, -1.45 * up).elbows((2 + 0.12 * wave(t, 0.35)) * up, 0.2).rightHand(Pose.PEACE, up);
            p.head(0, 0.15 * up, 0.2 * up).body(0, 0, 0.08 * up).hips(1.2 * up, 0).leftLeg(0.1 * up, 0.15 * up);
        });
        add(Kind.MOOD, "rock_on", "Rock On", 0, new Tune(2, "guitar", 0, true, "1.1.4.1.5.1.4.3.", "1161", "x.x.x.x.", "k.h.s.h."), (p, b, t) -> {
            double nod = bounce(b);
            p.right(0, 1.5 + 0.15 * nod, -1.57).left(0.3, 0.2, 0.4).elbows(1.5 + 0.2 * nod, 1.2).rightHand(Pose.HORNS, 1).leftHand(Pose.FIST, 1);
            p.head(0.5 * nod, 0, 0).body(0.12 * nod, 0.15, 0).legs(0, 0.18).squat(0.15 * nod);
        });
        add(Kind.MOOD, "count_to_five", "Count to Five", 84, Tune.sound(2, "xylophone", 0, "......1.....2.....3.....4.....5......8", "."), (p, b, t) -> {
            double up = hold(t, 0, 0.08, 0.92, 1);
            float[] shape = Pose.FIST.clone();
            int[] order = {1, 2, 3, 4, 0}; // the thumb comes last
            for (int i = 0; i < 5; i++) {
                int finger = order[i];
                shape[finger] += (Pose.OPEN[finger] - shape[finger]) * (float) ramp(t, 0.13 + i * 0.143, 0.17 + i * 0.143);
            }
            shape[5] = Pose.OPEN[5] * 0.7f;
            p.right(0.1 * up, 1.2 * up, -1.5 * up).elbows(1.85 * up, 0.15).rightHand(shape, up).head(0.05 * up, 0.35 * up, 0);
        });
        add(Kind.MOOD, "high_five", "High Five", 36, Tune.sound(2, "bit", 0, "......8", "......s"), (p, b, t) -> {
            p.rightHand(Pose.OPEN, 1);
            double back = hold(t, 0, 0.2, 0.25, 0.38);
            double hit = hold(t, 0.25, 0.38, 0.75, 1);
            p.right(0, 1.45 * (back + hit), -1.57 * (back + hit)).elbows(1.3 * back + 1.45 * hit, 0.2).body(0.2 * hit - 0.1 * back, 0.75 * hit - 0.35 * back, 0).head(0, 0.3 * back - 0.6 * hit, 0).rightLeg(0.25 * hit, 0).leftLeg(-0.2 * hit, 0);
        });
        add(Kind.MOOD, "sit", "Sit Down", 0, Tune.SILENT, (p, b, t) ->
                p.legs(1.9, 0.15).knees(0.8, 0.8).arms(-0.35, 0.25, 0).body(-0.1, 0, 0).head(0.05 * wave(b, 8), 0.25 * wave(b, 16), 0));
        add(Kind.MOOD, "nap", "Nap", 0, new Tune(5, "harp", 0, false, "5...3...1.......4...2...1.......", "14", ".", "."), (p, b, t) ->
                p.tumble(-1.57, 0, 0).up(2).arms(PI - 0.35, 0.35, 0).rightLeg(0.05, 0.1).leftLeg(0.05 * wave(b, 4), 0.1).head(0.1 + 0.04 * wave(b, 4), 0, 0.1));
        add(Kind.MOOD, "scared", "Scared", 50, Tune.sound(2, "bit", 3, "c.b.c.b.c.b.c.b.c.b.c", "."), (p, b, t) -> {
            p.bothHands(Pose.CLAW, 1.3);
            double on = hold(t, 0, 0.08, 0.9, 1);
            double shake = wave(t, 0.05);
            p.arms(1.3 * on, 0.05, 0.5 * on).elbows(1.4 * on, 1.4 * on).body(0.3 * on, 0.05 * shake * on, 0).head(0.2 * on, 0.08 * shake * on, 0).hips(0.4 * shake * on, -1 * on).legs(0, 0.05).squat(0.3 * on);
        });
        add(Kind.MOOD, "victory", "Victory", 60, Tune.sound(2, "trumpet", 0, "1.1.1.5.....3.5.8", "k.k.k.s.....s.s.b"), (p, b, t) -> {
            p.bothHands(Pose.PEACE, 1);
            double up = hold(t, 0, 0.12, 0.9, 1);
            p.arms(0, 2.55 * up, 0).up(6 * up * bounce(t * 5)).legs(0, 0.15 * up).squat(0.4 * up * (1 - bounce(t * 5))).head(-0.35 * up, 0, 0);
        });
        add(Kind.MOOD, "stretch", "Stretch", 60, Tune.sound(4, "didgeridoo", 0, "1.2.3.5...3.2.1", "."), (p, b, t) -> {
            p.bothHands(Pose.FIST, 1);
            double up = hold(t, 0, 0.2, 0.85, 1);
            p.arms(UP * up, -0.1 * up, 0).body(-0.1 * up, 0, 0.4 * up * wave(t - 0.2, 0.6) * hold(t, 0.2, 0.3, 0.75, 0.85)).head(-0.2 * up, 0, 0);
        });
    }
}
