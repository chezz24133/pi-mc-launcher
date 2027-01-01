package dev.piclient.mixin;

import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import dev.piclient.BentPart;
import dev.piclient.Emotes;
import dev.piclient.Hand;
import dev.piclient.Joint;
import java.util.List;
import java.util.Map;
import net.minecraft.client.model.geom.ModelPart;
import org.joml.Matrix4f;
import org.joml.Vector3f;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Lets an arm or a leg bend during an emote. Everything else is drawn as always. The low priority puts this before mods that
 * draw parts in their own way, like 3D Skin Layers: they only know straight ones.
 */
@Mixin(value = ModelPart.class, priority = 100)
abstract class ModelPartMixin implements BentPart {
    @Shadow public boolean visible;
    @Shadow public boolean skipDraw;
    @Shadow @Final private List<ModelPart.Cube> cubes;
    @Shadow @Final private Map<String, ModelPart> children;
    @Unique private float piclient$turn;
    @Unique private float piclient$at;
    @Unique private float[] piclient$fingers;
    @Unique private boolean piclient$right;

    @Shadow public abstract void translateAndRotate(PoseStack poses);

    @Override
    public void piclient$bend(float turn, float at) {
        piclient$turn = turn;
        piclient$at = at;
    }

    @Override
    public float piclient$bend() {
        return piclient$turn;
    }

    @Override
    public float piclient$bendAt() {
        return piclient$at;
    }

    @Override
    public void piclient$hand(float[] fingers, boolean right) {
        piclient$fingers = fingers;
        piclient$right = right;
    }

    @Override
    public float[] piclient$hand() {
        return piclient$fingers;
    }

    @Inject(method = "resetPose", at = @At("HEAD"))
    private void piclient$straight(CallbackInfo ci) {
        piclient$turn = 0;
        piclient$fingers = null;
    }

    @Inject(method = "render(Lcom/mojang/blaze3d/vertex/PoseStack;Lcom/mojang/blaze3d/vertex/VertexConsumer;III)V", at = @At("HEAD"), cancellable = true)
    private void piclient$bent(PoseStack poses, VertexConsumer out, int light, int overlay, int color, CallbackInfo ci) {
        if (piclient$drawBent(poses, out, light, overlay, color)) {
            ci.cancel();
        }
    }

    @Override
    public boolean piclient$drawBent(PoseStack poses, VertexConsumer out, int light, int overlay, int color) {
        if (!Joint.bent(piclient$turn) && piclient$fingers == null) {
            return false;
        }
        if (!visible) {
            return true;
        }
        if (Joint.bent(piclient$turn)) {
            Emotes.drewBent(piclient$at == Joint.ELBOW ? "arm" : "leg");
        }
        poses.pushPose();
        translateAndRotate(poses);
        if (!skipDraw) {
            piclient$draw(poses.last(), out, light, overlay, color);
        }
        for (ModelPart child : children.values()) {
            // A sleeve sits exactly on its arm and bends with it
            boolean sleeve = child.x == 0 && child.y == 0 && child.z == 0 && child.xRot == 0 && child.yRot == 0 && child.zRot == 0;
            Joint.Bending bending = (Joint.Bending) (Object) child;
            float before = bending.piclient$bend();
            float beforeAt = bending.piclient$bendAt();
            float[] hand = bending.piclient$hand();
            if (sleeve) {
                bending.piclient$hand(piclient$fingers, piclient$right);
                bending.piclient$bend(piclient$turn, piclient$at);
            }
            child.render(poses, out, light, overlay, color);
            bending.piclient$bend(before, beforeAt);
            bending.piclient$hand(hand, piclient$right);
        }
        poses.popPose();
        return true;
    }

    @Unique
    private void piclient$draw(PoseStack.Pose pose, VertexConsumer out, int light, int overlay, int color) {
        Matrix4f place = pose.pose();
        Hand.Out quads = (four, normal) -> {
            Vector3f to = pose.transformNormal(normal.x, normal.y, normal.z, new Vector3f());
            for (Joint.Corner c : four) {
                Vector3f p = place.transformPosition(new Vector3f(c.x(), c.y(), c.z()).div(16));
                out.addVertex(p.x, p.y, p.z, color, c.u(), c.v(), overlay, light, to.x, to.y, to.z);
            }
        };
        for (ModelPart.Cube cube : cubes) {
            Joint.Corner[][] sides = new Joint.Corner[cube.polygons.length][];
            for (int side = 0; side < sides.length; side++) {
                ModelPart.Vertex[] from = cube.polygons[side].vertices();
                sides[side] = new Joint.Corner[from.length];
                for (int i = 0; i < from.length; i++) {
                    sides[side][i] = new Joint.Corner(from[i].x(), from[i].y(), from[i].z(), from[i].u(), from[i].v());
                }
            }
            if (piclient$fingers != null && Hand.draw(sides, piclient$right, piclient$fingers, piclient$turn, quads)) {
                Emotes.drewBent("finger");
                continue;
            }
            for (int side = 0; side < sides.length; side++) {
                Vector3f normal = new Vector3f(cube.polygons[side].normal());
                Joint.side(sides[side], piclient$turn, piclient$at,
                        (four, lower) -> quads.quad(four, lower ? new Vector3f(normal).rotateX(piclient$turn) : normal));
            }
        }
    }
}
