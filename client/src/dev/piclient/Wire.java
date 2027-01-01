package dev.piclient;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.WebSocket;
import java.nio.ByteBuffer;
import java.time.Duration;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CompletionStage;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;

/** One connection to the friends server. */
final class Wire implements WebSocket.Listener, AutoCloseable {
    private static final int AHEAD = 16; // frames taken in before anyone asked for them
    private static final long QUIET_SECONDS = 90; // the server pings every 30

    private record End(String why) {}

    private static HttpClient client;

    private final BlockingQueue<Object> inbox = new LinkedBlockingQueue<>();
    private final StringBuilder text = new StringBuilder();
    private final ByteArrayOutputStream parts; // only when it matters where a message ends
    private volatile long heard = System.nanoTime();
    private WebSocket socket;
    private CompletableFuture<?> sending = CompletableFuture.completedFuture(null);

    private Wire(boolean whole) {
        parts = whole ? new ByteArrayOutputStream() : null;
    }

    static Wire open(String url) throws IOException, InterruptedException {
        return open(url, false);
    }

    /** whole: hands out each binary message in one piece, the way it was sent. */
    static Wire open(String url, boolean whole) throws IOException, InterruptedException {
        synchronized (Wire.class) {
            if (client == null) {
                client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(15)).build();
            }
        }
        Wire wire = new Wire(whole);
        try {
            wire.socket = client.newWebSocketBuilder().header("User-Agent", "PiClient").connectTimeout(Duration.ofSeconds(15))
                    .buildAsync(URI.create(url), wire).get();
        } catch (ExecutionException e) {
            throw new IOException("The friends server can't be reached", e.getCause());
        }
        return wire;
    }

    /** The next message: a String, or a ByteBuffer. */
    Object receive() throws IOException, InterruptedException {
        while (true) {
            Object message = inbox.poll(5, TimeUnit.SECONDS);
            if (message instanceof End end) {
                throw new IOException(end.why);
            }
            if (message != null) {
                socket.request(1);
                return message;
            }
            if (System.nanoTime() - heard > QUIET_SECONDS * 1_000_000_000L) {
                throw new IOException("The friends server stopped answering");
            }
        }
    }

    /** Never waits, so the game can call it. */
    synchronized void send(String message) {
        sending = sending.thenCompose(done -> socket.sendText(message, true));
    }

    /** Waits until the network took it, so a slow connection slows the sender down. */
    void send(byte[] data, int size) throws IOException, InterruptedException {
        CompletableFuture<?> mine;
        synchronized (this) {
            mine = sending = sending.thenCompose(done -> socket.sendBinary(ByteBuffer.wrap(data, 0, size), true));
        }
        try {
            mine.get();
            heard = System.nanoTime(); // nobody answers while a long file is on its way
        } catch (ExecutionException e) {
            throw new IOException(e.getCause());
        }
    }

    @Override
    public void onOpen(WebSocket socket) {
        socket.request(AHEAD);
    }

    @Override
    public CompletionStage<?> onText(WebSocket socket, CharSequence data, boolean last) {
        heard = System.nanoTime();
        if (text.length() + data.length() > 1 << 20) {
            inbox.add(new End("The friends server sent too much"));
            return null;
        }
        text.append(data);
        if (last) {
            inbox.add(text.toString());
            text.setLength(0);
        } else {
            socket.request(1);
        }
        return null;
    }

    @Override
    public CompletionStage<?> onBinary(WebSocket socket, ByteBuffer data, boolean last) {
        heard = System.nanoTime();
        byte[] piece = new byte[data.remaining()];
        data.get(piece);
        if (parts == null) {
            inbox.add(ByteBuffer.wrap(piece));
            return null;
        }
        if (parts.size() + piece.length > 1 << 17) {
            inbox.add(new End("The friends server sent too much"));
            return null;
        }
        parts.writeBytes(piece);
        if (last) {
            inbox.add(ByteBuffer.wrap(parts.toByteArray()));
            parts.reset();
        } else {
            socket.request(1);
        }
        return null;
    }

    @Override
    public CompletionStage<?> onPing(WebSocket socket, ByteBuffer message) {
        heard = System.nanoTime();
        socket.request(1);
        return null;
    }

    @Override
    public CompletionStage<?> onClose(WebSocket socket, int code, String why) {
        inbox.add(new End(why.isEmpty() ? "Connection closed" : why));
        return null;
    }

    @Override
    public void onError(WebSocket socket, Throwable error) {
        inbox.add(new End("Connection lost"));
    }

    @Override
    public void close() {
        socket.abort();
        inbox.add(new End("Closed"));
    }
}
