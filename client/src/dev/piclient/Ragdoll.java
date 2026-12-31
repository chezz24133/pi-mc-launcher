package dev.piclient;

import org.joml.Quaterniond;
import org.joml.Quaternionf;
import org.joml.Vector3d;

/**
 * A body of six stiff parts that hang together at neck, shoulders and hips, with weight and real joints. Distances are in
 * blocks: x to the right of the screen, y up from the floor, z towards you. Knows nothing about the game.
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

    /** A ball joint. axis: where the part points in the middle of its room, seen from the torso. most: how far from that it can go. */
    private record Joint(int part, Vector3d onTorso, Vector3d onPart, Vector3d axis, Vector3d own, double most) {}

    private final Part[] parts = {
        new Part(4, 4, 6, 2, 0, 6), new Part(1.7, 4, 4, 4, 0, -4),
        new Part(1, 2, 6, 2, -6, 6), new Part(1, 2, 6, 2, 6, 6),
        new Part(1.6, 2, 6, 2, -1.9, 18), new Part(1.6, 2, 6, 2, 1.9, 18),
    };
    private final Joint[] joints = {
        joint(HEAD, 0, 0, new Vector3d(0, 1, 0.12), 1, 0.75),
        joint(2, -5, 2, new Vector3d(-0.6, -0.65, 0.35), -1, 1.75), joint(3, 5, 2, new Vector3d(0.6, -0.65, 0.35), -1, 1.75),
        joint(4, -1.9, 12, new Vector3d(-0.2, -0.85, 0.4), -1, 0.95), joint(5, 1.9, 12, new Vector3d(0.2, -0.85, 0.4), -1, 0.95),
    };
    private final Vector3d hand = new Vector3d();
    private final Vector3d grip = new Vector3d();
    private int gripped = -1;
    private double left;
    private double calm; // seconds without much going on

    private Joint joint(int part, double x, double y, Vector3d axis, double own, double most) {
        Vector3d pivot = new Vector3d(x * PIXEL, (24 - y) * PIXEL, 0);
        return new Joint(part, new Vector3d(pivot).sub(parts[TORSO].rest), new Vector3d(pivot).sub(parts[part].rest), axis.normalize(), new Vector3d(0, own, 0), most);
    }

    /** Stands at x, with the feet at this height, turned around its own axis. */
    void stand(double x, double feet, double turned) {
        for (Part p : parts) {
            p.turn.rotationY(turned);
            p.turn.transform(p.rest, p.at).add(x, feet, 0);
            p.speed.zero();
            p.spin.zero();
        }
        gripped = -1;
        left = calm = 0;
    }

    /** Takes over where the parts are. */
    void copy(Ragdoll from) {
        for (int i = 0; i < parts.length; i++) {
            parts[i].at.set(from.parts[i].at);
            parts[i].turn.set(from.parts[i].turn);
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
            Vector3d pivot = parts[TORSO].turn.transform(j.onTorso, new Vector3d()).add(parts[TORSO].at);
            pivot.sub(p.turn.transform(j.onPart, new Vector3d()), p.at);
        }
        double deepest = lowest();
        if (deepest < 0) {
            for (Part p : parts) {
                p.at.y -= deepest;
            }
        }
    }

    double x() {
        return parts[TORSO].at.x;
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
        // Several rounds, or a hard shake would pull the arms out
        for (int round = 0; round < 8; round++) {
            if (gripped >= 0) {
                Part p = parts[gripped];
                Vector3d arm = p.turn.transform(grip, new Vector3d());
                Vector3d off = new Vector3d(hand).sub(p.at).sub(arm);
                pull(p, arm, off, null, null);
            }
            for (Joint j : joints) {
                Part a = parts[TORSO];
                Part b = parts[j.part];
                Vector3d ra = a.turn.transform(j.onTorso, new Vector3d());
                Vector3d rb = b.turn.transform(j.onPart, new Vector3d());
                Vector3d off = new Vector3d(b.at).add(rb).sub(a.at).sub(ra);
                pull(a, ra, off, b, rb);
                bend(a, b, j);
            }
            for (Part p : parts) {
                walls(p, wide, high);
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
        calm = gripped < 0 && most < 0.9 && lowest() < 0.05 ? calm + STEP : 0;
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

    /** An arm can't go through the back, and a knee not over the shoulder. */
    private static void bend(Part a, Part b, Joint j) {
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
            Part a = parts[TORSO];
            Part b = parts[j.part];
            Quaterniond off = new Quaterniond(a.turn).mul(new Quaterniond(b.turn).conjugate());
            Vector3d by = new Vector3d(off.x, off.y, off.z).mul(off.w < 0 ? -2 : 2);
            twist(a, b, by.mul((j.part == HEAD ? 5 : 0.9) * STEP * 0.12));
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

    /** For the player's model, whose own middle is drawn at x and y. */
    Pose pose(double x, double y, double middle) {
        Pose pose = new Pose();
        Part chest = parts[TORSO];
        place(pose, Pose.BODY, chest, new Vector3d(0, 24 * PIXEL, 0).sub(chest.rest), x, y - middle);
        int[] names = {Pose.HEAD, Pose.RIGHT_ARM, Pose.LEFT_ARM, Pose.RIGHT_LEG, Pose.LEFT_LEG};
        for (int i = 0; i < joints.length; i++) {
            // Where the chest wants the joint: after a very hard shake there is a small gap for a moment, which nobody should see
            place(pose, names[i], chest, joints[i].onTorso, x, y - middle);
            pose.turn(names[i], turned(parts[joints[i].part]));
        }
        return pose;
    }

    /** The game's models have y down and look to the other side. */
    private static void place(Pose pose, int name, Part p, Vector3d pivot, double x, double feet) {
        Vector3d at = p.turn.transform(pivot, new Vector3d()).add(p.at);
        pose.place(name, (float) ((at.x - x) / PIXEL), (float) (24 - (at.y - feet) / PIXEL), (float) (-at.z / PIXEL));
        pose.turn(name, turned(p));
    }

    private static Quaternionf turned(Part p) {
        return new Quaternionf((float) p.turn.x, (float) -p.turn.y, (float) -p.turn.z, (float) p.turn.w);
    }
}
