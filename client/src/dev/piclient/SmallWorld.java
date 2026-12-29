package dev.piclient;

import com.mojang.blaze3d.framegraph.FrameGraphBuilder;
import com.mojang.blaze3d.pipeline.RenderTarget;
import com.mojang.blaze3d.resource.GraphicsResourceAllocator;
import com.mojang.blaze3d.resource.ResourceHandle;
import java.util.HashMap;
import java.util.Map;
import java.util.Set;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.PostChain;
import net.minecraft.resources.Identifier;

/**
 * Draws the 3D world with fewer pixels and stretches it over the window. The hand, HUD and menus stay sharp. The picture of
 * the camera in the world is small in the end, so that one needs few pixels from the start.
 */
public final class SmallWorld {
    private static final Identifier FULL = Identifier.withDefaultNamespace("main");
    private static final Identifier SMALL = Identifier.fromNamespaceAndPath(Bloom.NAMESPACE, "small");
    private static final Identifier STRETCH = Identifier.fromNamespaceAndPath(Bloom.NAMESPACE, "stretch");
    private static RenderTarget small;
    private static RenderTarget film;

    private SmallWorld() {}

    /** What to draw the world on instead, or null to draw it as usual. */
    public static RenderTarget begin(RenderTarget full) {
        if (Film.filming() && Compat.canScale() && stretch() != null) {
            if (film == null) {
                film = Compat.newTarget(full, Jpeg.WIDTH * 2, Jpeg.HEIGHT * 2);
            }
            return full.width > film.width ? film : null;
        }
        if (Settings.resolution >= 100 || !Compat.canScale() || stretch() == null) {
            if (small != null && !Tuner.busy()) {
                small.destroyBuffers();
                small = null;
            }
            return null;
        }
        int w = Math.max(1, full.width * Settings.resolution / 100);
        int h = Math.max(1, full.height * Settings.resolution / 100);
        if (small == null) {
            small = Compat.newTarget(full, w, h);
        } else if (small.width != w || small.height != h) {
            small.resize(w, h);
        }
        return small;
    }

    private static PostChain stretch() {
        return Minecraft.getInstance().getShaderManager().getPostChain(STRETCH, Set.of(FULL, SMALL));
    }

    public static void end(RenderTarget full, GraphicsResourceAllocator pool) {
        FrameGraphBuilder frame = new FrameGraphBuilder();
        Map<Identifier, ResourceHandle<RenderTarget>> targets = new HashMap<>();
        targets.put(FULL, frame.importExternal("main", full));
        targets.put(SMALL, frame.importExternal("small", Film.filming() ? film : small));
        stretch().addToFrame(frame, full.width, full.height, new PostChain.TargetBundle() {
            @Override
            public void replace(Identifier id, ResourceHandle<RenderTarget> target) {
                targets.put(id, target);
            }

            @Override
            public ResourceHandle<RenderTarget> get(Identifier id) {
                return targets.get(id);
            }
        });
        frame.execute(pool);
    }
}
