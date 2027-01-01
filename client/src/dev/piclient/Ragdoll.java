package dev.piclient;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import org.joml.Quaterniond;
import org.joml.Quaternionf;
import org.joml.Vector3d;

/**
 * A body of ten stiff parts that hang together at neck, shoulders, elbows, hips and knees, with weight and real joints, and
 * with loose fingers. Distances are in blocks: x to the right of the screen, y up from the floor, z towards you. In a world
 * they are those of the world. Knows nothing about the game.
 */
final class Ragdoll {
    /** A pixel of the skin, in blocks. */
    static final double PIXEL = 0.9375 / 16;
    private static final double GRAVITY = 22;
    private static final double STEP = 1 / 240.0;
    private static final double FASTEST = 26;
    private static final double SPIN = 26;
    private static final int TORSO = 0;
    private static final int HEAD = 1;
    private static final int[] FOREARMS = {6, 7}; // right and left
    private static final double FOLDED = 2.2; // how far an elbow or knee can bend

    /** A solid piece of the world. */
    record Box(double x0, double y0, double z0, double x1, double y1, double z1) {
        boolean has(double x, double y, double z) {
            return x > x0 && x < x1 && y > y0 && y < y1 && z > z0 && z < z1;
        }

        /** Negative: how deep it is in there. */
        private double away(Vector3d p) {
            double x = Math.max(x0 - p.x, p.x - x1);
            double y = Math.max(y0 - p.y, p.y - y1);
            double z = Math.max(z0 - p.z, p.z - z1);
            return Math.max(x, Math.max(y, z));
        }
    }

    /** One part. Its place is that of its middle. */
    private static final class Part {
        final double light; // one divided by the mass
        final double nimble; // the same for turning
        final Vector3d half;
        final Vector3d rest; // the middle while standing, from the feet
        final Vector3d at = new Vector3d();
        final Vector3d before = new Vector3d();
        final Vector3d speed = new Vector3d();
        final Quaterniond turn = new Quaterniond();
        final Quaterniond turnBefore = new Quaterniond();
        final Vector3d spin = new Vector3d();

        Part(double mass, double hx, double hy, double hz, double x, double y) {
            half = new Vector3d(hx, hy, hz).mul(PIXEL);
            light = 1 / mass;
            nimble = 1 / (mass * (half.lengthSquared() * 0.55));
            rest = new Vector3d(x * PIXEL, (24 - y) * PIXEL, 0);
        }
    }

    /**
     * on: the part that this one hangs from. axis: where it points in the middle of its room, seen from there. most: how far
     * from that it can go. Without an axis it is an elbow or knee, which only bends one way: to the front (-1) or back (1).
     */
    private record Joint(int part, int on, Vector3d onOther, Vector3d onPart, Vector3d axis, Vector3d own, double most, int way) {}

    private final Part[] parts = {
        new Part(4, 4, 6, 2, 0, 6), new Part(1.7, 4, 4, 4, 0, -4),
        new Part(0.55, 2, 3, 2, -6, 3), new Part(0.55, 2, 3, 2, 6, 3),
        new Part(0.9, 2, 3, 2, -1.9, 15), new Part(0.9, 2, 3, 2, 1.9, 15),
        new Part(0.5, 2, 3, 2, -6, 9), new Part(0.5, 2, 3, 2, 6, 9),
        new Part(0.75, 2, 3, 2, -1.9, 21), new Part(0.75, 2, 3, 2, 1.9, 21),
    };
    private final Joint[] joints = {
        joint(HEAD, 0, 0, new Vector3d(0, 1, 0.12), 1, 0.75),
        joint(2, -5, 2, new Vector3d(-0.6, -0.65, 0.35), -1, 1.75), joint(3, 5, 2, new Vector3d(0.6, -0.65, 0.35), -1, 1.75),
        joint(4, -1.9, 12, new Vector3d(-0.2, -0.85, 0.4), -1, 0.95), joint(5, 1.9, 12, new Vector3d(0.2, -0.85, 0.4), -1, 0.95),
        hinge(6, 2, -6, 6, -1), hinge(7, 3, 6, 6, -1), hinge(8, 4, -1.9, 18, 1), hinge(9, 5, 1.9, 18, 1),
    };
    private final double[][] fingers = new double[2][Pose.RELAXED.length];
    private final double[][] flick = new double[2][Pose.RELAXED.length]; // how fast they move
    private final Vector3d[] drift = {new Vector3d(), new Vector3d()}; // the speed of each hand, a bit late
    private List<Box> world; // null on the stage of the title screen
    private boolean touches;
    private final Vector3d hand = new Vector3d();
    private final Vector3d grip = new Vector3d();
    private int gripped = -1;
    private double left;
    private double calm; // seconds without much going on

