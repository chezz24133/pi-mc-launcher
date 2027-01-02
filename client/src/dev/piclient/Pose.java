package dev.piclient;

import org.joml.Matrix3f;
import org.joml.Quaternionf;
import org.joml.Vector3f;

/**
 * How a player stands during an emote. Angles are in radians and distances in pixels, 16 to a block. Knows nothing about
 * the game, so tests/java/dev/piclient/EmoteCheck.java can try it out alone.
 */
public final class Pose {
    static final int ROOT = 0;
    static final int HEAD = 1;
    static final int BODY = 2;
    static final int RIGHT_ARM = 3;
    static final int LEFT_ARM = 4;
    static final int RIGHT_LEG = 5;
    static final int LEFT_LEG = 6;
    /** The hips, which everything above them turns around. Down is positive, as in the game's models. */
    private static final float HIPS = 12;
    private static final float ARM_X = 5;
    private static final float ARM_Y = 2;
    private static final float LEG_X = 1.9f;

    static final float[] RELAXED = hand(15, 12, 17, 22, 27, 2);
    static final float[] FLAT = hand(35, 0, 0, 0, 0, 0);
    static final float[] OPEN = hand(-20, 2, 2, 2, 2, 13);
    static final float[] FIST = hand(80, 88, 88, 88, 88, 0);
    static final float[] GRIP = hand(70, 75, 75, 75, 75, 0);
    static final float[] POINTING = hand(75, 0, 88, 88, 88, 0);
    static final float[] PEACE = hand(90, 0, 0, 90, 90, 18);
    static final float[] THUMB = hand(-40, 90, 90, 90, 90, 0);
    static final float[] HORNS = hand(85, 0, 90, 90, 0, 8);
    static final float[] CLAW = hand(0, 45, 45, 45, 45, 10);

    private static float[] hand(double... degrees) {
        float[] out = new float[degrees.length];
        for (int i = 0; i < out.length; i++) {
            out[i] = (float) Math.toRadians(degrees[i]);
        }
        return out;
    }

    /** For each part: x, y, z and the turns around x, y and z. */
    final float[][] parts = new float[7][6];
    /** For each part: how far its lower half turns around x at the joint. Only arms and legs have one. */
    final float[] bends = new float[7];
    /** The right and the left hand, see {@link Hand#NUMBERS}. Nobody holds their fingers quite straight. */
    final float[][] hands = {RELAXED.clone(), RELAXED.clone()};

    // What an emote sets
    private float lean, twist, sway;
    private float nod, look, tip;
    private final float[] rightArm = new float[3];
    private final float[] leftArm = new float[3];
    private float rightKick, rightOut, leftKick, leftOut;
    private float hipX, hipZ, up, spin, flip, roll, middle = HIPS;

    /** Bends the upper body at the hips: forward, turned to the left, and to the left side. */
    Pose body(double forward, double turn, double side) {
        lean = (float) forward;
        twist = (float) turn;
        sway = (float) side;
        return this;
    }

    /** Down, to the left, and tipped to the left shoulder. */
    Pose head(double down, double left, double tipped) {
        nod = (float) down;
        look = (float) left;
        tip = (float) tipped;
        return this;
    }

    /** Raised to the front (pi is straight up), out to the side, and turned in across the chest. */
    Pose right(double lift, double out, double in) {
        return arm(rightArm, lift, out, in);
    }

    Pose left(double lift, double out, double in) {
        return arm(leftArm, lift, out, in);
    }

    Pose arms(double lift, double out, double in) {
        return right(lift, out, in).left(lift, out, in);
    }

    private Pose arm(float[] arm, double lift, double out, double in) {
        arm[0] = (float) lift;
        arm[1] = (float) out;
        arm[2] = (float) in;
        return this;
    }

    /** Kicked to the front, and out to the side. */
    Pose rightLeg(double kick, double out) {
        rightKick = (float) kick;
        rightOut = (float) out;
        return this;
    }

    Pose leftLeg(double kick, double out) {
        leftKick = (float) kick;
        leftOut = (float) out;
        return this;
    }

    /** How far each elbow is bent. The forearm goes up when the arm points forward; half pi is a right angle. */
    Pose elbows(double right, double left) {
        return bend(RIGHT_ARM, right).bend(LEFT_ARM, left);
    }

    /** How far each knee is bent: the foot goes back. */
    Pose knees(double right, double left) {
        return bend(RIGHT_LEG, right).bend(LEFT_LEG, left);
    }

    Pose bend(int part, double much) {
        bends[part] = (float) (part == RIGHT_ARM || part == LEFT_ARM ? -much : much);
        return this;
    }

    /** much: from 0 for a hand at rest to 1 for this shape. */
    Pose rightHand(float[] shape, double much) {
        return hand(0, shape, much);
    }

    Pose leftHand(float[] shape, double much) {
        return hand(1, shape, much);
    }

    Pose bothHands(float[] shape, double much) {
        return hand(0, shape, much).hand(1, shape, much);
    }

    private Pose hand(int which, float[] shape, double much) {
        for (int i = 0; i < shape.length; i++) {
            hands[which][i] = (float) (RELAXED[i] + (shape[i] - RELAXED[i]) * much);
        }
        return this;
    }

