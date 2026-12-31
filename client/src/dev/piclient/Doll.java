package dev.piclient;

/**
 * One player on the title screen, who can be picked up and thrown. Distances are in blocks, right and up are positive, the
 * floor is at 0. Knows nothing about the game, so tests/LobbyCheck.java can try it out alone.
 */
final class Doll {
    static final double TALL = 1.8;
    static final double MIDDLE = 0.9;
    private static final double STEP = 1 / 120.0;
    private static final double GRAVITY = 24;
    private static final double WALK = 1.9; // blocks in a second
    private static final double FASTEST = 28;

    /** The middle of the body, and how far it is tipped to the left. */
    double x;
    double y = MIDDLE;
    double tilt;
    /** Where this one belongs. */
    double home;
    private double vx, vy, spin;
    private boolean held;
    private double gripX, gripY; // the place that was grabbed, seen from the middle of the upright body
    private double handX, handY; // where that place is now
    private double handVx, handVy;
    private double rest; // seconds until this one gets up again
    private double left; // of the time that is not worked out yet
    private boolean flying;
    private double wild;
    private double steps;
    private double pace;
    private double facing;
    private double turned; // by the player, around its own axis
    private double hurry; // how fast it is moved around, a bit behind
    private double phase; // of what arms and legs do
    /** Half the width of the stage, and its height. */
    double wide = 3;
    double high = 3;

    Doll(double x, double home) {
        this.x = x;
        this.home = home;
    }

    boolean held() {
        return held;
    }

    /** Not standing on its own feet. */
    boolean loose() {
        return held || flying || rest > 0;
    }

    /** From 0, calm, to 1. */
    double wild() {
        return wild;
    }

    /** Grows with time, and the more so the faster this one is moved. */
    double phase() {
        return phase;
    }

    double steps() {
        return steps;
    }

    double pace() {
        return pace;
    }

    /** -1 while walking to the left, 1 to the right, 0 to the front. */
    double facing() {
        return facing;
    }

    double turned() {
        return turned;
    }

    void turn(double by) {
        turned = Math.IEEEremainder(turned + by, 2 * Math.PI);
    }

    /** Is this point on the body? */
    boolean has(double px, double py) {
        double[] at = seen(px, py);
        return Math.abs(at[0]) < 0.42 && Math.abs(at[1]) < TALL / 2 + 0.12;
    }

    /** A point as seen from the middle of the upright body. */
    private double[] seen(double px, double py) {
        double dx = px - x;
        double dy = py - y;
        double c = Math.cos(tilt);
        double s = Math.sin(tilt);
        return new double[] {dx * c + dy * s, dy * c - dx * s};
    }

    void grab(double px, double py) {
        double[] at = seen(px, py);
        gripX = Math.clamp(at[0], -0.4, 0.4);
        gripY = Math.clamp(at[1], -MIDDLE, MIDDLE);
        handX = px;
        handY = py;
        handVx = handVy = 0;
        held = true;
        flying = false;
        rest = 0;
    }

    void drop() {
        if (held) {
            held = false;
            flying = true;
        }
    }

    /** From the sky. */
    void fall() {
        flying = true;
    }

    void hop() {
        if (!loose()) {
            poke();
        }
    }

    /** A click: jumps a little, straight up. */
    void poke() {
        vy = 6.5;
        vx = 0;
        spin = 0;
        flying = true;
    }

    /** handX and handY: where the mouse is, for whoever is held. */
    void move(double seconds, double toX, double toY) {
        left += Math.clamp(seconds, 0, 0.25); // not everything at once after the game was stuck
        while (left >= STEP) {
            left -= STEP;
            if (held) {
                swing(toX, toY);
            } else if (flying) {
                fly();
            } else if (rest > 0) {
                rest -= STEP;
                vx *= 0.9;
                x = Math.clamp(x + vx * STEP, -wide, wide);
            } else {
                stand();
            }
            double much = held ? 0.45 + Math.hypot(vx, vy) / 12 : flying && tilted() ? 0.5 + Math.hypot(vx, vy) / 14 : rest > 0 ? 0.15 : 0;
            double speed = loose() ? Math.hypot(vx, vy) + Math.abs(spin) * 0.35 : 0;
            hurry += (Math.min(FASTEST, speed) - hurry) * 9 * STEP;
            phase += (3.5 + 1.5 * hurry) * STEP;
            wild += (Math.min(1, much) - wild) * 7 * STEP;
        }
    }

