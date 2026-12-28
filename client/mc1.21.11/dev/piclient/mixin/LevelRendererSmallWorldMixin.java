package dev.piclient.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.mojang.blaze3d.buffers.GpuBufferSlice;
import com.mojang.blaze3d.pipeline.RenderTarget;
import com.mojang.blaze3d.resource.GraphicsResourceAllocator;
import dev.piclient.SmallWorld;
import net.minecraft.client.Camera;
import net.minecraft.client.DeltaTracker;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.LevelRenderer;
import org.joml.Matrix4f;
import org.joml.Vector4f;
import org.spongepowered.asm.mixin.Mixin;

@Mixin(LevelRenderer.class)
abstract class LevelRendererSmallWorldMixin {
    @WrapMethod(method = "renderLevel")
    private void piclient$smaller(GraphicsResourceAllocator pool, DeltaTracker time, boolean outline, Camera camera, Matrix4f a, Matrix4f b,
            Matrix4f c, GpuBufferSlice fog, Vector4f fogColor, boolean sky, Operation<Void> draw) {
        Minecraft mc = Minecraft.getInstance();
        RenderTarget full = mc.getMainRenderTarget();
        RenderTarget small = SmallWorld.begin(full);
        if (small == null) {
            draw.call(pool, time, outline, camera, a, b, c, fog, fogColor, sky);
            return;
        }
        ((MainTargetAccessor) mc).piclient$setMainRenderTarget(small);
        try {
            draw.call(pool, time, outline, camera, a, b, c, fog, fogColor, sky);
        } finally {
            ((MainTargetAccessor) mc).piclient$setMainRenderTarget(full);
        }
        SmallWorld.end(full, pool);
    }
}
