package dev.piclient;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.IntBuffer;
import java.nio.LongBuffer;
import java.util.function.BooleanSupplier;
import java.util.function.LongSupplier;
import net.minecraft.client.Minecraft;
import org.lwjgl.sdl.SDLCamera;
import org.lwjgl.sdl.SDLError;
import org.lwjgl.sdl.SDLInit;
import org.lwjgl.sdl.SDLPixels;
import org.lwjgl.sdl.SDLStdinc;
import org.lwjgl.sdl.SDL_CameraSpec;
import org.lwjgl.sdl.SDL_Surface;
import org.lwjgl.system.MemoryStack;

/** The first webcam of this computer, through SDL, which Minecraft brings along. It is closed again right after use. */
final class Webcam {
    static final boolean POSSIBLE = true;
    private static final int W = 640; // every webcam can do this size
    private static final int H = 480;
    private static final long PATIENCE = 8_000_000_000L;

    interface Taker {
        void take(int[] colors) throws IOException;
    }

    private Webcam() {}

    static void run(BooleanSupplier on, LongSupplier pause, Taker taker) throws IOException, InterruptedException {
        boolean ready = Minecraft.getInstance().submit(() -> SDLInit.SDL_InitSubSystem(SDLInit.SDL_INIT_CAMERA)).join();
        if (!ready) {
            throw new IOException("Webcam: " + SDLError.SDL_GetError());
        }
        IntBuffer cameras = SDLCamera.SDL_GetCameras();
        int first = cameras == null || !cameras.hasRemaining() ? 0 : cameras.get(0);
        if (cameras != null) {
            SDLStdinc.SDL_free(cameras);
        }
        if (first == 0) {
            if (Boolean.getBoolean("piclient.test")) {
                pattern(on, pause, taker);
                return;
            }
            throw new IOException("No webcam found");
        }
        long camera;
        try (MemoryStack stack = MemoryStack.stackPush()) {
            SDL_CameraSpec wish = SDL_CameraSpec.calloc(stack)
                    .set(SDLPixels.SDL_PIXELFORMAT_ABGR8888, SDLPixels.SDL_COLORSPACE_SRGB, W, H, 30, 1);
            camera = SDLCamera.SDL_OpenCamera(first, wish);
        }
        if (camera == 0) {
            throw new IOException("Webcam: " + SDLError.SDL_GetError());
        }
        try {
            read(camera, on, pause, taker);
        } finally {
            SDLCamera.SDL_CloseCamera(camera);
        }
    }

    private static void read(long camera, BooleanSupplier on, LongSupplier pause, Taker taker) throws IOException, InterruptedException {
        long last = System.nanoTime();
        long next = last;
        while (on.getAsBoolean()) {
            if (SDLCamera.SDL_GetCameraPermissionState(camera) == SDLCamera.SDL_CAMERA_PERMISSION_STATE_DENIED) {
                throw new IOException("Your system doesn't let the game use the webcam");
            }
            int[] colors = null;
            try (MemoryStack stack = MemoryStack.stackPush()) {
                LongBuffer time = stack.mallocLong(1);
                SDL_Surface frame = SDLCamera.SDL_AcquireCameraFrame(camera, time);
                if (frame != null) {
                    last = System.nanoTime();
                    if (last - next >= 0) {
                        next = Math.max(next + pause.getAsLong(), last - pause.getAsLong()); // the camera has its own rhythm
                        colors = shrink(frame);
                    }
                    SDLCamera.SDL_ReleaseCameraFrame(camera, frame);
                }
            }
            if (colors != null) {
                taker.take(colors);
            } else if (System.nanoTime() - last > PATIENCE) {
                throw new IOException("The webcam sends no pictures. Is another program using it?");
            } else {
                Thread.sleep(5);
            }
        }
    }

    /** Half the size, and without the top and bottom, which a wide picture has no room for. */
    private static int[] shrink(SDL_Surface frame) {
        ByteBuffer pixels = frame.pixels();
        if (pixels == null || frame.w() != W || frame.h() != H) {
            return null;
        }
        int[] colors = new int[Jpeg.WIDTH * Jpeg.HEIGHT];
        int top = (H - Jpeg.HEIGHT * 2) / 2;
        for (int y = 0; y < Jpeg.HEIGHT; y++) {
            int row = (top + y * 2) * frame.pitch();
            for (int x = 0; x < Jpeg.WIDTH; x++) {
                int at = row + x * 8;
                int under = at + frame.pitch() + 4;
                colors[y * Jpeg.WIDTH + x] = half(pixels, at, under) << 16 | half(pixels, at + 1, under + 1) << 8 | half(pixels, at + 2, under + 2);
            }
        }
        return colors;
    }

    private static int half(ByteBuffer pixels, int a, int b) {
        return (pixels.get(a) & 255) + (pixels.get(b) & 255) >> 1;
    }

    /** For tests on computers without a webcam: orange with a moving line. */
    private static void pattern(BooleanSupplier on, LongSupplier pause, Taker taker) throws IOException, InterruptedException {
        for (int turn = 0; on.getAsBoolean(); turn += 8) {
            int[] colors = new int[Jpeg.WIDTH * Jpeg.HEIGHT];
            for (int i = 0; i < colors.length; i++) {
                colors[i] = Math.abs(i % Jpeg.WIDTH - turn % 120) < 6 ? 0x2040FF : 0xFF8020;
            }
            taker.take(colors);
            Thread.sleep(pause.getAsLong() / 1_000_000);
        }
    }
}