    private Joint joint(int part, double x, double y, Vector3d axis, double own, double most) {
        Vector3d pivot = new Vector3d(x * PIXEL, (24 - y) * PIXEL, 0);
        return new Joint(part, TORSO, new Vector3d(pivot).sub(parts[TORSO].rest), new Vector3d(pivot).sub(parts[part].rest), axis.normalize(), new Vector3d(0, own, 0), most, 0);
    }

    private Joint hinge(int part, int on, double x, double y, int way) {
        Vector3d pivot = new Vector3d(x * PIXEL, (24 - y) * PIXEL, 0);
        return new Joint(part, on, new Vector3d(pivot).sub(parts[on].rest), new Vector3d(pivot).sub(parts[part].rest), null, null, FOLDED, way);
    }

    /** Stands at x, with the feet at this height, turned around its own axis. */
    void stand(double x, double feet, double turned) {
        stand(x, feet, 0, turned);
    }

    void stand(double x, double feet, double z, double turned) {
        for (Part p : parts) {
            p.turn.rotationY(turned);
            p.turn.transform(p.rest, p.at).add(x, feet, z);
            p.speed.zero();
            p.spin.zero();
        }
        for (int i = 0; i < 2; i++) {
            for (int f = 0; f < fingers[i].length; f++) {
                fingers[i][f] = Pose.RELAXED[f];
            }
            Arrays.fill(flick[i], 0);
            drift[i].zero();
        }
        gripped = -1;
        left = calm = 0;
    }

    /** What is solid around it from now on. Wakes up if that is something new. */
    void world(List<Box> boxes) {
        if (!boxes.equals(world)) {
            world = boxes;
            calm = 0;
        }
    }

    /** Pulled along as a whole. */
    void drag(double vx, double vy, double vz) {
        for (Part p : parts) {
            p.speed.add(vx, vy, vz);
        }
        calm = 0;
    }

    /** Knocked over: the head goes first. */
    void hit(double vx, double vy, double vz) {
        for (Part p : parts) {
            double high = 0.5 + p.rest.y / (24 * PIXEL);
            p.speed.add(vx * high, vy, vz * high);
        }
        calm = 0;
    }

    /** Takes over where the parts are. */
    void copy(Ragdoll from) {
        for (int i = 0; i < parts.length; i++) {
            parts[i].at.set(from.parts[i].at);
            parts[i].turn.set(from.parts[i].turn);
        }
        for (int i = 0; i < 2; i++) {
            System.arraycopy(from.fingers[i], 0, fingers[i], 0, fingers[i].length);
        }
    }

    /** Between two others: 0 is a, 1 is b. */
    void between(Ragdoll a, Ragdoll b, double much) {
        for (int i = 0; i < parts.length; i++) {
            a.parts[i].turn.slerp(b.parts[i].turn, much, parts[i].turn);
        }
        // Arms and legs stay at their joints on the way
        a.parts[TORSO].at.lerp(b.parts[TORSO].at, much, parts[TORSO].at);
        for (Joint j : joints) {
            Part p = parts[j.part];
            Vector3d pivot = parts[j.on].turn.transform(j.onOther, new Vector3d()).add(parts[j.on].at);
            pivot.sub(p.turn.transform(j.onPart, new Vector3d()), p.at);
        }
        for (int i = 0; i < 2; i++) {
            for (int f = 0; f < fingers[i].length; f++) {
                fingers[i][f] = a.fingers[i][f] + (b.fingers[i][f] - a.fingers[i][f]) * much;
            }
        }
        double deepest = lowest();
        if (world == null && deepest < 0) {
            for (Part p : parts) {
                p.at.y -= deepest;
            }
        }
    }

    double x() {
        return parts[TORSO].at.x;
    }

    double z() {
        return parts[TORSO].at.z;
    }

    /** In blocks per second, the chest. */
    double speed() {
        return parts[TORSO].speed.length();
    }

