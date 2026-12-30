package dev.piclient;

import dev.piclient.mixin.DisconnectedScreenAccessor;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.DisconnectedScreen;
import net.minecraft.client.gui.screens.Screen;
import org.slf4j.LoggerFactory;

/** Notices when a server sends you away because of mods, and offers to come back with them. */
public final class ServerMods {
    private static String address = "";
    private static String friend = ""; // the address of a world through Friends, whose host tells its mods
    private static Screen seen;

    private ServerMods() {}

    public static void connecting(String to) {
        address = to;
    }

    static void friend(String to) {
        friend = to;
    }

    static void tick(Minecraft mc) {
        Screen open = Compat.screen(mc);
        if (open == seen || !(open instanceof DisconnectedScreen)) {
            return;
        }
        seen = open;
        List<String> ids = missing(((DisconnectedScreenAccessor) open).piclient$details().reason().getString());
        if (ids.isEmpty() || address.isEmpty() || address.equals(friend)) {
            return;
        }
        LoggerFactory.getLogger("Pi Client").info("This server needs {}", String.join(", ", ids));
        String server = address;
        Compat.setScreen(mc, new MissingModsScreen("This server needs mods you don't have", ids, "", null, open,
                List.of("--join-server", server, "--mods", String.join(",", ids))));
    }

    /** From the text of Fabric API, which ends with one name on each line. */
    private static List<String> missing(String reason) {
        List<String> ids = new ArrayList<>();
        int at = reason.indexOf("namespaces may be related");
        if (at >= 0) {
            reason.substring(at).replaceAll("\u00a7.", "").lines().skip(1).map(String::strip)
                    .filter(id -> id.matches("[a-z][a-z0-9_-]{1,63}") && !id.equals("minecraft")).forEach(ids::add);
        } else if (reason.contains("This server requires") && reason.contains("Fabric API")) {
            ids.add("fabric-api");
        }
        return ids;
    }
}
