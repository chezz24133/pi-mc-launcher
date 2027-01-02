package dev.piclient;

import java.awt.image.BufferedImage;
import java.awt.image.DataBufferInt;
import java.io.BufferedInputStream;
import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import javax.imageio.IIOImage;
import javax.imageio.ImageIO;
import javax.imageio.ImageWriteParam;
import javax.imageio.ImageWriter;
import javax.imageio.stream.MemoryCacheImageOutputStream;
import net.minecraft.client.Minecraft;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * The camera in your world, or what you see, for other programs: OBS gets it from an address that only this computer can open,
 * and on Linux it can be a webcam. For that the launcher runs a helper (webcam.py), which gets the pictures as they are.
 */
public final class Broadcast {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");

    record Size(String title, int w, int h) {}

    static final List<Size> SIZES = List.of(new Size("360p", 640, 360), new Size("480p 4:3", 640, 480), new Size("720p", 1280, 720),
            new Size("1080p", 1920, 1080), new Size("Upright", 720, 1280), new Size("Square", 720, 720));
    static final int[] RATES = {15, 20, 30, 60};
    static final int PORT = 24580; // stays the same, so that OBS finds it again the next time
    private static final int MOST_VIEWERS = 8;
    private static final long AGAIN = 400; // milliseconds until the last picture is sent once more, so that nobody thinks it is over

    /** Colors are 0xRRGGBB. */
    private record Shot(int[] colors, int w, int h, long number) {}

    private record Packed(byte[] jpeg, long number) {}

    private static final Object NEWS = new Object();
    private static Shot shot; // these two belong to NEWS
    private static Packed packed;
    private static final AtomicInteger VIEWERS = new AtomicInteger();
    private static volatile ServerSocket door;
    private static volatile boolean webcam;
    private static volatile Process helper;
    private static volatile String webcamSays = "";
    private static volatile String obsSays = "";
    private static long shots;

    private Broadcast() {}

    // What the menu shows

    static boolean obs() {
        return door != null;
    }

    static boolean webcam() {
        return webcam;
    }

    static boolean webcamPossible() {
        return Integer.getInteger("piclient.webcam", 0) > 0;
    }

    static String address() {
        ServerSocket now = door;
        return "http://127.0.0.1:" + (now == null ? PORT : now.getLocalPort()) + "/";
    }

    static String obsStatus() {
        int watching = VIEWERS.get();
        return !obs() ? obsSays : watching == 0 ? "Waiting for OBS" : watching == 1 ? "OBS is connected" : watching + " programs are connected";
    }

    static String webcamStatus() {
        return webcamSays;
    }

    static Size size() {
        return SIZES.get(Settings.streamSize);
    }

    /** For the light in the HUD, or "" while nothing is on. */
    static String light() {
        boolean toObs = obs() && VIEWERS.get() > 0;
        boolean toApps = webcam && helper != null;
        if (toObs || toApps) {
            return toObs && toApps ? "LIVE: OBS and webcam" : toObs ? "LIVE: OBS" : "LIVE: webcam";
        }
        return webcam ? "Webcam: starting" : obs() ? "Waiting for OBS" : "";
    }

    // For Film

    /** Someone wants pictures right now. Without that, the game doesn't spend any time on them. */
    public static boolean live() {
        return webcam && helper != null || obs() && VIEWERS.get() > 0;
    }

    /** The camera, or what you see if there is none in this world. */
    static Call.Show source(Minecraft mc) {
        return Settings.streamView || mc.player == null || Props.camera(mc) == null ? Call.Show.GAME : Call.Show.WORLD;
    }

    static long pause() {
        return 1_000_000_000L / RATES[Settings.streamRate];
    }

    public static int perSecond() {
        return RATES[Settings.streamRate];
    }

    static void filmed(int[] colors, int w, int h) {
        if (w != size().w || h != size().h) {
            return; // it was on its way while you chose another size
        }
        synchronized (NEWS) {
            shot = new Shot(colors, w, h, ++shots);
            NEWS.notifyAll();
        }
    }

    // OBS