    /** The middle of the chest. */
    double y() {
        return parts[TORSO].at.y;
    }

    /** How far the chest is tipped to the left. */
    double tilt() {
        Vector3d up = parts[TORSO].turn.transform(new Vector3d(0, 1, 0));
        return Math.atan2(-up.x, up.y);
    }

    boolean calm() {
        return calm > 0.45;
    }

    boolean held() {
        return gripped >= 0;
    }

    private static double reach(Part p, Vector3d axis) {
        return Math.abs(p.turn.transform(new Vector3d(1, 0, 0)).dot(axis)) * p.half.x + Math.abs(p.turn.transform(new Vector3d(0, 1, 0)).dot(axis)) * p.half.y
                + Math.abs(p.turn.transform(new Vector3d(0, 0, 1)).dot(axis)) * p.half.z;
    }

    private double lowest() {
        double lowest = 9;
        for (Part p : parts) {
            lowest = Math.min(lowest, p.at.y - reach(p, new Vector3d(0, 1, 0)));
        }
        return lowest;
    }

    /** The part at this place of the screen, or the nearest one within a few pixels, or -1. */
    int at(double x, double y) {
        int best = -1;
        double nearest = 0.1;
        for (int i = 0; i < parts.length; i++) {
            Vector3d in = parts[i].turn.transformInverse(new Vector3d(x, y, parts[i].at.z).sub(parts[i].at));
            double away = Math.hypot(Math.max(0, Math.abs(in.x) - parts[i].half.x), Math.max(0, Math.abs(in.y) - parts[i].half.y));
            if (away < nearest) {
                nearest = away;
                best = i;
            }
        }
        return best;
    }

    void grab(double x, double y) {
        int part = at(x, y);
        gripped = part < 0 ? TORSO : part;
        Part p = parts[gripped];
        hand.set(x, y, p.at.z);
        p.turn.transformInverse(new Vector3d(hand).sub(p.at), grip);
        grip.set(Math.clamp(grip.x, -p.half.x, p.half.x), Math.clamp(grip.y, -p.half.y, p.half.y), Math.clamp(grip.z, -p.half.z, p.half.z));
        calm = 0;
    }

    void drop() {
        gripped = -1;
        calm = 0;
    }

    void push(double vx, double vy) {
        for (Part p : parts) {
            p.speed.add(vx, vy, 0);
        }
    }

    /** toX and toY: where the hand is that holds it. */
    void move(double seconds, double toX, double toY, double wide, double high) {
        left += seconds;
        while (left >= STEP) {
            left -= STEP;
            step(toX, toY, wide, high);
        }
    }

    private void step(double toX, double toY, double wide, double high) {
        for (Part p : parts) {
            p.before.set(p.at);
            p.turnBefore.set(p.turn);
            p.speed.y -= GRAVITY * STEP;
            p.speed.mul(1 - 0.25 * STEP);
            p.spin.mul(1 - 1.6 * STEP);
            p.at.fma(STEP, p.speed);
            turn(p, new Vector3d(p.spin).mul(STEP));
        }
        if (gripped >= 0) {
            double follow = 1 - Math.exp(-26 * STEP);
            hand.x += (toX - hand.x) * follow;
            hand.y += (Math.max(0.05, toY) - hand.y) * follow;
            hand.z += (0.35 - hand.z) * 4 * STEP;
        }
        List<List<Box>> near = new ArrayList<>();
        if (world != null) {
            for (Part p : parts) {
                double reach = p.half.length() + 0.1;
                near.add(world.stream().filter(b -> b.away(p.at) < reach).toList());
            }
        }
        touches = false;
        // Several rounds, or a hard shake would pull the arms out
        for (int round = 0; round < 8; round++) {
            if (gripped >= 0) {
                Part p = parts[gripped];
                Vector3d arm = p.turn.transform(grip, new Vector3d());
                Vector3d off = new Vector3d(hand).sub(p.at).sub(arm);
                pull(p, arm, off, null, null);
            }
            for (Joint j : joints) {
                Part a = parts[j.on];
                Part b = parts[j.part];
                Vector3d ra = a.turn.transform(j.onOther, new Vector3d());
                Vector3d rb = b.turn.transform(j.onPart, new Vector3d());
                Vector3d off = new Vector3d(b.at).add(rb).sub(a.at).sub(ra);
                pull(a, ra, off, b, rb);
                bend(a, b, j);
            }
            for (int i = 0; i < parts.length; i++) {
                if (world == null) {
                    walls(parts[i], wide, high);
                } else if (!near.get(i).isEmpty()) {
                    blocks(parts[i], near.get(i));
                }
            }
        }
        muscles();
        double most = 0;
        for (Part p : parts) {
            p.at.sub(p.before, p.speed).div(STEP);
            Quaterniond by = new Quaterniond(p.turn).mul(new Quaterniond(p.turnBefore).conjugate());
            p.spin.set(by.x, by.y, by.z).mul((by.w < 0 ? -2 : 2) / STEP);
            limit(p.speed, FASTEST);
            limit(p.spin, SPIN);
            most = Math.max(most, p.speed.length() + p.spin.length() * 0.12);
        }
        fingers();
        calm = gripped < 0 && most < 0.9 && (world == null ? lowest() < 0.05 : touches) ? calm + STEP : 0;
    }

