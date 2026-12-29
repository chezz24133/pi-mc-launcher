package dev.piclient;

import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

/** The camera and the screens in the world: yours, which are gone when you leave the world, and those of the players with you. */
public final class Props {
    private static final double WIDE = 3.2;
    private static final double HIGH = 1.8;
    private static final double REACH = 12;
    private static final double SEEN = 128; // blocks that a screen of someone else is drawn from
    private static final int MOST_SCREENS = 16;
    private static final int BRIGHT = 0xF000F0;

    /** at: the middle. yaw and pitch: where it looks, in degrees, the way Minecraft counts them. */
    record Prop(String dimension, Vec3 at, float yaw, float pitch) {
        Prop above(double blocks) {
            return new Prop(dimension, at.add(0, blocks, 0), yaw, pitch);
        }
    }

    private static final List<Prop> SCREENS = new ArrayList<>();
    private static Prop camera;

    private Props() {}

    static String dimension(Minecraft mc) {
        return mc.level.dimension().toString();
    }

    static void tick(Minecraft mc) {
        if (mc.level == null) {
            clear();
        }
    }

    /** From your eyes to the closest one that shows the video, in blocks. */
    static double distanceToScreen(Minecraft mc) {
        double closest = Double.MAX_VALUE;
        Vec3 eye = Compat.camera(mc).position();
        for (int i = 0; i < SCREENS.size(); i++) {
            Prop p = SCREENS.get(i);
            if (p.dimension.equals(dimension(mc)) && (Call.contentForScreen(i).equals("video") || !Video.visible())) {
                closest = Math.min(closest, eye.distanceTo(p.at));
            }
        }
        return closest;
    }

    static void clear() {
        SCREENS.clear();
        camera = null;
    }

    public interface Look {
        void from(Vec3 at, float yaw, float pitch);
    }

    /** Where the camera stands and looks. */
    public static void look(Look look) {
        if (camera != null) {
            look.from(camera.at, camera.yaw, camera.pitch);
        }
    }

    static int screens() {
        return SCREENS.size();
    }

    static Prop screen(int number) {
        return SCREENS.get(number);
    }

    static Prop camera() {
        return camera;
    }

    /** The camera, if it is in the dimension you are in. */
    static Prop camera(Minecraft mc) {
        return camera != null && mc.level != null && camera.dimension.equals(dimension(mc)) ? camera : null;
    }

    /** It films what you see right now. */
    static void putCamera(Minecraft mc) {
        camera = new Prop(dimension(mc), mc.player.getEyePosition(), mc.player.getYRot(), mc.player.getXRot());
    }

    /** Flat on the wall you look at, or standing on the ground there, turned to you. */
    static void putScreen(Minecraft mc) {
        if (SCREENS.size() == MOST_SCREENS) {
            SCREENS.removeFirst();
        }
        Vec3 look = mc.player.getViewVector(1);
        Vec3 at = mc.player.getEyePosition().add(look.x * 4, look.y * 4, look.z * 4);
        float yaw = mc.player.getYRot() + 180;
        if (mc.player.pick(REACH, 1, false) instanceof BlockHitResult hit && hit.getType() == HitResult.Type.BLOCK) {
            at = hit.getLocation();
            if (hit.getDirection().getAxis().isHorizontal()) {
                yaw = hit.getDirection().toYRot();
                at = at.add(forward(yaw, 0).scale(0.08));
            } else if (hit.getDirection().getStepY() > 0) {
                at = at.add(0, HIGH / 2 + 0.1, 0);
            }
        }
        SCREENS.add(new Prop(dimension(mc), at, yaw, 0));
    }

    private static Vec3 forward(double yaw, double pitch) {
        double y = Math.toRadians(yaw);
        double p = Math.toRadians(pitch);
        return new Vec3(-Math.sin(y) * Math.cos(p), -Math.sin(p), Math.cos(y) * Math.cos(p));
    }