    private boolean tilted() {
        return Math.abs(Math.IEEEremainder(tilt, 2 * Math.PI)) > 0.05 || Math.abs(vx) > 0.5;
    }

    /** Hangs from the hand like a pendulum. */
    private void swing(double toX, double toY) {
        double follow = 1 - Math.exp(-26 * STEP);
        double newX = handX + (toX - handX) * follow;
        double newY = handY + (toY - handY) * follow;
        double nowVx = (newX - handX) / STEP;
        double nowVy = (newY - handY) / STEP;
        double ax = Math.clamp((nowVx - handVx) / STEP, -400, 400);
        double ay = Math.clamp((nowVy - handVy) / STEP, -400, 400);
        handVx = nowVx;
        handVy = nowVy;
        handX = newX;
        handY = newY;
        double c = Math.cos(tilt);
        double s = Math.sin(tilt);
        // From the hand to the middle of the body
        double armX = -(gripX * c - gripY * s);
        double armY = -(gripX * s + gripY * c);
        double heavy = armX * armX + armY * armY + 0.18;
        spin += (armX * -(GRAVITY + ay) + armY * ax) / heavy * STEP;
        spin = Math.clamp(spin * Math.exp(-2.4 * STEP), -22, 22);
        tilt += spin * STEP;
        c = Math.cos(tilt);
        s = Math.sin(tilt);
        double newMiddleX = handX - (gripX * c - gripY * s);
        double newMiddleY = Math.max(support(), handY - (gripX * s + gripY * c));
        vx += ((newMiddleX - x) / STEP - vx) * 0.2;
        vy += ((newMiddleY - y) / STEP - vy) * 0.2;
        x = newMiddleX;
        y = newMiddleY;
    }

    /** How high the middle of the body is while it lies or stands on the floor. */
    private double support() {
        return MIDDLE * Math.abs(Math.cos(tilt)) + 0.22 * Math.abs(Math.sin(tilt));
    }

    private void fly() {
        double speed = Math.hypot(vx, vy);
        if (speed > FASTEST) {
            vx *= FASTEST / speed;
            vy *= FASTEST / speed;
        }
        vy -= GRAVITY * STEP;
        x += vx * STEP;
        y += vy * STEP;
        tilt += spin * STEP;
        double edge = wide - 0.3;
        if (Math.abs(x) > edge && x * vx > 0) {
            x = Math.copySign(edge, x);
            vx *= -0.6;
            spin -= vx * 0.7;
        }
        if (y > high - 0.3 && vy > 0) {
            y = high - 0.3;
            vy *= -0.4;
        }
        double floor = support();
        if (y > floor) {
            return;
        }
        y = floor;
        if (vy < -2.2) {
            vy *= -0.42;
            spin = spin * 0.6 - vx * 0.5 * Math.signum(Math.cos(tilt));
            vx *= 0.7;
        } else {
            vy = 0;
            flying = false;
            boolean fell = Math.abs(Math.IEEEremainder(tilt, 2 * Math.PI)) > 0.35;
            rest = fell ? 0.7 : 0;
            spin = 0;
        }
    }

    private void stand() {
        tilt = Math.IEEEremainder(tilt, 2 * Math.PI);
        tilt -= tilt * 9 * STEP;
        y = support();
        if (Math.abs(tilt) > 0.15) {
            return;
        }
        double way = home - x;
        boolean walking = Math.abs(way) > 0.02;
        double speed = walking ? Math.clamp(Math.abs(way) * 4, 0.3, WALK) : 0;
        x = walking && Math.abs(way) < speed * STEP ? home : x + Math.signum(way) * speed * STEP;
        steps += speed * STEP * 4.2;
        pace += (Math.min(1, speed / WALK) * 0.8 - pace) * 10 * STEP;
        facing += ((speed > 0.6 ? Math.signum(way) : 0) - facing) * 9 * STEP;
        vx = vy = spin = 0;
    }

    /** What arms and legs do while this one hangs or flies. */
    Pose pose() {
        double a = Math.sin(phase) * wild;
        double b = Math.sin(phase * 0.83 + 1.7) * wild;
        return new Pose().right(1.3 + 1.3 * wild + 0.9 * a, 0.35 + 0.35 * b, 0).left(1.3 + 1.3 * wild - 0.9 * b, 0.35 + 0.35 * a, 0)
                .rightLeg(0.8 * b, 0.12 + 0.15 * wild).leftLeg(-0.8 * b, 0.12 + 0.15 * wild)
                .head(-0.25 * wild, 0.3 * a, 0.2 * b).finish();
    }
}