    /** They hang open, fly out when the hand turns back, and close when it is pulled along. Each one a bit later than the last. */
    private void fingers() {
        for (int i = 0; i < 2; i++) {
            Part p = parts[FOREARMS[i]];
            Vector3d pull = new Vector3d(drift[i]).sub(p.speed).mul(12); // the opposite of how the hand gets faster
            drift[i].fma(-STEP, pull);
            pull.y -= GRAVITY;
            double in = p.turn.transform(new Vector3d(i == 0 ? 1 : -1, 0, 0)).dot(pull) / GRAVITY; // towards the palm
            double much = Math.clamp(in, -2, 2);
            for (int f = 0; f < fingers[i].length; f++) {
                boolean thumb = f == 0;
                boolean between = f == fingers[i].length - 1;
                double least = thumb ? -0.4 : 0;
                double most = between ? 0.24 : thumb ? 0.9 : 1.45;
                double to = Math.clamp(Pose.RELAXED[f] + (between ? 0.1 * Math.abs(much) : much * (thumb ? 0.3 : 0.5)), least, most);
                double stiff = 17 - 1.6 * f;
                flick[i][f] += (stiff * stiff * (to - fingers[i][f]) - 0.7 * stiff * flick[i][f]) * STEP;
                double next = fingers[i][f] + flick[i][f] * STEP;
                fingers[i][f] = Math.clamp(next, least, most);
                if (next != fingers[i][f]) {
                    flick[i][f] = 0;
                }
            }
        }
    }

    private static void limit(Vector3d v, double most) {
        double length = v.length();
        if (length > most) {
            v.mul(most / length);
        }
    }

    /** By this many radians around the direction of the arrow. */
    private static void turn(Part p, Vector3d by) {
        Quaterniond more = new Quaterniond(by.x, by.y, by.z, 0).mul(p.turn);
        p.turn.set(p.turn.x + more.x / 2, p.turn.y + more.y / 2, p.turn.z + more.z / 2, p.turn.w + more.w / 2).normalize();
    }

    /** Moves a by off at one of its points, and b against it. The heavier one moves less. */
    private static void pull(Part a, Vector3d onA, Vector3d off, Part b, Vector3d onB) {
        double length = off.length();
        if (length < 1e-9) {
            return;
        }
        Vector3d way = new Vector3d(off).div(length);
        Vector3d leverA = new Vector3d(onA).cross(way);
        double ease = a.light + leverA.lengthSquared() * a.nimble;
        Vector3d leverB = null;
        if (b != null) {
            leverB = new Vector3d(onB).cross(way);
            ease += b.light + leverB.lengthSquared() * b.nimble;
        }
        double much = length / ease;
        a.at.fma(much * a.light, way);
        turn(a, leverA.mul(much * a.nimble));
        if (b != null) {
            b.at.fma(-much * b.light, way);
            turn(b, leverB.mul(-much * b.nimble));
        }
    }

    /** Turns both so that b is by this much further around the arrow. */
    private static void twist(Part a, Part b, Vector3d by) {
        double all = a.nimble + b.nimble;
        turn(b, new Vector3d(by).mul(b.nimble / all));
        turn(a, new Vector3d(by).mul(-a.nimble / all));
    }

    /** How far b is turned against a around the axis of an elbow or knee. */
    private static double bent(Part a, Part b) {
        Quaterniond from = new Quaterniond(a.turn).conjugate().mul(b.turn);
        return Math.IEEEremainder(2 * Math.atan2(from.x, from.w), 2 * Math.PI);
    }

