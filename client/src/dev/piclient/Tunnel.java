package dev.piclient;

import java.io.IOException;
import java.io.InputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.ByteBuffer;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Carries Minecraft connections through the friends server, so players never see each other's internet address. The
 * game's own login and encryption run inside it, the same as on any server.
 */
final class Tunnel {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final Map<String, Socket> WAITING = new ConcurrentHashMap<>();
    private static final AtomicInteger COUNT = new AtomicInteger();
    private static ServerSocket door;

    private Tunnel() {}

    /** Opens a port that only this computer can use. Whoever connects to it comes out in the host's world. */
    static synchronized int openDoor(String host) throws IOException {
        if (door != null) {
            door.close(); // connections that already came through stay
        }
        ServerSocket mine = door = new ServerSocket(0, 5, InetAddress.getByName("127.0.0.1"));
        start("door", () -> {
            while (true) {
                Socket game = mine.accept();
                String ref = Integer.toString(COUNT.incrementAndGet());
                WAITING.put(ref, game);
                Friends.visit(host, ref);
            }
        });
        return mine.getLocalPort();
    }

    /** The server refused: let the game say so at once instead of waiting. */
    static void refused() {
        WAITING.values().removeIf(game -> {
            close(game);
            return true;
        });
    }

    static void guest(String ticket, String ref) {
        Socket game = WAITING.remove(ref);
        if (game != null) {
            start("guest", () -> connect(ticket, game));
        }
    }

    static void host(String ticket, int port) {
        start("host", () -> connect(ticket, new Socket(InetAddress.getByName("127.0.0.1"), port)));
    }

    private static void connect(String ticket, Socket game) throws IOException, InterruptedException {
        try (game; Wire wire = Wire.open(Friends.SERVER + "/tunnel")) {
            game.setTcpNoDelay(true);
            wire.send(ticket);
            start("sender", () -> {
                try (wire) {
                    byte[] buffer = new byte[1 << 14];
                    InputStream in = game.getInputStream();
                    for (int size; (size = in.read(buffer)) > 0; ) {
                        wire.send(buffer, size);
                    }
                }
            });
            while (true) {
                if (wire.receive() instanceof ByteBuffer data) {
                    game.getOutputStream().write(data.array(), 0, data.remaining());
                }
            }
        }
    }

    interface Work {
        void run() throws IOException, InterruptedException;
    }

    static void start(String name, Work work) {
        Thread thread = new Thread(() -> {
            try {
                work.run();
            } catch (IOException | InterruptedException e) {
                LOG.debug("Tunnel ({}) ended: {}", name, e.toString()); // how every connection ends
            }
        }, "Pi Client " + name);
        thread.setDaemon(true);
        thread.start();
    }

    private static void close(Socket socket) {
        try {
            socket.close();
        } catch (IOException ignored) {
            // it was closed already
        }
    }
}
