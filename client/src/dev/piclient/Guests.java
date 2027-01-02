package dev.piclient;

import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.client.Minecraft;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.server.level.ServerPlayer;

/** What the guests of your hosted world may do. Read from the server's threads too. All of it is over when you stop hosting. */
public final class Guests {
    enum Role {
        VISITOR("Visitor", "Walks around and looks. Can't break, build, use or hit anything"),
        MEMBER("Member", "Plays like in any other world, without commands"),
        OPERATOR("Operator", "Can use commands too, like /gamemode and /tp. Only for people you trust");

        final String title;
        final String about;

        Role(String title, String about) {
            this.title = title;
            this.about = about;
        }
    }

    private static final Map<UUID, Role> ROLES = new ConcurrentHashMap<>();
    private static volatile boolean hosting;

    private Guests() {}

    static void begin() {
        ROLES.clear();
        hosting = true;
    }

    static void over() {
        hosting = false;
        ROLES.clear();
    }

    private static boolean guest(UUID id) {
        return hosting && !id.equals(Minecraft.getInstance().getUser().getProfileId());
    }

    static Role role(UUID id) {
        return ROLES.getOrDefault(id, Settings.newGuests);
    }

    public static boolean onlyLooks(UUID id) {
        return guest(id) && role(id) == Role.VISITOR;
    }

    public static boolean commands(UUID id) {
        return guest(id) && role(id) == Role.OPERATOR;
    }

    static void role(Minecraft mc, UUID id, Role role) {
        ROLES.put(id, role);
        IntegratedServer server = mc.getSingleplayerServer();
        if (server != null) {
            server.execute(() -> {
                ServerPlayer player = server.getPlayerList().getPlayer(id);
                if (player != null) {
                    player.closeContainer(); // a visitor could go on taking things out of it
                    server.getPlayerList().sendPlayerPermissionLevel(player);
                }
            });
        }
    }

    static void nextForNew() {
        Settings.newGuests = Settings.newGuests == Role.MEMBER ? Role.VISITOR : Role.MEMBER;
        Settings.save();
    }
}
