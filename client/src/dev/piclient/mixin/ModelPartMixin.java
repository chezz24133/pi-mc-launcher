package dev.piclient.mixin;

import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import dev.piclient.Emotes;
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
abstract class ModelPartMixin implements Joint.Bending {
    @Shadow public boolean visible;
    @Shadow public boolean skipDraw;
    @Shadow @Final private List<ModelPart.Cube> cubes;
    @Shadow @Final private Map<String, ModelPart> children;
    @Unique private float piclient$turn;
    @Unique private float piclient$at;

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

    @Inject(method = "resetPose", at = @At("HEAD"))
    private void piclient$straight(CallbackInfo ci) {
        piclient$turn = 0;
    }

    @Inject(method = "render(Lcom/mojang/blaze3d/vertex/PoseStack;Lcom/mojang/blaze3d/vertex/VertexConsumer;III)V", at = @At("HEAD"), cancellable = true)
    private void piclient$bent(PoseStack poses, VertexConsumer out, int light, int overlay, int color, CallbackInfo ci) {
        if (!Joint.bent(piclient$turn)) {
            return;
        }
        ci.cancel();
        if (!visible) {
            return;
        }
        Emotes.drewBent(piclient$at == Joint.ELBOW ? "arm" : "leg");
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
            if (sleeve) {
                bending.piclient$bend(piclient$turn, piclient$at);
            }
            child.render(poses, out, light, overlay, color);
            bending.piclient$bend(before, beforeAt);
        }
        poses.popPose();
    }

    @Unique
    private void piclient$draw(PoseStack.Pose pose, VertexConsumer out, int light, int overlay, int color) {
        Matrix4f place = pose.pose();
        for (ModelPart.Cube cube : cubes) {
            for (ModelPart.Polygon side : cube.polygons) {
                ModelPart.Vertex[] from = side.vertices();
                Joint.Corner[] corners = new Joint.Corner[from.length];
                for (int i = 0; i < from.length; i++) {
                    corners[i] = new Joint.Corner(from[i].x(), from[i].y(), from[i].z(), from[i].u(), from[i].v());
                }
                Joint.side(corners, piclient$turn, piclient$at, (four, lower) -> {
                    Vector3f to = new Vector3f(side.normal());
                    if (lower) {
                        to.rotateX(piclient$turn);
                    }
                    pose.transformNormal(to.x, to.y, to.z, to);
                    for (Joint.Corner c : four) {
                        Vector3f p = place.transformPosition(new Vector3f(c.x(), c.y(), c.z()).div(16));
                        out.addVertex(p.x, p.y, p.z, color, c.u(), c.v(), overlay, light, to.x, to.y, to.z);
                    }
                });
            }
        }
    }
}
