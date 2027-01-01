package dev.piclient;

import java.util.ArrayList;
import java.util.List;
import org.joml.Vector3f;

/**
 * Elbows and knees. The game's arms and legs are single boxes, so a bent one is cut in two at the joint, and the lower half
 * turns. Both halves share the cut, so there is no gap. Knows nothing about the game, like Pose.
 */
public final class Joint {
    /** How far below the top of an arm or leg's own middle point the joint is, in pixels. */
    public static final float ELBOW = 4;
    public static final float KNEE = 6;
    /** Less than this can't be seen. */
    private static final float STRAIGHT = 1e-3f;
    private static final float NEAR = 1e-3f;
    private static final float SHARPEST = 1.42f; // or the outside of a tight elbow would become a long spike

    /** What ModelPartMixin adds to each part of a model. */
    public interface Bending {
        /** turn: of the lower half around x, in radians. at: where the joint is. */
        void piclient$bend(float turn, float at);

        float piclient$bend();

        float piclient$bendAt();

        /** What Hand wants to know, or null for an arm that ends like those of the game. */
        void piclient$hand(float[] fingers, boolean right);

        float[] piclient$hand();
    }

    /** One corner: where it is, and where on the skin. */
    public record Corner(float x, float y, float z, float u, float v) {}

    public interface Out {
        /** lower: the half that turns. */
        void quad(Corner[] four, boolean lower);
    }

    private Joint() {}

    public static boolean bent(float turn) {
        return Math.abs(turn) > STRAIGHT;
    }

    /** Where a point of the straight arm or leg goes. */
    public static Vector3f move(Vector3f p, float turn, float at) {
        float y = p.y - at;
        if (y < -NEAR) {
            return p;
        }
        if (y <= NEAR) { // on the cut, which is halfway between both
            float wide = Math.min(SHARPEST, 1 / (float) Math.cos(turn / 2));
            return p.set(p.x, at - (float) Math.sin(turn / 2) * p.z * wide, (float) Math.cos(turn / 2) * p.z * wide);
        }
        float sin = (float) Math.sin(turn);
        float cos = (float) Math.cos(turn);
        return p.set(p.x, at + cos * y - sin * p.z, sin * y + cos * p.z);
    }

    /** Cuts one side of a box where it has to be, and bends it. */
    public static void side(Corner[] corners, float turn, float at, Out out) {
        boolean above = false;
        boolean below = false;
        for (Corner c : corners) {
            above |= c.y < at - NEAR;
            below |= c.y > at + NEAR;
        }
        if (above && below) {
            out.quad(bend(half(corners, at, -1), turn, at), false);
            out.quad(bend(half(corners, at, 1), turn, at), true);
        } else {
            out.quad(bend(corners, turn, at), below);
        }
    }

    private static Corner[] bend(Corner[] corners, float turn, float at) {
        Corner[] out = new Corner[corners.length];
        for (int i = 0; i < out.length; i++) {
            Corner c = corners[i];
            Vector3f p = move(new Vector3f(c.x, c.y, c.z), turn, at);
            out[i] = new Corner(p.x, p.y, p.z, c.u, c.v);
        }
        return out;
    }

    /** The part of it above (-1) or below (1) the joint. Always four corners, as the game draws nothing else. */
    static Corner[] half(Corner[] corners, float at, int way) {
        List<Corner> kept = new ArrayList<>(4);
        for (int i = 0; i < corners.length; i++) {
            Corner a = corners[i];
            Corner b = corners[(i + 1) % corners.length];
            float from = (a.y - at) * way;
            float to = (b.y - at) * way;
            if (from >= 0) {
                kept.add(a);
            }
            if (from > 0 && to < 0 || from < 0 && to > 0) {
                float t = from / (from - to);
                kept.add(new Corner(a.x + (b.x - a.x) * t, at, a.z + (b.z - a.z) * t, a.u + (b.u - a.u) * t, a.v + (b.v - a.v) * t));
            }
        }
        while (kept.size() < 4) {
            kept.add(kept.getLast());
        }
        return kept.subList(0, 4).toArray(new Corner[0]);
    }
}
