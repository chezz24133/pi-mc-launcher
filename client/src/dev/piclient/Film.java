package dev.piclient;

import com.mojang.blaze3d.framegraph.FrameGraphBuilder;
import com.mojang.blaze3d.pipeline.RenderTarget;
import com.mojang.blaze3d.resource.GraphicsResourceAllocator;
import com.mojang.blaze3d.resource.ResourceHandle;
import java.util.HashMap;
import java.util.Map;
import java.util.Set;
import java.util.function.Consumer;
import net.minecraft.client.CameraType;
import net.minecraft.client.Minecraft;
import net.minecraft.client.Screenshot;
import net.minecraft.client.renderer.PostChain;
import net.minecraft.resources.Identifier;

/**
 * Takes the pictures for a call and for {@link Broadcast}: of what you see, or from the camera you put into the world. For that one the game draws
 * an extra frame that never reaches the window.
 */
public final class Film {
    private static final Identifier FULL = Identifier.withDefaultNamespace("main");
    private static final Identifier SMALL = Identifier.fromNamespaceAndPath(Bloom.NAMESPACE, "small");
    private static final Identifier SHRINK = Identifier.fromNamespaceAndPath(Bloom.NAMESPACE, "shrink");
    private static final int MOST_WAITING = 3;

    /** Someone who gets pictures, in a size of their own. */
    private static final class Taker {
        RenderTarget small;
        long next;
        int waiting; // pictures still on their way from the graphics chip

        boolean due() {
            return waiting < MOST_WAITING && System.nanoTime() - next >= 0;
        }
    }

    private static final Taker CALL = new Taker();
    private static final Taker STREAM = new Taker();
    private static final Taker REPLAY = new Taker();
    private static int usual; // frames for the window since the last one of the camera
    private static boolean filming;
    private static CameraType before;
    private static Boolean smartBefore;

    private Film() {}

    /** The frame being drawn is the one of the camera in the world. */
    public static boolean filming() {
        return filming;
    }

    private static boolean forCall(Call.Show what) {
        return Call.active() && Call.show == what;
    }

    private static boolean forStream(Minecraft mc, Call.Show what) {
        return Broadcast.live() && Broadcast.source(mc) == what;
    }

    /** How many lines the picture of the camera needs. */
    static int lines(Minecraft mc) {
        return forStream(mc, Call.Show.WORLD) ? Broadcast.size().h() : Jpeg.HEIGHT * 2;
    }

    /** Before a frame. Returns true if one for the camera has to be drawn first; {@link #end} has to follow it. */
    public static boolean begin(Minecraft mc) {
        if (!filming) {
            Call.frame();
            Video.frame();
            Music.frame();
            usual++;
        }
        boolean live = (forCall(Call.Show.WORLD) || forStream(mc, Call.Show.WORLD)) && mc.player != null && Props.camera(mc) != null;
        if (live != (smartBefore != null)) { // what one camera can't see would be missing for the other
            if (live) {
                smartBefore = mc.smartCull;
                mc.smartCull = false;
            } else {
                mc.smartCull = smartBefore;
                smartBefore = null;
            }
        }
        boolean due = forCall(Call.Show.WORLD) && CALL.due() || forStream(mc, Call.Show.WORLD) && STREAM.due();
        if (filming || !live || usual < 2 || !due) { // at least every second frame is for you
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
        Postcard.worldDrawn(mc);
        Call.Show what = filming ? Call.Show.WORLD : Call.Show.GAME;
        if (forCall(what) && CALL.due()) {
            take(mc, pool, CALL, Jpeg.WIDTH, Jpeg.HEIGHT, Call.pause(), colors -> Call.filmed(what, colors));
        }
        if (!filming && Clips.recording(mc) && REPLAY.due()) {
            take(mc, pool, REPLAY, Clips.W, Clips.H, Clips.PAUSE, Clips::filmed);
        }
        if (mc.level != null && forStream(mc, what) && STREAM.due()) {
            Broadcast.Size size = Broadcast.size();
            take(mc, pool, STREAM, size.w(), size.h(), Broadcast.pause(), colors -> Broadcast.filmed(colors, size.w(), size.h()));
        }
    }

    /** The window can have any shape. What doesn't fit into the picture is cut off on both sides, so nothing looks squeezed. */
    private static void take(Minecraft mc, GraphicsResourceAllocator pool, Taker taker, int w, int h, long pause, Consumer<int[]> give) {
        PostChain shrink = mc.getShaderManager().getPostChain(SHRINK, Set.of(FULL, SMALL));
        RenderTarget full = Compat.mainTarget(mc);
        if (shrink == null || full.width < 1 || full.height < 1) {
            return;
        }
        int[] whole = Broadcast.around(full.width, full.height, w, h);
        if (taker.small == null) {
            taker.small = Compat.newTarget(full, whole[0], whole[1]);
        } else if (taker.small.width != whole[0] || taker.small.height != whole[1]) {
            if (taker.waiting > 0) {
                return; // those are still being read
            }
            taker.small.resize(whole[0], whole[1]);
        }
        RenderTarget small = taker.small;
        long now = System.nanoTime();
        taker.next = Math.max(taker.next + pause, now - pause / 2); // a late one must not delay all that follow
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
        taker.waiting++;
        Screenshot.takeScreenshot(small, image -> {
            taker.waiting--;
            try (image) {
                give.accept(Broadcast.middle(image.getPixels(), whole[0], whole[1], w, h));
            }
        });
    }
}
