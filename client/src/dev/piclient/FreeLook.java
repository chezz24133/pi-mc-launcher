package dev.piclient;

import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.util.Mth;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.phys.Vec3;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Looking further than straight up or down, all the way around. The game itself knows -90 to 90 only, and so do servers: they
 * are told the usual angles that look the same way.
 */
public final class FreeLook {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final boolean TEST = Boolean.getBoolean("piclient.test");
    private static int ticks;

    private FreeLook() {}

    public static boolean on(Object entity) {
        return Feature.FREE_LOOK.on() && entity == Minecraft.getInstance().player;
    }

    /** Whether you are upside down. */
    public static boolean over(float pitch) {
        return Math.abs(pitch) > 90;
    }

    /** What you move by when you are: forward is where you look, and right is still right. */
    public static boolean turned(Object entity) {
        return entity instanceof LocalPlayer me && me == Minecraft.getInstance().player && over(me.getXRot());
    }

    public static float usualYaw(float yaw, float pitch) {
        return over(pitch) ? yaw + 180 : yaw;
    }

    public static float usualPitch(float pitch) {
        return over(pitch) ? Math.copySign(180, pitch) - pitch : pitch;
    }

    /** Tells the test what both sides think. */
    static void tick(Minecraft mc) {
        if (!TEST || mc.player == null || mc.getSingleplayerServer() == null || !Feature.FREE_LOOK.on() || ++ticks % 10 != 0) {
            return;
        }
        Player there = mc.getSingleplayerServer().getPlayerList().getPlayer(mc.player.getUUID());
        if (there != null) {
            Vec3 look = mc.player.getLookAngle();
            LOG.info("Look: {} there {} apart {} at {} {} to {} {}", Mth.floor(mc.player.getXRot()), Mth.floor(there.getXRot()),
                    String.format(java.util.Locale.ROOT, "%.3f", look.distanceTo(there.getLookAngle())), mc.player.getX(), mc.player.getZ(), look.x, look.z);
        }
    }
}
