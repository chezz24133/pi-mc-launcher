package dev.piclient;

import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import java.io.IOException;
import java.nio.file.Files;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.RenderLayer;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.texture.OverlayTexture;

/** Lids, brows and a mouth in front of a player's skin. All sizes are in pixels of the skin. */
public final class FaceLayer extends RenderLayer<AvatarRenderState, PlayerModel> {
    private static final int TONGUE = 0xC05F63;
    private static final int TEETH = 0xF2EEE6;
    private static final float HAT = hat();

    public FaceLayer(RenderLayerParent<AvatarRenderState, PlayerModel> parent) {
        super(parent);
    }

    /** How much bigger than the head the hat is: half a pixel on each side, or more with the mod 3D Skin Layers. */
    private static float hat() {
        FabricLoader loader = FabricLoader.getInstance();
        if (!loader.isModLoaded("skinlayers3d")) {
            return 1.125f;
        }
        float size = 1.18f;
        try {
            Matcher found = Pattern.compile("\"headVoxelSize\"\\s*:\\s*([\\d.]+)").matcher(Files.readString(loader.getConfigDir().resolve("skinlayers.json")));
            size = found.find() ? Float.parseFloat(found.group(1)) : size;
        } catch (IOException | NumberFormatException e) {
            // As big as it is without a change
        }
        return Math.clamp(size, 1.125f, 1.5f);
    }

    @Override
    public void submit(PoseStack stack, SubmitNodeCollector out, int light, AvatarRenderState state, float yRot, float xRot) {
        Face.Look look = ((Emotes.Holder) state).piclient$face();
        if (look == null || state.isInvisible) {
            return;
        }
        boolean hat = state.showHat;
        stack.pushPose();
        getParentModel().root().translateAndRotate(stack);
        getParentModel().head.translateAndRotate(stack);
        // Before the player, so that a see-through hat colors the face instead of hiding it
        out.order(-1).submitCustomGeometry(stack, RenderTypes.entityCutout(Compat.pictureTexture(-1)), (pose, to) -> new Pen(pose, to, light, look, hat).draw());
        stack.popPose();
    }

    private record Pen(PoseStack.Pose pose, VertexConsumer to, int light, Face.Look look, boolean showsHat) {
        void draw() {
            Face face = look.face();
            Face.Box[] eyes = face.pair(Face.EYE);
            Face.Box[] brows = face.pair(Face.BROW);
            for (Face.Box eye : eyes) {
                if (eye != null) {
                    lid(eye);
                }
            }
            for (int i = 0; i < Math.max(eyes.length, brows.length); i++) {
                Face.Box own = i < brows.length ? brows[i] : null;
                if (own != null) {
                    if (Math.abs(look.raised()) > 0.02) {
                        quad(own.x1(), own.y1(), own.x2(), own.y2(), 0, 0, on(own), 0.02f, face.lid);
                    }
                    brow(own, own.y1(), own.h());
                } else if (i < eyes.length && eyes[i] != null && face.brows > 0) {
                    brow(eyes[i], eyes[i].y1() - 0.8f, 0.6f);
                }
            }
            Face.Box mouth = face.box(Face.MOUTH, 0, Face.SIZE);
            if (mouth != null && look.open() > 0.05) {
                mouth(mouth);
            }
        }

        private void lid(Face.Box eye) {
            float to = eye.h() * look.closed();
            if (to > 0.02) {
                boolean hat = on(eye);
                quad(eye.x1(), eye.y1(), eye.x2(), eye.y1() + to, 0, 0, hat, 0.03f, look.face().lid);
                quad(eye.x1(), eye.y1() + to - Math.min(0.2f, to), eye.x2(), eye.y1() + to, 0, 0, hat, 0.04f, Face.shade(look.face().lid, 0.6));
            }
        }

        /** Goes up as a whole, and its inner end goes up a bit more, or down for a stern look. */
        private void brow(Face.Box over, float y, float high) {
            float up = look.raised() * 0.85f;
            float inner = look.raised() * 0.3f;
            boolean whole = over.w() > 4;
            boolean left = over.x1() < Face.SIZE / 2;
            float a = up + (whole || left ? 0 : inner);
            float b = up + (whole || !left ? 0 : inner);
            quad(over.x1(), Math.max(0, y - a), over.x2(), Math.max(0, y - a) + high, a - b, a - b, on(over), 0.06f, look.face().brow);
        }

        private void mouth(Face.Box box) {
            float open = look.open();
            float half = box.w() / 2f * (1.05f - 0.2f * open);
            float middle = box.x1() + box.w() / 2f;
            float high = 0.25f + 1.55f * open;
            float top = box.y1() + box.h() / 2f - high * 0.4f;
            float bottom = Math.min(Face.SIZE - 0.05f, top + high);
            boolean hat = on(box);
            quad(middle - half, top, middle + half, bottom, 0, 0, hat, 0.03f, look.face().mouth);
            if (high > 0.75) {
                quad(middle - half * 0.8f, top, middle + half * 0.8f, top + 0.22f, 0, 0, hat, 0.04f, TEETH);
                quad(middle - half * 0.6f, bottom - high * 0.3f, middle + half * 0.6f, bottom, 0, 0, hat, 0.04f, TONGUE);
            }
        }

        /** Is this part of the face painted on the hat? Then it moves there. A see-through hat is only something in front of it. */
        private boolean on(Face.Box box) {
            int covered = 0;
            for (int y = box.y1(); y < box.y2(); y++) {
                for (int x = box.x1(); x < box.x2(); x++) {
                    covered += look.hat()[y * Face.SIZE + x] >>> 24 > 200 ? 1 : 0;
                }
            }
            return showsHat && covered > 0 && covered * 2 >= box.w() * box.h();
        }

        /** y1 and y2 are for the left side, the right side is lower by the given amounts. */
        private void quad(float x1, float y1, float x2, float y2, float top, float bottom, boolean hat, float before, int color) {
            corner(x1, y1, hat, before, 0, 0, color);
            corner(x1, y2, hat, before, 0, 1, color);
            corner(x2, y2 + bottom, hat, before, 1, 1, color);
            corner(x2, y1 + top, hat, before, 1, 0, color);
        }

        private void corner(float x, float y, boolean hat, float before, float u, float v, int color) {
            float size = hat ? HAT : 1;
            to.addVertex(pose, (x - 4) * size / 16, ((y - 4) * size - 4) / 16, -(4 * size + before) / 16).setColor(0xFF000000 | color).setUv(u, v)
                    .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, 0, 0, -1);
        }
    }
}
