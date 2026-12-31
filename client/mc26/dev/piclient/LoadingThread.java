package dev.piclient;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Locale;
import java.util.concurrent.locks.LockSupport;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.client.Minecraft;
import net.minecraft.util.Util;
import org.lwjgl.opengl.GL;
import org.lwjgl.sdl.SDLError;
import org.lwjgl.sdl.SDLVideo;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Draws the loading screen while the game is too busy to do so. The game begins in a hidden window of its own, and only moves
 * to the visible one with its first picture. Until all is loaded it stays there, and this thread has the visible one.
 */
public final class LoadingThread extends Thread {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final long PICTURE = 1_000_000_000 / 60;
    private static LoadingThread running;
    private static Runnable later;
    private static boolean asked;

    private final long window;
    private final long context;
    private volatile int width;
    private volatile int height;
    private volatile boolean enough;

    private LoadingThread(long window, long context, int width, int height) {
        super("Pi Client loading screen");
        this.window = window;
        this.context = context;
        this.width = width;
        this.height = height;
        setDaemon(true);
        setPriority(MAX_PRIORITY);
    }

    /** Once the game has its window. Does nothing with Vulkan, and on a Mac, where only the first thread may draw. */
    public static void begin(long window, int width, int height) {
        if (asked || !Feature.LOADING.on()) {
            return;
        }
        asked = true;
        String without = start(window, width, height);
        if (without != null) {
            LOG.info("Loading screen: without its own thread, {}", without);
        }
    }

    /** Returns why not, or null. */
    private static String start(long window, int width, int height) {
        if (Util.getPlatform() == Util.OS.OSX) {
            return "as this is a Mac";
        }
        long own = SDLVideo.SDL_GL_GetCurrentContext();
        long hidden = SDLVideo.SDL_GL_GetCurrentWindow();
        if (own == 0 || hidden == 0) {
            return "as the game doesn't use OpenGL";
        }
        if (hidden == window) {
            return "as the game already draws in its window";
        }
        if (!Trust.ask()) {
            return "as it went wrong before";
        }
        long context = SDLVideo.SDL_GL_CreateContext(window);
        if (!SDLVideo.SDL_GL_MakeCurrent(hidden, own)) {
            throw new IllegalStateException("Can't go back to the hidden window");
        }
        if (context == 0) {
            Trust.keep();
            return "as there is no second context: " + SDLError.SDL_GetError();
        }
        running = new LoadingThread(window, context, width, height);
        running.start();
        return null;
    }

    /** Is the visible window taken? Then the game must not draw there yet. */
    public static boolean busy() {
        if (running != null && !running.isAlive()) {
            finish();
        }
        return running != null;
    }

    /** What the game wanted to do with its visible window. Only the last one counts. */
    public static void later(Runnable what) {
        later = what;
    }

    public static void size(int width, int height) {
        if (running != null) {
            running.width = width;
            running.height = height;
        }
    }

    /** Gives the visible window to the game. */
    public static void finish() {
        LoadingThread thread = running;
        if (thread == null) {
            return;
        }
        thread.enough = true;
        boolean interrupted = false;
        while (thread.isAlive()) {
            try {
                thread.join();
            } catch (InterruptedException e) {
                interrupted = true;
            }
        }
        if (interrupted) {
            Thread.currentThread().interrupt();
        }
        running = null;
        SDLVideo.SDL_GL_DestroyContext(thread.context);
        Runnable what = later;
        later = null;
        if (what != null) {
            what.run();
        }
        Trust.keep();
    }

    /** Another mod may have taken the loading screen away. */
    public static void finishWithoutOverlay() {
        if (running != null && !Compat.loading(Minecraft.getInstance())) {
            finish();
        }
    }

    @Override
    public void run() {
        if (!SDLVideo.SDL_GL_MakeCurrent(window, context)) {
            LOG.warn("The loading screen can't have a thread here");
            return;
        }
        long begun = System.nanoTime();
        long last = begun;
        long longest = 0;
        int pictures = 0;
        GlPaper paper = null;
        LoadingLog log = null;
        try {
            GL.createCapabilities();
            SDLVideo.SDL_GL_SetSwapInterval(0); // nothing here may wait for a window that nobody sees
            paper = new GlPaper();
            log = LoadingLog.listen();
            float progress = 0;
            while (!enough) {
                long now = System.nanoTime();
                longest = pictures == 0 ? 0 : Math.max(longest, now - last);
                progress += (float) ((Math.clamp(Loading.progress.getAsDouble(), 0, 1) - progress) * Math.min(1, (now - last) / 2e8));
                last = now;
                paper.begin(width, height);
                Loading.draw(paper, progress, 1);
                words(paper, log.lines);
                paper.end();
                SDLVideo.SDL_GL_SwapWindow(window);
                if (pictures++ == 0) {
                    LOG.info("Loading screen: it has its own thread"); // the launcher closes its window then
                }
                LockSupport.parkNanos(now + PICTURE - System.nanoTime());
            }
        } catch (IOException | RuntimeException | LinkageError e) {
            LOG.warn("The loading screen can't have a thread here", e);
        } finally {
            LOG.info("Loading screen: {} pictures in {} s, the longest stood for {} ms", pictures, (last - begun) / 1_000_000_000, longest / 1_000_000);
            if (log != null) {
                log.end();
            }
            if (paper != null) {
                paper.free();
            }
            GL.setCapabilities(null);
            SDLVideo.SDL_GL_MakeCurrent(0, 0);
        }
    }

    /** What the game does right now, below the bar, and its memory above that. */
    private static void words(GlPaper paper, String[] lines) {
        paper.design();
        boolean classic = Loading.style() == LoadingArt.Style.CLASSIC;
        int quiet = Loading.style() == LoadingArt.Style.DAY ? 0xFFE0AFC2 : 0xFF7C7C7C; // on a red ground
        for (int i = 0; i < lines.length; i++) {
            paper.text(lines[i], 82, 742 + (i + 3 - lines.length) * 21, 19, i == lines.length - 1 ? 0xFFE0E0E0 : quiet);
        }
        Runtime java = Runtime.getRuntime();
        String memory = String.format(Locale.ROOT, "Memory %.1f / %.1f GB", (java.totalMemory() - java.freeMemory()) / 1e9, java.maxMemory() / 1e9);
        paper.text(memory, 1358 - paper.wide(memory, 19), classic ? 630 : 20, 19, classic ? quiet : 0xFFA0A0A0);
        paper.pop();
    }

    /** If the game didn't get through loading with this, it does without it the next time. After the second time for good. */
    private static final class Trust {
        private static final Path FILE = FabricLoader.getInstance().getConfigDir().resolve("pi-client-loading.txt");

        static boolean ask() {
            try {
                String was = Files.exists(FILE) ? Files.readString(FILE).trim() : "";
                switch (was) {
                    case "" -> Files.writeString(FILE, "first try");
                    case "again" -> Files.writeString(FILE, "last try");
                    case "first try" -> {
                        Files.writeString(FILE, "again");
                        LOG.info("The last start didn't get through loading, so the loading screen has no thread this time");
                        return false;
                    }
                    default -> {
                        return false;
                    }
                }
                return true;
            } catch (IOException e) {
                return false;
            }
        }

        static void keep() {
            try {
                Files.deleteIfExists(FILE);
            } catch (IOException e) {
                LOG.warn("Can't delete {}", FILE);
            }
        }
    }
}