    /** An arm can't go through the back, and a knee not over the shoulder. */
    private static void bend(Part a, Part b, Joint j) {
        if (j.axis == null) {
            Vector3d side = a.turn.transform(new Vector3d(1, 0, 0));
            Vector3d off = b.turn.transform(new Vector3d(1, 0, 0)).cross(side);
            if (off.lengthSquared() > 1e-12) {
                twist(a, b, off);
            }
            double bent = bent(a, b) * j.way;
            double wrong = bent < 0 ? -bent : bent > j.most ? j.most - bent : 0;
            if (wrong != 0) {
                twist(a, b, a.turn.transform(new Vector3d(1, 0, 0)).mul(Math.clamp(wrong, -0.3, 0.3) * j.way));
            }
            return;
        }
        if (j.part != HEAD) { // or the knee would look to the back
            Quaterniond from = new Quaterniond(a.turn).conjugate().mul(b.turn);
            double around = Math.IEEEremainder(2 * Math.atan2(from.y, from.w), 2 * Math.PI);
            double most = j.part < 4 ? 1.2 : 0.6;
            if (Math.abs(around) > most) {
                twist(a, b, b.turn.transform(new Vector3d(0, 1, 0)).mul(Math.clamp(Math.copySign(most, around) - around, -0.05, 0.05)));
            }
        }
        Vector3d middle = a.turn.transform(j.axis, new Vector3d());
        Vector3d now = b.turn.transform(j.own, new Vector3d());
        double angle = Math.acos(Math.clamp(middle.dot(now), -1, 1));
        if (angle <= j.most) {
            return;
        }
        Vector3d around = new Vector3d(now).cross(middle);
        if (around.lengthSquared() > 1e-9) {
            twist(a, b, around.normalize().mul(Math.min(angle - j.most, 0.3)));
        }
    }

    /** Nobody is quite limp: every joint goes back to its usual place a little, and the face turns to you. */
    private void muscles() {
        for (Joint j : joints) {
            Part a = parts[j.on];
            Part b = parts[j.part];
            Quaterniond off = new Quaterniond(a.turn).mul(new Quaterniond(b.turn).conjugate());
            Vector3d by = new Vector3d(off.x, off.y, off.z).mul(off.w < 0 ? -2 : 2);
            twist(a, b, by.mul((j.part == HEAD ? 5 : 0.9) * STEP * 0.12));
        }
        if (world != null) {
            return;
        }
        Vector3d front = parts[TORSO].turn.transform(new Vector3d(0, 0, 1));
        Vector3d around = front.cross(new Vector3d(0, 0, 1), new Vector3d());
        turn(parts[TORSO], around.mul(0.012 * STEP * 10));
    }

    private void walls(Part p, double wide, double high) {
        for (int i = 0; i < 8; i++) {
            Vector3d arm = p.turn.transform(new Vector3d((i & 1) == 0 ? p.half.x : -p.half.x, (i & 2) == 0 ? p.half.y : -p.half.y, (i & 4) == 0 ? p.half.z : -p.half.z));
            Vector3d at = new Vector3d(p.at).add(arm);
            if (at.y < 0) {
                // Also holds on to the floor
                Vector3d was = new Quaterniond(p.turn).conjugate().transform(arm, new Vector3d());
                p.turnBefore.transform(was).add(p.before);
                Vector3d off = new Vector3d(was.x - at.x, 0, was.z - at.z);
                double rub = Math.min(1, 0.7 * -at.y / Math.max(1e-9, off.length()));
                pull(p, arm, new Vector3d(off.x * rub, -at.y, off.z * rub), null, null);
            } else if (at.y > high && gripped < 0) {
                pull(p, arm, new Vector3d(0, high - at.y, 0), null, null);
            }
            if (Math.abs(at.x) > wide) {
                pull(p, arm, new Vector3d(Math.copySign(wide, at.x) - at.x, 0, 0), null, null);
            }
            if (Math.abs(at.z) > 0.9) {
                pull(p, arm, new Vector3d(0, 0, Math.copySign(0.9, at.z) - at.z), null, null);
            }
        }
    }