    static void obs(boolean on) {
        ServerSocket old = door;
        if (!on) {
            door = null;
            obsSays = "";
            close(old);
            synchronized (NEWS) {
                NEWS.notifyAll();
            }
        } else if (old == null) {
            IOException why = null;
            for (int port : new int[] {PORT, PORT + 1, PORT + 2}) { // a second game takes the next one
                try {
                    ServerSocket made = new ServerSocket();
                    made.setReuseAddress(!System.getProperty("os.name").startsWith("Windows")); // there, two could have the same
                    made.bind(new InetSocketAddress(InetAddress.getByAddress(new byte[] {127, 0, 0, 1}), port), 8);
                    door = made;
                    start("obs", () -> welcome(made));
                    LOG.info("Stream: open at {}", address());
                    return;
                } catch (IOException e) {
                    why = e;
                }
            }
            obsSays = "Can't open the address for OBS";
            LOG.warn("Stream: no address for OBS", why);
        }
    }

    private static void close(AutoCloseable what) {
        try {
            if (what != null) {
                what.close();
            }
        } catch (Exception e) {
            // it is gone either way
        }
    }

    private static void start(String name, Runnable work) {
        Thread thread = new Thread(work, "Pi Client " + name);
        thread.setDaemon(true);
        thread.start();
    }

    private static void welcome(ServerSocket mine) {
        start("pictures for OBS", () -> pack(mine));
        while (door == mine) {
            try {
                Socket guest = mine.accept();
                start("obs guest", () -> serve(mine, guest));
            } catch (IOException e) {
                if (door == mine) {
                    LOG.warn("Stream: the address for OBS is closed", e);
                    door = null;
                    obsSays = "The address for OBS was closed";
                }
            }
        }
        close(mine);
    }

    private static void serve(ServerSocket mine, Socket guest) {
        try (guest) {
            guest.setSoTimeout(5000);
            guest.setTcpNoDelay(true);
            List<String> asks = head(new BufferedInputStream(guest.getInputStream()));
            OutputStream out = guest.getOutputStream();
            String path = path(asks, mine.getLocalPort());
            if (path == null) {
                answer(out, "403 Forbidden", "text/plain", "Only for programs on this computer".getBytes(StandardCharsets.UTF_8));
            } else if (path.equals("/")) {
                answer(out, "200 OK", "text/html; charset=utf-8", PAGE.getBytes(StandardCharsets.UTF_8));
            } else if (path.equals("/camera.mjpg")) {
                stream(mine, out);
            } else {
                answer(out, "404 Not Found", "text/plain", "There is only / and /camera.mjpg".getBytes(StandardCharsets.UTF_8));
            }
        } catch (IOException | InterruptedException e) {
            // it hung up
        }
    }

    private static final String PAGE = """
            <!doctype html><meta charset="utf-8"><title>Pi Client camera</title>
            <style>html,body{margin:0;height:100%;background:#000;overflow:hidden}img{width:100%;height:100%;object-fit:contain;display:block}</style>
            <img id="camera" src="/camera.mjpg" alt="">
            <script>
            // The game was closed or left: try again until it is back
            const camera = document.getElementById("camera");
            camera.onerror = () => setTimeout(() => camera.src = "/camera.mjpg?" + Date.now(), 2000);
            </script>
            """;

    private static List<String> head(InputStream in) throws IOException {
        ByteArrayOutputStream line = new ByteArrayOutputStream();
        List<String> lines = new ArrayList<>();
        for (int read = 0; read < 16_384; read++) {
            int c = in.read();
            if (c < 0) {
                throw new IOException("Nothing asked");
            }
            if (c != '\n') {
                line.write(c);
                continue;
            }
            String text = line.toString(StandardCharsets.ISO_8859_1).strip();
            if (text.isEmpty()) {
                return lines;
            }
            lines.add(text);
            line.reset();
        }
        throw new IOException("Too long");
    }

    /**
     * What is asked for, or null if a web page on the internet asks. Your browser would let any page show this address, or reach it under
     * a name of its own.
     */
    static String path(List<String> asks, int port) {
        String[] first = asks.isEmpty() ? new String[0] : asks.get(0).split(" ");
        if (first.length < 2 || !first[0].equals("GET")) {
            return null;
        }
        String host = "";
        for (String line : asks.subList(1, asks.size())) {
            String lower = line.toLowerCase(Locale.ROOT);
            if (lower.startsWith("host:")) {
                host = lower.substring(5).strip();
            } else if (lower.startsWith("sec-fetch-site:") && !List.of("none", "same-origin").contains(lower.substring(15).strip())) {
                return null;
            } else if (lower.startsWith("origin:") && !lower.substring(7).strip().equals("http://127.0.0.1:" + port)) {
                return null;
            }
        }
        if (!host.equals("127.0.0.1:" + port) && !host.equals("localhost:" + port)) {
            return null;
        }
        return first[1].split("\\?")[0];
    }