    public static void submit(Minecraft mc, PoseStack stack, SubmitNodeCollector out) {
        if (mc.level == null) {
            return;
        }
        String here = dimension(mc);
        Vec3 eye = Compat.camera(mc).position();
        for (int i = 0; i < SCREENS.size(); i++) {
            Prop p = SCREENS.get(i);
            if (p.dimension.equals(here)) {
                screen(stack, out, p, eye, Call.slotFor(Call.contentForScreen(i), ""));
            }
        }
        for (Shared.Player other : Shared.players()) {
            for (Shared.Thing thing : other.screens) {
                Prop p = thing.prop();
                if (p.dimension.equals(here) && eye.distanceTo(p.at) < SEEN) {
                    screen(stack, out, p, eye, Call.slotFor(thing.shows, other.from));
                }
            }
            if (other.camera != null && other.camera.dimension.equals(here) && eye.distanceTo(other.camera.prop().at) < SEEN) {
                camera(stack, out, other.camera.prop(), eye, other.camera.live);
            }
        }
        if (camera(mc) != null && !Film.filming() && eye.distanceTo(camera.at) > 0.9) { // or it would block your view
            camera(stack, out, camera, eye, Call.active() && Call.show == Call.Show.WORLD);
        }
    }

    private static void screen(PoseStack stack, SubmitNodeCollector out, Prop p, Vec3 eye, int slot) {
        panel(stack, out, p, eye, -1, 0.06, -0.02, 0xFF18181C);
        int color = slot < 0 ? 0xFF303038 : 0xFFFFFFFF;
        panel(stack, out, p, eye, slot, 0, 0, color);
        panel(stack, out, new Prop(p.dimension, p.at, p.yaw + 180, 0), eye, slot, 0, 0.04, color); // also for who stands behind it
    }

    private static void camera(PoseStack stack, SubmitNodeCollector out, Prop p, Vec3 eye, boolean live) {
        box(stack, out, p, eye, 0.22, 0.16, -0.5, -0.08, 0xFF26262B);
        box(stack, out, p, eye, 0.09, 0.09, -0.08, 0, 0xFF6FA8DC);
        if (live) {
            box(stack, out, p.above(0.2), eye, 0.03, 0.03, -0.14, -0.08, 0xFFFF3030);
        }
    }

    /** One side of a screen. slot: the picture on it, or -1 for a plain color. */
    private static void panel(PoseStack stack, SubmitNodeCollector out, Prop p, Vec3 eye, int slot, double edge, double depth, int color) {
        Vec3 f = forward(p.yaw, 0);
        Vec3 side = new Vec3(f.z, 0, -f.x).scale(WIDE / 2 + edge); // to the right for who looks at it
        Vec3 up = new Vec3(0, HIGH / 2 + edge, 0);
        Vec3 middle = p.at.subtract(eye).add(f.scale(depth));
        out.submitCustomGeometry(stack, RenderTypes.entityCutout(Compat.pictureTexture(slot)), (pose, to) ->
                quad(pose, to, middle, side, up, color));
    }

    private static void quad(PoseStack.Pose pose, VertexConsumer to, Vec3 middle, Vec3 side, Vec3 up, int color) {
        corner(pose, to, middle.subtract(side).add(up), 0, 0, color);
        corner(pose, to, middle.subtract(side).subtract(up), 0, 1, color);
        corner(pose, to, middle.add(side).subtract(up), 1, 1, color);
        corner(pose, to, middle.add(side).add(up), 1, 0, color);
    }

    private static void corner(PoseStack.Pose pose, VertexConsumer to, Vec3 at, float u, float v, int color) {
        to.addVertex(pose, (float) at.x, (float) at.y, (float) at.z).setColor(color).setUv(u, v)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(BRIGHT).setNormal(pose, 0, 1, 0);
    }

    /** from and to: how far in front of the middle it begins and ends. */
    private static void box(PoseStack stack, SubmitNodeCollector out, Prop p, Vec3 eye, double w, double h, double from, double to, int color) {
        Vec3 f = forward(p.yaw, p.pitch);
        double y = Math.toRadians(p.yaw);
        Vec3 side = new Vec3(Math.cos(y), 0, Math.sin(y));
        Vec3 up = f.cross(side).normalize();
        Vec3 middle = p.at.subtract(eye).add(f.scale((from + to) / 2));
        Vec3 half = f.scale((to - from) / 2);
        Vec3 x = side.scale(w);
        Vec3 z = up.scale(h);
        out.submitCustomGeometry(stack, RenderTypes.entityCutout(Compat.pictureTexture(-1)), (pose, c) -> {
            int dark = 0xFF000000 | (color & 0xFEFEFE) >> 1;
            quad(pose, c, middle.add(half), x, z, color);
            quad(pose, c, middle.subtract(half), x, z, color);
            quad(pose, c, middle.add(x), half, z, dark);
            quad(pose, c, middle.subtract(x), half, z, dark);
            quad(pose, c, middle.add(z), x, half, color);
            quad(pose, c, middle.subtract(z), x, half, dark);
        });
    }
}
