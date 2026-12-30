package dev.piclient;

import com.mojang.blaze3d.framegraph.FrameGraphBuilder;
import com.mojang.blaze3d.pipeline.RenderTarget;
import com.mojang.blaze3d.resource.GraphicsResourceAllocator;
import com.mojang.blaze3d.resource.ResourceHandle;
import java.util.HashMap;
import java.util.Map;
import java.util.Set;
import net.minecraft.client.CameraType;
import net.minecraft.client.Minecraft;
import net.minecraft.client.Screenshot;
import net.minecraft.client.renderer.PostChain;
import net.minecraft.resources.Identifier;

/**
 * Takes the pictures for a call: of what you see, or from the camera you put into the world. For that one the game draws
 * an extra frame that never reaches the window.
 */
public final class Film {
    private static final Identifier FULL = Identifier.withDefaultNamespace("main");
    private static final Identifier SMALL = Identifier.fromNamespaceAndPath(Bloom.NAMESPACE, "small");
    private static final Identifier SHRINK = Identifier.fromNamespaceAndPath(Bloom.NAMESPACE, "shrink");
    private static RenderTarget small;
    private static long next;
    private static final int MOST_WAITING = 3;
    private static int waiting; // pictures still on their way from the graphics chip
    private static int usual; // frames for the window since the last one of the camera
    private static boolean filming;
    private static CameraType before;
    private static Boolean smartBefore;

    private Film() {}

    /** The frame being drawn is the one of the camera in the world. */
    public static boolean filming() {
        return filming;
    }

    private static boolean due(Call.Show what) {
        return Call.active() && Call.show == what && waiting < MOST_WAITING && System.nanoTime() - next >= 0;
    }

    /** Before a frame. Returns true if one for the camera has to be drawn first; {@link #end} has to follow it. */
    public static boolean begin(Minecraft mc) {
        if (!filming) {
            Call.frame();
            Video.frame();
            Music.frame();
            usual++;
        }
        boolean live = Call.active() && Call.show == Call.Show.WORLD && mc.player != null && Props.camera(mc) != null;
        if (live != (smartBefore != null)) { // what one camera can't see would be missing for the other
            if (live) {
                smartBefore = mc.smartCull;
                mc.smartCull = false;
            } else {
                mc.smartCull = smartBefore;
                smartBefore = null;
            }
        }
        if (filming || !live || usual < 2 || !due(Call.Show.WORLD)) { // at least every second frame is for you
            return false;
        }
        filming = true;
        usual = 0;
        before = mc.options.getCameraType();
        mc.options.setCameraType(CameraType.THIRD_PERSON_BACK); // you are in the picture, and your hand isn't
        return true;
    }

    public static void end(Minecraft mc) {
        filming = false;
        mc.options.setCameraType(before);
    }

    /** The world is drawn, menus and chat are not: nobody else has to read those. */
    public static void worldDrawn(Minecraft mc, GraphicsResourceAllocator pool) {
        if (!filming && !due(Call.Show.GAME)) {
            return;
        }
        Set<Identifier> names = Set.of(FULL, SMALL);
        PostChain shrink = mc.getShaderManager().getPostChain(SHRINK, names);
        RenderTarget full = Compat.mainTarget(mc);
        if (shrink == null) {
            return;
        }
        if (small == null) {
            small = Compat.newTarget(full, Jpeg.WIDTH, Jpeg.HEIGHT);
        }
        long now = System.nanoTime();
        next = Math.max(next + Call.pause(), now - Call.pause() / 2); // a late one must not delay all that follow
        FrameGraphBuilder frame = new FrameGraphBuilder();
        Map<Identifier, ResourceHandle<RenderTarget>> targets = new HashMap<>();
        targets.put(FULL, frame.importExternal("main", full));
        targets.put(SMALL, frame.importExternal("small", small));
        shrink.addToFrame(frame, full.width, full.height, new PostChain.TargetBundle() {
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
        waiting++;
        Call.Show what = filming ? Call.Show.WORLD : Call.Show.GAME;
        Screenshot.takeScreenshot(small, image -> {
            waiting--;
            try (image) {
                Call.filmed(what, image.getPixels());
            }
        });
    }
}
