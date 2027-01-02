package dev.piclient;

/**
 * One player on the title screen, who can be picked up and thrown. Distances are in blocks, right and up are positive, the
 * floor is at 0. Knows nothing about the game, so tests/java/dev/piclient/LobbyCheck.java can try it out alone.
 */
final class Doll {
    static final double TALL = 1.8;
    static final double MIDDLE = 0.9;
    private static final double STEP = 1 / 120.0;
    private static final double GRAVITY = 24;
    private static final double WALK = 1.9; // blocks in a second
    private static final double CHEST = 18 * Ragdoll.PIXEL - MIDDLE; // from the middle of the body up to that of the chest

    private enum State { STANDS, JUMPS, LIMP, GETS_UP }

    /** The middle of the body. */
    double x;
    double y = MIDDLE;
    /** Where this one belongs. */
    double home;
    private State state = State.STANDS;
    private final Ragdoll body = new Ragdoll();
    private final Ragdoll from = new Ragdoll(); // the same while it gets up
    private final Ragdoll to = new Ragdoll();
    private double rises; // from 0 to 1
    private double risesIn = 0.8; // seconds
    private double limpFor;
    private double vy;
    private double left; // of the time that is not worked out yet
    private double steps;
    private double pace;
    private double facing;
    private double turned; // by the player, around its own axis
    private double sees = 1;
    /** Has to stand at home soon, looking to the front. */
    boolean hurry;
    /** Half the width of the stage, and its height. */
    double wide = 3;
    double high = 3;

    Doll(double x, double home) {
        this.x = x;
        this.home = home;
    }

    boolean held() {
        return state == State.LIMP && body.held();
    }

    /** Not standing on its own feet. */
    boolean loose() {
        return state != State.STANDS;
    }

    /** Hangs, flies or lies there: {@link #pose} says where every part is, also which way it looks. */
    boolean limp() {
        return state == State.LIMP || state == State.GETS_UP;
    }

    /** How far the chest is tipped to the left. */
    double tilt() {
        return limp() ? body.tilt() : 0;
    }

    /** From 0 to 1: how much it looks at things. */
    double sees() {
        return sees;
    }

    boolean settled() {
        return state == State.STANDS && Math.abs(home - x) < 0.02 && Math.abs(turned) < 0.03;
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
        return limp() ? body.at(px, py) >= 0 || Math.hypot(px - body.x(), py - body.y()) < 0.35
                : Math.abs(px - x) < 0.42 && Math.abs(py - y) < TALL / 2 + 0.12;
    }

    /** The turn around the upright axis of whoever stands. */
    private double around() {
        return Math.toRadians(facing * 65) - turned;
    }

    void grab(double px, double py) {
        if (!limp()) {
            body.stand(x, y - MIDDLE, around());
        }
        state = State.LIMP;
        limpFor = 0;
        body.grab(px, py);
    }

    void drop() {
        if (held()) {
            body.drop();
            limpFor = 0;
        }
    }

    /** From the sky, on its feet. */
    void fall() {
        state = State.JUMPS;
    }

    void hop() {
        if (!loose()) {
            poke();
        }
    }

    /** A click: jumps a little, straight up. */
    void poke() {
        if (limp()) {
            rise(0.22);
        } else {
            state = State.JUMPS;
        }
        vy = 6.5;
    }

    private void rise(double seconds) {
        from.copy(body);
        x = Math.clamp(body.x(), -wide, wide);
        y = MIDDLE;
        vy = 0;
        facing = 0;
        rises = 0;
        risesIn = seconds;
        state = State.GETS_UP;
    }

    /** toX and toY: where the mouse is, for whoever is held. */
    void move(double seconds, double toX, double toY) {
        double time = Math.clamp(seconds, 0, 0.25); // not everything at once after the game was stuck
        if (state == State.LIMP) {
            body.move(time, toX, toY, wide, high);
            x = body.x();
            y = body.y() - CHEST;
            limpFor = held() ? 0 : limpFor + time;
            sees = 0;
            if (!held() && (body.calm() || limpFor > (hurry ? 0.7 : 6))) {
                rise(hurry ? 0.45 : 0.8);
            }
            return;
        }
        if (hurry) {
            turned -= turned * Math.min(1, time * 6);
        }
        left += time;
        while (left >= STEP) {
            left -= STEP;
            sees += ((limp() ? 0 : 1) - sees) * 7 * STEP;
            if (state != State.STANDS) {
                vy -= GRAVITY * STEP;
                y = Math.max(MIDDLE, y + vy * STEP);
                if (y == MIDDLE && vy < 0) {
                    vy = 0;
                    state = state == State.JUMPS ? State.STANDS : state;
                }
            } else {
                stand();
            }
            if (state == State.GETS_UP) {
                rises += STEP / risesIn;
                if (rises >= 1) {
                    state = y > MIDDLE ? State.JUMPS : State.STANDS;
                }
            }
        }
        if (state == State.GETS_UP) {
            to.stand(x, y - MIDDLE, around());
            body.between(from, to, rises * rises * (3 - 2 * rises));
        }
    }

    private void stand() {
        y = MIDDLE;
        double way = home - x;
        boolean walking = Math.abs(way) > 0.02;
        double speed = walking ? Math.clamp(Math.abs(way) * 4, 0.3, WALK) : 0;
        x = walking && Math.abs(way) < speed * STEP ? home : x + Math.signum(way) * speed * STEP;
        steps += speed * STEP * 4.2;
        pace += (Math.min(1, speed / WALK) * 0.8 - pace) * 10 * STEP;
        facing += ((speed > 0.6 ? Math.signum(way) : 0) - facing) * 9 * STEP;
    }

    /** Where everything is while this one is limp. Seen from the front, whatever {@link #turned} says. */
    Pose pose() {
        return body.pose(x, y, MIDDLE);
    }
}