    /** Down with both knees to the front and the feet under the hips, on top of what the legs do. Call it after them. */
    Pose squat(double deep) {
        rightKick += (float) deep;
        leftKick += (float) deep;
        bends[RIGHT_LEG] += (float) (2 * deep);
        bends[LEFT_LEG] += (float) (2 * deep);
        return this;
    }

    Pose legs(double kick, double out) {
        return rightLeg(kick, out).leftLeg(kick, out);
    }

    /** Moves the hips to the left and to the front while the feet stay where they are. */
    Pose hips(double left, double front) {
        hipX = (float) left;
        hipZ = (float) front;
        return this;
    }

    Pose up(double pixels) {
        up = (float) pixels;
        return this;
    }

    /** Turns the whole player to the left. */
    Pose spin(double angle) {
        spin = (float) angle;
        return this;
    }

    /** Tumbles forward and to the left side, around a point this many pixels above the feet. */
    Pose tumble(double forward, double side, double height) {
        flip = (float) forward;
        roll = (float) side;
        middle = 24 - (float) height;
        return this;
    }

    /** Works out where every part goes. */
    Pose finish() {
        float footX = (float) Math.asin(Math.clamp(hipX / 12, -0.9f, 0.9f));
        float footZ = (float) Math.asin(Math.clamp(hipZ / 12, -0.9f, 0.9f));
        float rx = footZ - rightKick;
        float rz = rightOut + footX;
        float lx = footZ - leftKick;
        float lz = footX - leftOut;
        // The lower foot stands on the ground. Legs are 4 thick, so someone who sits is still 2 above it
        double reach = Math.max(2, Math.max(reach(rx, rz, bends[RIGHT_LEG]), reach(lx, lz, bends[LEFT_LEG])));

        Quaternionf upper = turn(lean, -twist, sway);
        put(HEAD, upper, 0, 0, new Quaternionf(upper).mul(turn(nod, -look, tip)));
        put(BODY, upper, 0, 0, upper);
        put(RIGHT_ARM, upper, -ARM_X, ARM_Y, new Quaternionf(upper).mul(turn(-rightArm[0], -rightArm[2], rightArm[1])));
        put(LEFT_ARM, upper, ARM_X, ARM_Y, new Quaternionf(upper).mul(turn(-leftArm[0], leftArm[2], -leftArm[1])));
        set(RIGHT_LEG, -LEG_X, HIPS, 0, rx, 0, rz);
        set(LEFT_LEG, LEG_X, HIPS, 0, lx, 0, lz);

        Quaternionf all = new Quaternionf().rotateY(-spin).mul(turn(flip, 0, roll));
        Vector3f middleGoes = all.transform(new Vector3f(0, middle, 0));
        Vector3f side = new Quaternionf().rotateY(-spin).transform(new Vector3f(hipX, 0, -hipZ));
        Vector3f angles = angles(all);
        set(ROOT, side.x - middleGoes.x, (float) (middle - middleGoes.y + 12 - reach - up), side.z - middleGoes.z, angles.x, angles.y, angles.z);
        return this;
    }

    /** How far below the hips a leg ends: at the foot, or at the knee of someone who kneels. */
    private static double reach(float kick, float out, float bend) {
        double knee = 6 * Math.cos(kick);
        double foot = knee + 6 * Math.cos(kick + bend);
        double thick = 2 * Math.min(1, Math.abs(bend)); // a shin that lies down has its front below its middle
        return Math.cos(out) * Math.max(foot + thick * Math.abs(Math.sin(kick + bend)), bend == 0 ? 0 : knee + thick);
    }

    private static Quaternionf turn(float x, float y, float z) {
        return new Quaternionf().rotationZYX(z, y, x);
    }

    /** The three turns that the game's models want. JOML's own way is wrong for someone who looks exactly sideways. */
    private static Vector3f angles(Quaternionf turned) {
        Matrix3f m = new Matrix3f().rotation(turned);
        double flat = Math.hypot(m.m00(), m.m01());
        double y = Math.atan2(-m.m02(), flat);
        if (flat < 1e-3) {
            return new Vector3f((float) Math.atan2(-m.m21(), m.m11()), (float) y, 0);
        }
        return new Vector3f((float) Math.atan2(m.m12(), m.m22()), (float) y, (float) Math.atan2(m.m01(), m.m00()));
    }

    private void put(int part, Quaternionf upper, float x, float y, Quaternionf turned) {
        Vector3f at = upper.transform(new Vector3f(x, y - HIPS, 0));
        Vector3f angles = angles(turned);
        set(part, at.x, at.y + HIPS, at.z, angles.x, angles.y, angles.z);
    }

    /** Puts one part exactly there. */
    void place(int part, float x, float y, float z) {
        set(part, x, y, z, 0, 0, 0);
    }

    void turn(int part, Quaternionf turned) {
        Vector3f angles = angles(turned);
        float[] at = parts[part];
        set(part, at[0], at[1], at[2], angles.x, angles.y, angles.z);
    }

    private void set(int part, float... values) {
        System.arraycopy(values, 0, parts[part], 0, 6);
    }
}
