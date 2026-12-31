package dev.piclient;

import java.util.ArrayDeque;
import org.apache.logging.log4j.LogManager;
import org.apache.logging.log4j.core.LogEvent;
import org.apache.logging.log4j.core.Logger;
import org.apache.logging.log4j.core.appender.AbstractAppender;
import org.apache.logging.log4j.core.config.Property;

/** The last lines of the game's log, for the loading screen. */
final class LoadingLog extends AbstractAppender {
    private static final int LINES = 3;
    private static final int LONGEST = 112;

    private final ArrayDeque<String> last = new ArrayDeque<>();
    /** The newest is the last one. */
    volatile String[] lines = {};

    private LoadingLog() {
        super("PiClientLoading", null, null, true, Property.EMPTY_ARRAY);
    }

    static LoadingLog listen() {
        LoadingLog log = new LoadingLog();
        log.start();
        ((Logger) LogManager.getRootLogger()).addAppender(log);
        return log;
    }

    void end() {
        ((Logger) LogManager.getRootLogger()).removeAppender(this);
        stop();
    }

    @Override
    public void append(LogEvent event) {
        String text = event.getMessage().getFormattedMessage();
        if (text == null || text.isBlank() || text.contains("eyJ")) { // never the player's keys
            return;
        }
        text = text.strip().lines().findFirst().orElse("");
        text = text.length() > LONGEST ? text.substring(0, LONGEST - 3) + "..." : text;
        synchronized (last) {
            last.addLast(text);
            if (last.size() > LINES) {
                last.removeFirst();
            }
            lines = last.toArray(new String[0]);
        }
    }
}