    private static void answer(OutputStream out, String status, String kind, byte[] body) throws IOException {
        out.write(("HTTP/1.1 " + status + "\r\nContent-Type: " + kind + "\r\nContent-Length: " + body.length
                + "\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nConnection: close\r\n\r\n").getBytes(StandardCharsets.ISO_8859_1));
        out.write(body);
        out.flush();
    }

    private static void stream(ServerSocket mine, OutputStream out) throws IOException, InterruptedException {
        int viewers = VIEWERS.incrementAndGet();
        if (viewers == 1) { // what is left from the last time may be long ago, or have another size
            synchronized (NEWS) {
                shot = null;
                packed = null;
                NEWS.notifyAll();
            }
        }
        if (viewers > MOST_VIEWERS) {
            VIEWERS.decrementAndGet();
            answer(out, "503 Service Unavailable", "text/plain", "Too many programs".getBytes(StandardCharsets.UTF_8));
            return;
        }
        LOG.info("Stream: a program watches");
        try {
            out.write(("HTTP/1.1 200 OK\r\nContent-Type: multipart/x-mixed-replace; boundary=picture\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n")
                    .getBytes(StandardCharsets.ISO_8859_1));
            long seen = -1;
            while (door == mine) {
                Packed next;
                synchronized (NEWS) {
                    if (packed == null || packed.number == seen) {
                        NEWS.wait(AGAIN);
                    }
                    next = packed;
                }
                if (next != null) {
                    seen = next.number;
                    out.write(("--picture\r\nContent-Type: image/jpeg\r\nContent-Length: " + next.jpeg.length + "\r\n\r\n").getBytes(StandardCharsets.ISO_8859_1));
                    out.write(next.jpeg);
                    out.write("\r\n".getBytes(StandardCharsets.ISO_8859_1));
                    out.flush();
                }
            }
        } finally {
            VIEWERS.decrementAndGet();
            LOG.info("Stream: a program left");
        }
    }

    /** Makes JPEGs, once for everybody who watches. If that takes longer than the game needs, pictures in between are left out. */
    private static void pack(ServerSocket mine) {
        ImageWriter writer = ImageIO.getImageWritersByFormatName("jpeg").next();
        try {
            long seen = -1;
            long done = 0;
            while (door == mine) {
                Shot next;
                synchronized (NEWS) {
                    if (shot == null || shot.number == seen || VIEWERS.get() == 0) {
                        if (packed == null) { // OBS wants to see something right away
                            Size size = size();
                            next = new Shot(new int[size.w * size.h], size.w, size.h, 0);
                        } else {
                            NEWS.wait(AGAIN);
                            continue;
                        }
                    } else {
                        next = shot;
                    }
                }
                seen = next.number;
                byte[] jpeg = jpeg(writer, next.colors, next.w, next.h, 0.85f);
                synchronized (NEWS) {
                    packed = new Packed(jpeg, next.number);
                    NEWS.notifyAll();
                }
                if (++done % 300 == 0) {
                    LOG.info("Stream: {} pictures of {}x{} for OBS", done, next.w, next.h);
                }
            }
        } catch (IOException | InterruptedException e) {
            LOG.warn("Stream: no pictures for OBS", e);
        } finally {
            writer.dispose();
            synchronized (NEWS) {
                packed = null;
            }
        }
    }

    static byte[] jpeg(ImageWriter writer, int[] colors, int w, int h, float quality) throws IOException {
        BufferedImage image = new BufferedImage(w, h, BufferedImage.TYPE_INT_RGB);
        System.arraycopy(colors, 0, ((DataBufferInt) image.getRaster().getDataBuffer()).getData(), 0, w * h);
        ByteArrayOutputStream out = new ByteArrayOutputStream(w * h / 4);
        ImageWriteParam how = writer.getDefaultWriteParam();
        how.setCompressionMode(ImageWriteParam.MODE_EXPLICIT);
        how.setCompressionQuality(quality);
        try (MemoryCacheImageOutputStream stream = new MemoryCacheImageOutputStream(out)) {
            writer.setOutput(stream);
            writer.write(null, new IIOImage(image, null, null), how);
        }
        return out.toByteArray();
    }

    // The webcam

    static void webcam(boolean on) {
        if (on && !webcam && webcamPossible()) {
            webcam = true;
            webcamSays = "Starting...";
            start("webcam", Broadcast::feed);
        } else if (!on) {
            webcam = false;
            webcamSays = "";
            synchronized (NEWS) {
                NEWS.notifyAll();
            }
        }
    }

