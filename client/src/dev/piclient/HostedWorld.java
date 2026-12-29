package dev.piclient;

import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.multiplayer.JoinMultiplayerScreen;
import net.minecraft.client.gui.screens.multiplayer.ServerSelectionList;
import net.minecraft.client.server.LanServer;
import net.minecraft.network.chat.Component;

/** A world that someone hosts through Friends, as a row in Minecraft's own server list. */
public final class HostedWorld extends ServerSelectionList.NetworkServerEntry {
    public static final Component HEADER = Component.literal("Pi Friends world");
    private final String host;

    /** The list these rows are in, see ServerSelectionListMixin. */
    public interface Shelf {
        void piclient$update();
    }

    public HostedWorld(JoinMultiplayerScreen screen, Friends.World world) {
        super(screen, new Row(world));
        host = world.host;
    }

    /** Looks up its world each time, because players come and go. */
    private static final class Row extends LanServer {
        private Friends.World world;

        Row(Friends.World world) {
            super(world.title(), "");
            this.world = world;
        }

        private Friends.World now() {
            world = Friends.joinable().stream().filter(w -> w.host.equals(world.host)).findFirst().orElse(world);
            return world;
        }

        @Override
        public String getMotd() {
            return now().title();
        }

        @Override
        public String getAddress() {
            return now().about();
        }
    }

    public String host() {
        return host;
    }

    @Override
    public void join() {
        Friends.join(Minecraft.getInstance(), ((Row) serverData).now());
    }

    @Override
    public Component getServerNarration() {
        return Component.literal("Pi Friends world " + serverData.getMotd() + ", " + serverData.getAddress());
    }
}
