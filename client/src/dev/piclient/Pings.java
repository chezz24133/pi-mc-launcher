package dev.piclient;

import com.google.gson.JsonObject;
import java.util.LinkedHashMap;
import java.util.Map;
import net.minecraft.client.Minecraft;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.world.Container;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/** Marks in the world for your party: "look here", "chest" or "danger". Each player has one, and it goes away by itself. */
public final class Pings {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final boolean TEST = Boolean.getBoolean("piclient.test");
    private static final double REACH = 128; // blocks
    private static final long SHOWN = 9_000_000_000L; // nanoseconds
    private static final long FADES = 1_000_000_000L;
    private static final long TWICE = 400_000_000L;
    private static final int EDGE = 14; // from the edge of the screen

    private enum Kind {
        LOOK("Look here", 0xFF3DB2FF), CHEST("Chest", 0xFFF2C230), DANGER("Danger", 0xFFFF4545);

        final String title;
        final int color;

        Kind(String title, int color) {
            this.title = title;
            this.color = color;
        }

        String id() {
            return name().toLowerCase(java.util.Locale.ROOT);
        }
    }

    private record Mark(Kind kind, String name, String dimension, Vec3 at, long since) {}

    private static final Map<String, Mark> MARKS = new LinkedHashMap<>();
    private static long pressed;
    static boolean possible; // the server passes them on

    private Pings() {}

    /** The key, or a middle click. Twice: danger. Otherwise what you look at decides. */
    public static void press(Minecraft mc) {
        if (!Feature.PARTY_PING.on() || mc.player == null || mc.level == null) {
            return;
        }
        long now = System.nanoTime();
        Mark last = MARKS.get(Friends.me);
        boolean twice = now - pressed < TWICE && last != null;
        pressed = now;
        Mark mark = twice ? new Mark(Kind.DANGER, last.name, last.dimension, last.at, now) : look(mc, now);
        if (mark == null) {
            PiClient.flash("That is too far away to mark", 2);
            return;
        }
        show(mc, Friends.me, mark);
        if (Friends.connected() && possible && !Friends.state.party.isEmpty()) {
            Friends.send("ping", "kind", mark.kind.id(), "in", mark.dimension, "x", mark.at.x, "y", mark.at.y, "z", mark.at.z);
        }
        if (Friends.state.party.stream().noneMatch(p -> !p.id.equals(Friends.me) && Emotes.isHere(Friends.uuid(p.id)))) {
            PiClient.flash("Only you see this mark: nobody of your party is here", 2);
        } else if (!possible) {
            PiClient.flash("Only you see this mark: the friends server is older", 2);
        }
    }

    /** Instead of taking the block you look at into your hand. */
    public static boolean click(Minecraft mc) {
        if (!Feature.PING_CLICK.on() || !Feature.PARTY_PING.on()) {
            return false;
        }
        press(mc);
        return true;
    }

    private static Mark look(Minecraft mc, long now) {
        Vec3 eye = mc.player.getEyePosition(1);
        Vec3 end = eye.add(mc.player.getViewVector(1).scale(REACH));
        HitResult hit = mc.player.pick(REACH, 1, false);
        boolean block = hit.getType() == HitResult.Type.BLOCK;
        double closest = block ? eye.distanceToSqr(hit.getLocation()) : REACH * REACH;
        Entity found = null;
        for (Entity e : mc.level.entitiesForRendering()) {
            if (e == mc.player || e.isSpectator() || e.isInvisible()) {
                continue;
            }
            Vec3 at = e.getBoundingBox().inflate(0.15).clip(eye, end).orElse(null);
            if (at != null && eye.distanceToSqr(at) < closest) {
                closest = eye.distanceToSqr(at);
                found = e;
            }
        }
        if (found != null) {
            return new Mark(found instanceof Enemy ? Kind.DANGER : Kind.LOOK, "You", Places.dimension(mc), found.position().add(0, found.getBbHeight() + 0.3, 0), now);
        }
        if (!block) {
            return null;
        }
        boolean chest = mc.level.getBlockEntity(((BlockHitResult) hit).getBlockPos()) instanceof Container;
        return new Mark(chest ? Kind.CHEST : Kind.LOOK, "You", Places.dimension(mc), hit.getLocation(), now);
    }

    static void got(Minecraft mc, JsonObject message) {
        if (!Feature.PARTY_PING.on() || mc.level == null) {
            return;
        }
        Kind kind = Kind.valueOf(message.get("kind").getAsString().toUpperCase(java.util.Locale.ROOT));
        Vec3 at = new Vec3(message.get("x").getAsDouble(), message.get("y").getAsDouble(), message.get("z").getAsDouble());
        show(mc, message.get("from").getAsString(), new Mark(kind, message.get("name").getAsString(), message.get("in").getAsString(), at, System.nanoTime()));
    }

    private static void show(Minecraft mc, String from, Mark mark) {
        MARKS.put(from, mark);
        if (mc.player != null && mark.dimension.equals(Places.dimension(mc))) {
            mc.player.playSound(SoundEvents.EXPERIENCE_ORB_PICKUP, 0.6f, mark.kind == Kind.DANGER ? 0.5f : 1.2f);
        }
        if (TEST) {
            LOG.info("Ping of {}: {} at {} {} {}", mark.name, mark.kind.id(), Math.round(mark.at.x), Math.round(mark.at.y), Math.round(mark.at.z));
        }
    }

    static void forget() {
        MARKS.clear();
    }

    static void draw(Canvas g, Minecraft mc) {
        long now = System.nanoTime();
        MARKS.values().removeIf(m -> now - m.since > SHOWN);
        if (MARKS.isEmpty()) {
            return;
        }
        String here = Places.dimension(mc);
        Places.Eye eye = new Places.Eye(g, mc);
        for (Mark m : MARKS.values()) {
            if (!m.dimension.equals(here)) {
                continue;
            }
            double[] spot = eye.see(m.at);
            double dx = spot[0] - g.width() / 2.0;
            double dy = spot[1] - g.height() / 2.0;
            if (spot[2] < 0.1) { // behind you: to the side where you have to turn
                dx = -dx;
                dy = Math.abs(dy) + g.height();
            }
            double out = Math.max(Math.abs(dx) / (g.width() / 2.0 - EDGE), Math.abs(dy) / (g.height() / 2.0 - EDGE - 12));
            if (out > 1) {
                dx /= out;
                dy /= out;
            }
            int x = (int) (g.width() / 2.0 + dx);
            int y = (int) (g.height() / 2.0 + dy);
            long age = now - m.since;
            int alpha = (int) (255 * Math.clamp((SHOWN - age) / (double) FADES, 0.05, 1));
            int size = 5 + (int) (6 * Math.max(0, 1 - age / 3e8)); // it jumps into view
            diamond(g, x, y, size + 1, alpha * 3 / 4 << 24);
            diamond(g, x, y, size, alpha << 24 | m.kind.color & 0xFFFFFF);
            String text = m.kind.title + "  " + m.name + "  " + Places.meters(eye.distance(m.at));
            int w = mc.font.width(text);
            int textX = Math.clamp(x - w / 2, 3, Math.max(3, g.width() - w - 3));
            g.fill(textX - 2, y + 8, textX + w + 2, y + 19, alpha / 2 << 24);
            g.text(mc.font, text, textX, y + 10, alpha << 24 | 0xFFFFFF, false);
        }
    }

    private static void diamond(Canvas g, int x, int y, int size, int color) {
        for (int row = -size; row <= size; row++) {
            int half = size - Math.abs(row);
            g.fill(x - half, y + row, x + half + 1, y + row + 1, color);
        }
    }
}