    private static List<String> command() {
        List<String> parts = new ArrayList<>();
        for (int i = 0; i < Integer.getInteger("piclient.webcam", 0); i++) {
            parts.add(System.getProperty("piclient.webcam." + i, ""));
        }
        return parts;
    }

    private static void feed() {
        String end = "";
        try {
            int failed = 0; // in a row
            while (webcam && failed < 4) {
                long begin = System.nanoTime();
                end = feed(size(), perSecond()); // once more with another size
                if (end.isEmpty()) {
                    failed = 0;
                    continue;
                }
                boolean worked = System.nanoTime() - begin > 5_000_000_000L;
                if (!worked && failed == 0) {
                    break; // it can't work here, and says why
                }
                failed = worked ? 1 : failed + 1;
                LOG.warn("Stream: webcam: {}. Starting it again", end);
                webcamSays = "Starting again...";
                Thread.sleep(1000);
            }
        } catch (IOException | InterruptedException e) {
            end = "The webcam stopped";
            LOG.warn("Stream: the webcam stopped", e);
        }
        if (webcam) {
            webcam = false;
            webcamSays = end;
            PiClient.flash("Webcam off: " + end, 6);
            LOG.info("Stream: webcam: {}", end);
        }
    }

    /** Returns why it ended, or "" if it was told to. */
    private static String feed(Size size, int rate) throws IOException, InterruptedException {
        Process process = new ProcessBuilder(command()).redirectError(ProcessBuilder.Redirect.DISCARD).start();
        String[] problem = {""};
        Thread listener = new Thread(() -> listen(process, problem), "Pi Client webcam helper");
        listener.setDaemon(true);
        listener.start();
        try (OutputStream out = process.getOutputStream()) {
            out.write((size.w + " " + size.h + " " + rate + "\n").getBytes(StandardCharsets.UTF_8));
            out.flush();
            helper = process;
            byte[] bytes = new byte[size.w * size.h * 4];
            ByteBuffer pixels = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN);
            long seen = -1;
            while (webcam && process.isAlive() && size() == size && perSecond() == rate) {
                Shot next;
                synchronized (NEWS) {
                    if (shot == null || shot.number == seen) {
                        NEWS.wait(AGAIN);
                    }
                    next = shot;
                }
                if (next != null && next.number != seen && next.w == size.w && next.h == size.h) {
                    seen = next.number;
                    pixels.clear();
                    pixels.asIntBuffer().put(next.colors, 0, size.w * size.h);
                    out.write(bytes); // the helper repeats the last one by itself
                    out.flush();
                }
            }
        } catch (IOException e) {
            listener.join(3000); // it says why it ended
            return problem[0].isEmpty() ? "The webcam stopped" : problem[0];
        } finally {
            helper = null;
            if (!process.waitFor(3, TimeUnit.SECONDS)) {
                process.destroyForcibly();
            }
        }
        listener.join(3000);
        boolean told = !webcam || size() != size || perSecond() != rate;
        return told || !problem[0].isEmpty() ? problem[0] : "The webcam stopped";
    }

    private static void listen(Process process, String[] problem) {
        try (BufferedReader in = new BufferedReader(new InputStreamReader(process.getInputStream(), StandardCharsets.UTF_8))) {
            for (String line = in.readLine(); line != null; line = in.readLine()) {
                String[] parts = line.split(" ", 2);
                if (parts.length == 2 && parts[0].equals("on")) {
                    webcamSays = parts[1];
                    LOG.info("Stream: webcam: {}", parts[1]);
                } else if (parts.length == 2 && parts[0].equals("failed")) {
                    problem[0] = parts[1];
                }
            }
        } catch (IOException e) {
            // it ended
        }
    }

    /** The middle of a picture that is wider or higher than it should be. */
    static int[] middle(int[] from, int fromW, int fromH, int w, int h) {
        if (fromW == w && fromH == h) {
            return from;
        }
        int left = (fromW - w) / 2;
        int top = (fromH - h) / 2;
        int[] to = new int[w * h];
        for (int y = 0; y < h; y++) {
            System.arraycopy(from, (top + y) * fromW + left, to, y * w, w);
        }
        return to;
    }

    /** How big the whole picture of a window has to be so that this size fits into it without gaps. */
    static int[] around(int fullW, int fullH, int w, int h) {
        return (long) fullW * h >= (long) w * fullH ? new int[] {Math.max(w, Math.round((float) h * fullW / fullH)), h}
                : new int[] {w, Math.max(h, Math.round((float) w * fullH / fullW))};
    }
}
