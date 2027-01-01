package dev.piclient;

import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.world.phys.Vec3;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/** What the camera does on its own: looks around while you go on, leans into curves, and stays further back. */
public final class View {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final boolean TEST = Boolean.getBoolean("piclient.test");
    private static final float FAR = 2.5f;
    private static final double MOST = 9; // degrees
    private static float right;
    private static float down;
    private static float yawBefore;
    private static double lean;
    private static long time;
    private static int ticks;

    private View() {}

    /** The camera turns instead of you. */
    public static boolean around(Object entity) {
        Minecraft mc = Minecraft.getInstance();
        return Feature.LOOK_AROUND.on() && entity == mc.player && Compat.screen(mc) == null && PiClient.isDown(Settings.lookKey);
    }

    public static void turn(double x, double y) {
        right += (float) x * 0.15f;
        float pitch = Minecraft.getInstance().player.getXRot();
        down = Math.clamp(pitch + down + (float) y * 0.15f, Math.min(-90, pitch), Math.max(90, pitch)) - pitch;
    }

    private static boolean mine() {
        Minecraft mc = Minecraft.getInstance();
        return mc.player != null && mc.getCameraEntity() == mc.player;
    }

    public static float yaw(float yaw) {
        return mine() ? yaw + right : yaw;
    }

    public static float pitch(float pitch) {
        return mine() ? pitch + down : pitch;
    }

    public static float far(float blocks) {
        return Feature.FAR_CAMERA.on() && mine() ? blocks * FAR : blocks;
    }

    /** Once for each frame. Returns how far the camera leans to the left, in radians. */
    public static float frame(float part) {
        long now = System.nanoTime();
        double seconds = Math.clamp((now - time) / 1e9, 1e-4, 0.1);
        time = now;
        LocalPlayer me = Minecraft.getInstance().player;
        if (!mine()) {
            right = down = 0;
            lean = 0;
            return 0;
        }
        if (!around(me)) { // back to where you look, the short way
            right = (float) Math.IEEEremainder(right, 360) * (float) Math.exp(-14 * seconds);
            down *= (float) Math.exp(-14 * seconds);
            right = Math.abs(right) < 0.02f ? 0 : right;
            down = Math.abs(down) < 0.02f ? 0 : down;
        }
        float yaw = me.getViewYRot(part);
        double turning = Math.IEEEremainder(yaw - yawBefore, 360) / seconds;
        yawBefore = yaw;
        double to = 0;
        if (Feature.LEAN.on()) {
            Vec3 speed = me.getDeltaMovement();
            double facing = Math.toRadians(yaw);
            double aside = -(speed.x * Math.cos(facing) + speed.z * Math.sin(facing)) * 20; // to the right, in blocks per second
            to = Math.clamp(aside * 0.7 + Math.clamp(turning * 0.02, -6, 6), -MOST, MOST);
        }
        lean += (to - lean) * (1 - Math.exp(-7 * seconds));
        lean = to == 0 && Math.abs(lean) < 0.01 ? 0 : lean;
        return (float) -Math.toRadians(lean);
    }

    /** For the test. */
    static void tick(Minecraft mc) {
        if (TEST && mc.player != null && ++ticks % 10 == 0 && (right != 0 || Math.abs(lean) > 1)) {
            LOG.info("View: {} right, {} down, leans {}, you look at {}", Math.round(right), Math.round(down), Math.round(lean), Math.round(mc.player.getYRot()));
        }
    }
}
