package dev.piclient;

import org.joml.Matrix4f;
import org.joml.Vector3f;

/**
 * Four fingers and a thumb. An arm of the game ends in a plain box, so its last pixels are drawn as a palm and fingers of two
 * pieces each, with the skin that was there. Knows nothing about the game, like Joint.
 */
public final class Hand {
    /** Thumb, index, middle, ring and little finger: how far each joint is bent. Then the angle between two fingers. */
    public static final int NUMBERS = 6;
    private static final float WRIST = 7.1f; // further up, it would touch the inside of a bent elbow
    private static final float KNUCKLES = 8.5f;
    private static final float[] LENGTH = {2.7f, 3, 2.8f, 2.3f};
    private static final float TIP = KNUCKLES + 3;
    private static final float GAP = 0.07f;
    private static final float THUMB_OUT = 0.85f; // where it is when it isn't bent

    public interface Out {
        void quad(Joint.Corner[] four, Vector3f normal);
    }

    private final Joint.Corner[][] sides = new Joint.Corner[6][]; // -x, +x, -y, +y, -z, +z
    private final float[] min = {99, 99, 99};
    private final float[] max = {-99, -99, -99};
    private final float turn;
    private final Out out;
    private boolean usual = true; // which way around the corners go

    private Hand(Joint.Corner[][] box, float turn, Out out) {
        this.turn = turn;
        this.out = out;
        for (Joint.Corner[] side : box) {
            for (Joint.Corner c : side) {
                for (int axis = 0; axis < 3; axis++) {
                    min[axis] = Math.min(min[axis], at(c, axis));
                    max[axis] = Math.max(max[axis], at(c, axis));
                }
            }
        }
        for (Joint.Corner[] side : box) {
            for (int axis = 0; axis < 3; axis++) {
                float a = at(side[0], axis);
                if (a == at(side[1], axis) && a == at(side[2], axis)) {
                    sides[axis * 2 + (a == max[axis] ? 1 : 0)] = side;
                }
            }
        }
    }

    /** box: the sides of a straight arm or sleeve. Returns false for anything else, which is left to the caller. */
    public static boolean draw(Joint.Corner[][] box, boolean right, float[] fingers, float turn, Out out) {
        Hand hand = new Hand(box, turn, out);
        float grown = -2 - hand.min[1]; // a sleeve is a bit bigger than its arm
        boolean arm = box.length == 6 && grown >= 0 && grown < 0.6f && Math.abs(hand.max[1] - 10 - grown) < 0.01f;
        for (Joint.Corner[] side : hand.sides) {
            arm &= side != null && side.length == 4;
        }
        if (arm) {
            hand.forearm();
            hand.fingers(right, fingers, grown);
        }
        return arm;
    }

    private static float at(Joint.Corner c, int axis) {
        return axis == 0 ? c.x() : axis == 1 ? c.y() : c.z();
    }

    private void forearm() {
        Joint.Corner[] s = sides[1];
        Vector3f across = new Vector3f(s[1].x() - s[0].x(), s[1].y() - s[0].y(), s[1].z() - s[0].z())
                .cross(s[2].x() - s[0].x(), s[2].y() - s[0].y(), s[2].z() - s[0].z());
        usual = across.x > 0;
        for (int side = 0; side < 6; side++) {
            Joint.Corner[] corners = sides[side];
            if (side == 3) { // the end of it, seen behind the thinner palm
                corners = corners.clone();
                for (int i = 0; i < 4; i++) {
                    Joint.Corner c = corners[i];
                    corners[i] = new Joint.Corner(c.x(), WRIST, c.z(), c.u(), c.v());
                }
            } else if (side != 2) {
                corners = Joint.half(corners, WRIST, -1);
            }
            Vector3f normal = normal(side);
            if (Joint.bent(turn)) {
                Joint.side(corners, turn, Joint.ELBOW, (four, lower) -> out.quad(four, lower ? new Vector3f(normal).rotateX(turn) : normal));
            } else {
                out.quad(corners, normal);
            }
        }
    }

    private static Vector3f normal(int side) {
        return new Vector3f().setComponent(side / 2, side % 2 == 0 ? -1 : 1);
    }

