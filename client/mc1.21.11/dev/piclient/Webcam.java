package dev.piclient;

import java.io.IOException;
import java.util.function.BooleanSupplier;

/** This Minecraft has nothing that can open a webcam. */
final class Webcam {
    static final boolean POSSIBLE = false;

    interface Taker {
        void take(int[] colors) throws IOException;
    }

    private Webcam() {}

    static void run(BooleanSupplier on, long pause, Taker taker) throws IOException {
        throw new IOException("Webcams need Minecraft 26.3 or newer");
    }
}
