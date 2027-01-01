package dev.piclient;

import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;

/** Every ModelPart, see ModelPartMixin. */
public interface BentPart extends Joint.Bending {
    /** False if nothing is bent: then it has to be drawn as always. */
    boolean piclient$drawBent(PoseStack poses, VertexConsumer out, int light, int overlay, int color);
}
