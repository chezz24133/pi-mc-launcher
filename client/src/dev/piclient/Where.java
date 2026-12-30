package dev.piclient;

import net.minecraft.client.Minecraft;
import org.slf4j.LoggerFactory;

/** Writes into the log where the player is. The launcher shows it on Discord (discord.py). */
final class Where {
    private static final int STEADY = 20; // ticks, because it changes for a moment while a world loads
    private static String told = "";
    private static String now = "";
    private static int since;

    private Where() {}

    static void tick(Minecraft mc) {
        String place = mc.player == null ? "the main menu" : mc.getSingleplayerServer() != null ? "a world" : "a server";
        since = place.equals(now) ? since + 1 : 0;
        now = place;
        if (since == STEADY && !place.equals(told)) {
            told = place;
            LoggerFactory.getLogger("Pi Client").info("The player is in {}", place);
        }
    }
}