    /** The same with real blocks. Each point goes back out where that is the shortest, but never into the next block. */
    private void blocks(Part p, List<Box> near) {
        for (int i = 0; i < 12; i++) {
            Vector3d arm = p.turn.transform(new Vector3d((i & 1) == 0 ? p.half.x : -p.half.x, p.half.y * (i / 4 - 1), (i & 2) == 0 ? p.half.z : -p.half.z));
            Vector3d at = new Vector3d(p.at).add(arm);
            for (Box box : near) {
                if (!box.has(at.x, at.y, at.z)) {
                    continue;
                }
                Vector3d out = out(at, box, near);
                touches = true;
                // Also holds on to it
                Vector3d was = new Quaterniond(p.turn).conjugate().transform(arm, new Vector3d());
                p.turnBefore.transform(was).add(p.before).sub(at);
                double deep = out.length();
                if (deep > 1e-9) {
                    Vector3d way = new Vector3d(out).div(deep);
                    was.fma(-was.dot(way), way);
                    out.fma(Math.min(1, 0.7 * deep / Math.max(1e-9, was.length())), was);
                }
                pull(p, arm, out, null, null);
                break;
            }
        }
    }

    private static Vector3d out(Vector3d at, Box box, List<Box> near) {
        double[] deep = {box.y1 - at.y, at.y - box.y0, box.x1 - at.x, at.x - box.x0, box.z1 - at.z, at.z - box.z0};
        Vector3d best = null;
        double least = Double.MAX_VALUE;
        for (int i = 0; i < 6; i++) {
            double go = (i % 2 == 0 ? 1 : -1) * (deep[i] + 1e-6);
            Vector3d way = new Vector3d(i / 2 == 1 ? go : 0, i / 2 == 0 ? go : 0, i / 2 == 2 ? go : 0);
            Vector3d to = new Vector3d(at).add(way);
            if (deep[i] < least && near.stream().noneMatch(b -> b.has(to.x, to.y, to.z))) {
                least = deep[i];
                best = way;
            }
        }
        return best != null ? best : new Vector3d(0, 0.02, 0); // quite inside of it: slowly up
    }

    /** How deep the middle of a part is in something solid, for the tests. */
    double stuck() {
        double most = 0;
        for (Part p : parts) {
            for (Box b : world) {
                most = Math.max(most, -b.away(p.at));
            }
        }
        return most;
    }

    /** For the player's model, whose own middle is drawn at x and y. */
    Pose pose(double x, double y, double middle) {
        return poseAt(x, y - middle, 0);
    }

    /** For the player's model, whose feet are drawn there. */
    Pose poseAt(double x, double feet, double z) {
        Pose pose = new Pose();
        Part chest = parts[TORSO];
        place(pose, Pose.BODY, chest, new Vector3d(0, 24 * PIXEL, 0).sub(chest.rest), x, feet, z);
        int[] names = {Pose.HEAD, Pose.RIGHT_ARM, Pose.LEFT_ARM, Pose.RIGHT_LEG, Pose.LEFT_LEG};
        for (int i = 0; i < names.length; i++) {
            // Where the chest wants the joint: after a very hard shake there is a small gap for a moment, which nobody should see
            place(pose, names[i], chest, joints[i].onOther, x, feet, z);
            pose.turn(names[i], turned(parts[joints[i].part]));
        }
        for (int i = names.length; i < joints.length; i++) {
            Joint j = joints[i];
            double bent = Math.clamp(bent(parts[j.on], parts[j.part]) * j.way, 0, FOLDED);
            pose.bends[names[j.on - HEAD]] = (float) (bent * j.way);
        }
        for (int i = 0; i < 2; i++) {
            for (int f = 0; f < fingers[i].length; f++) {
                pose.hands[i][f] = (float) fingers[i][f];
            }
        }
        return pose;
    }

    /** The game's models have y down and look to the other side. */
    private static void place(Pose pose, int name, Part p, Vector3d pivot, double x, double feet, double z) {
        Vector3d at = p.turn.transform(pivot, new Vector3d()).add(p.at);
        pose.place(name, (float) ((at.x - x) / PIXEL), (float) (24 - (at.y - feet) / PIXEL), (float) (-(at.z - z) / PIXEL));
        pose.turn(name, turned(p));
    }

    private static Quaternionf turned(Part p) {
        return new Quaternionf((float) p.turn.x, (float) -p.turn.y, (float) -p.turn.z, (float) p.turn.w);
    }
}