    private void fingers(boolean right, float[] bent, float grown) {
        float inner = right ? 1 : -1;
        float outside = right ? min[0] + grown : max[0] - grown;
        float wide = max[0] - min[0] - 2 * grown;
        float thick = wide / 2;
        float more = grown * 0.4f;
        box(outside, outside + inner * thick, WRIST, KNUCKLES, -2, 2, more, new Matrix4f());
        float middle = outside + inner * (thick / 2 + 0.1f);
        float half = Math.min(0.8f, thick / 2 - 0.1f);
        for (int i = 0; i < 4; i++) {
            float front = -2 + i;
            float joint = KNUCKLES + LENGTH[i] / 2;
            // Away from the middle of the hand, but not while the finger is bent
            float aside = (i - 1.5f) * bent[5] * Math.max(0, 1 - Math.abs(bent[i + 1]));
            Matrix4f m = new Matrix4f().translate(middle, KNUCKLES, front + 0.5f).rotateX(aside).rotateZ(-inner * bent[i + 1])
                    .translate(-middle, -KNUCKLES, -front - 0.5f);
            box(middle - half, middle + half, KNUCKLES - 0.3f, joint + 0.3f, front + GAP, front + 1 - GAP, more, m);
            m.translate(middle, joint, 0).rotateZ(-inner * bent[i + 1]).translate(-middle, -joint, 0);
            box(middle - half + 0.03f, middle + half - 0.03f, joint - 0.3f, KNUCKLES + LENGTH[i], front + GAP + 0.03f, front + 1 - GAP - 0.03f, more, m);
        }
        // The thumb lies over the fingers of a fist, and sticks out for numbers below 0
        float over = Math.max(0, bent[0]);
        float x = outside + inner * (thick - 0.1f + Math.min(1, over / 1.5f) * wide * 0.32f);
        float away = THUMB_OUT - (bent[0] > 0 ? 1.5f * bent[0] : bent[0]);
        Matrix4f m = new Matrix4f().translate(x, WRIST + 0.6f, -1.5f).rotateX(-away).translate(-x, -WRIST - 0.6f, 1.5f);
        box(x - 0.6f, x + 0.6f, WRIST, WRIST + 3.2f, -2.05f, -0.95f, more, m);
    }

    /** From and to can be either way around. The skin is that of the place where the straight arm would be. */
    private void box(float x0, float x1, float y0, float y1, float z0, float z1, float more, Matrix4f m) {
        float[] low = {Math.min(x0, x1) - more, y0 - more, z0 - more};
        float[] high = {Math.max(x0, x1) + more, y1 + more, z1 + more};
        for (int side = 0; side < 6; side++) {
            int axis = side / 2;
            boolean far = side % 2 == 1;
            Joint.Corner[] four = new Joint.Corner[4];
            for (int i = 0; i < 4; i++) {
                float[] p = new float[3];
                p[axis] = far ? high[axis] : low[axis];
                p[(axis + 1) % 3] = i == 1 || i == 2 ? high[(axis + 1) % 3] : low[(axis + 1) % 3];
                p[(axis + 2) % 3] = i > 1 ? high[(axis + 2) % 3] : low[(axis + 2) % 3];
                Vector3f to = m.transformPosition(new Vector3f(p[0], p[1], p[2]));
                Joint.move(to, turn, Joint.ELBOW);
                four[far == usual ? i : 3 - i] = skin(sides[side], axis, p, to);
            }
            out.quad(four, m.transformDirection(normal(side)).rotateX(turn));
        }
    }

    /** The hand is a pixel longer than the arm was, so its skin is stretched a little. */
    private Joint.Corner skin(Joint.Corner[] side, int axis, float[] p, Vector3f to) {
        Joint.Corner from = side[0];
        float u = from.u();
        float v = from.v();
        for (int other = 0; other < 3; other++) {
            if (other == axis) {
                continue;
            }
            float want = other == 1 ? WRIST + (p[1] - WRIST) * (10 - WRIST) / (TIP - WRIST) : p[other];
            want = Math.clamp(want, min[other], max[other]);
            // The neighbor that differs only in this direction
            Joint.Corner next = at(side[1], other) != at(from, other) ? side[1] : side[3];
            float part = (want - at(from, other)) / (at(next, other) - at(from, other));
            u += part * (next.u() - from.u());
            v += part * (next.v() - from.v());
        }
        return new Joint.Corner(to.x, to.y, to.z, u, v);
    }
}
