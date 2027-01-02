package dev.piclient;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import net.minecraft.client.CameraType;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.multiplayer.PlayerInfo;
import net.minecraft.client.player.AbstractClientPlayer;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.client.player.RemotePlayer;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.core.Holder;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.tags.DamageTypeTags;
import net.minecraft.util.Mth;
import net.minecraft.world.damagesource.DamageType;
import net.minecraft.world.entity.Avatar;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Players who die go limp and fall on the blocks around them. Only on your own screen. The game takes the player away after a
 * second, or when they respawn: then a stand-in that only this game knows lies there for a while. With a key you go limp while
 * you live. The others hear of that as if it were an emote, and older versions ignore it.
 */
public final class Bodies {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final boolean TEST = Boolean.getBoolean("piclient.test");
    /** What the friends server calls it. */
    static final String LIMP = "ragdoll";
    private static final int MOST = 8;
    private static final double RISES = 0.7; // seconds
    private static final double LEASH = 0.9; // how far the body may be from where the player really is
    private static final double STAYS = 10; // seconds
    private static final double FASTEST = 14;
    private static final Map<UUID, Body> BODIES = new HashMap<>();
    private static final Set<UUID> LIVE = new HashSet<>(); // limp because they want to be
    private static final double HARD = 8; // blocks
    private static final long DAZED = 2_500_000_000L;
    private static final long SHORTEST = 800_000_000L;
    private static long knockedAt; // 0: limp because you want to be
    private static double fell;
    private static int fellAgo;
    private static int ticks;
    private static int nextId = -71_000_000;
    private static CameraType cameraBefore;
    private static ClientLevel level;

    private static final class Body {
        final Ragdoll doll = new Ragdoll();
        final String name;
        final boolean mine;
        AbstractClientPlayer who;
        long movedAt = System.nanoTime();
        double age;
        double looked = 9; // seconds since it looked for blocks
        boolean told;
        double rises = -1; // from 0 to 1 while it gets up
        Ragdoll shown;

        Body(AbstractClientPlayer who) {
            this.who = who;
            name = who.getGameProfile().name();
            mine = who == Minecraft.getInstance().player;
        }
    }

    /** Lies where a player was. The server doesn't know it, so nobody can hit it. */
    private static final class StandIn extends RemotePlayer {
        private final PlayerInfo info;

        StandIn(ClientLevel level, AbstractClientPlayer of, PlayerInfo info) {
            super(level, of.getGameProfile());
            this.info = info;
            setUUID(UUID.randomUUID());
            setId(nextId--);
            List<net.minecraft.network.syncher.SynchedEntityData.DataValue<?>> looks = of.getEntityData().getNonDefaultValues();
            if (looks != null) {
                getEntityData().assignValues(looks); // which layers of the skin show
            }
            setHealth(20);
            setPose(net.minecraft.world.entity.Pose.STANDING);
            for (EquipmentSlot slot : EquipmentSlot.values()) {
                setItemSlot(slot, of.getItemBySlot(slot).copy());
            }
        }

        @Override
        protected PlayerInfo getPlayerInfo() {
            return info;
        }

        @Override
        public boolean isSpectator() {
            return false;
        }

        @Override
        public boolean isPickable() {
            return false;
        }

        @Override
        public boolean isPushable() {
            return false;
        }

        @Override
        public boolean shouldShowName() {
            return false;
        }

        @Override
        public void tick() {}
    }

    private Bodies() {}

    static boolean isStandIn(Entity entity) {
        return entity instanceof StandIn;
    }

    static boolean has(UUID id) {
        return BODIES.containsKey(id);
    }


    /** You can't walk like that. */
    public static boolean holdsStill() {
        LocalPlayer me = Minecraft.getInstance().player;
        return me != null && LIVE.contains(me.getUUID());
    }

    private static boolean cannot(LocalPlayer me) {
        return me.isPassenger() || me.isFallFlying() || me.isSwimming() || me.isSleeping() || me.isDeadOrDying() || me.isSpectator();
    }

    /** The key. */
    static void toggle(Minecraft mc) {
        LocalPlayer me = mc.player;
        if (LIVE.contains(me.getUUID())) {
            up();
            return;
        }
        if (!Feature.LIMP.on()) {
            PiClient.flash("Ragdolls are switched off", 2);
            return;
        }
        if (cannot(me) || Math.abs(me.getScale() - 1) >= 0.01) {
            PiClient.flash("You can't do that right now", 2);
            return;
        }
        knockedAt = 0;
        down(mc);
        PiClient.flash(MenuScreen.keyName(Settings.limpKey) + " or jump to get up", 2);
    }

    private static void down(Minecraft mc) {
        Emotes.stop(mc);
        jumps(mc); // forgets the jumps before this
        LIVE.add(mc.player.getUUID());
        Emotes.tell(LIMP);
    }

    /** Someone is hurt. Explosions and hard falls knock you over for a moment. */
    public static void hurt(Minecraft mc, int id, Holder<DamageType> by) {
        LocalPlayer me = mc.player;
        if (me == null || me.getId() != id || !Feature.KNOCKED.on() || !Feature.LIMP.on() || cannot(me) || Math.abs(me.getScale() - 1) >= 0.01) {
            return;
        }
        if (!by.is(DamageTypeTags.IS_EXPLOSION) && !(by.is(DamageTypeTags.IS_FALL) && fell >= HARD)) {
            return;
        }
        if (LIVE.contains(me.getUUID())) {
            knockedAt = knockedAt == 0 ? 0 : System.nanoTime(); // whoever wants to lie there goes on
            return;
        }
        knockedAt = System.nanoTime();
        down(mc);
        if (TEST) {
            LOG.info("Knocked over by {}, fell {}", by.getRegisteredName(), Math.round(fell));
        }
    }

    /** The server tells of the damage some ticks after you landed, and then the game has already forgotten how deep it was. */
    private static void watchFall(LocalPlayer me) {
        if (me.fallDistance > 0) {
            fell = me.fallDistance;
            fellAgo = 0;
        } else if (++fellAgo > 20) {
            fell = 0;
        }
    }

    /** Presses count too: at a low frame rate a quick tap is over before the next tick looks at the key. */
    private static boolean jumps(Minecraft mc) {
        boolean tapped = mc.options.keyJump.isDown();
        while (mc.options.keyJump.consumeClick()) {
            tapped = true;
        }
        return tapped && Compat.screen(mc) == null;
    }

    private static boolean wantsUp(Minecraft mc) {
        boolean jumps = jumps(mc);
        long lies = System.nanoTime() - knockedAt;
        if (knockedAt != 0 && lies < SHORTEST) {
            return false;
        }
        return jumps || knockedAt != 0 && lies > DAZED && (mc.player.onGround() || lies > 3 * DAZED);
    }

    /** You get up again. */
    static void up() {
        if (LIVE.remove(Emotes.me())) {
            Emotes.tell("");
        }
    }

    /** What someone else does. */
    static void shown(UUID who, boolean limp) {
        if (limp) {
            LIVE.add(who);
        } else {
            LIVE.remove(who);
        }
    }

    static void forgetStrangers(java.util.function.Predicate<UUID> stranger) {
        LIVE.removeIf(stranger);
    }

    static void tick(Minecraft mc) {
        if (mc.level != level) {
            level = mc.level;
            BODIES.clear();
            up();
        }
        if (level == null) {
            cameraBefore = null;
            return;
        }
        if (mc.player != null) {
            watchFall(mc.player);
        }
        if (holdsStill() && (!Feature.LIMP.on() || cannot(mc.player) || wantsUp(mc))) {
            up();
        }
        if (Feature.LIMP.on()) {
            for (AbstractClientPlayer player : level.players()) {
                if ((player.isDeadOrDying() || LIVE.contains(player.getUUID())) && !player.isSpectator() && !BODIES.containsKey(player.getUUID()) && BODIES.size() < MOST
                        && Math.abs(player.getScale() - 1) < 0.01) {
                    fall(mc, player);
                }
            }
        }
        if (cameraBefore != null && mc.player != null && !mc.player.isDeadOrDying() && !holdsStill()) {
            if (mc.options.getCameraType() == CameraType.THIRD_PERSON_BACK) { // or they chose another one meanwhile
                mc.options.setCameraType(cameraBefore);
            }
            cameraBefore = null;
        }
        // The game takes you away by itself a second after you died, without telling the world
        List.copyOf(BODIES.values()).stream().filter(b -> !isStandIn(b.who) && b.who.isRemoved()).forEach(b -> replace(level, b.who));
        for (Iterator<Body> all = BODIES.values().iterator(); all.hasNext();) {
            Body body = all.next();
            boolean standIn = isStandIn(body.who);
            if (!standIn) {
                if (body.who.isDeadOrDying() || LIVE.contains(body.who.getUUID())) {
                    body.rises = -1;
                } else if (body.rises < 0) {
                    getUp(body);
                }
            }
            if (!Feature.LIMP.on() || body.who.isRemoved() || body.rises >= 1 || standIn && body.age > STAYS && !(body.mine && mc.player != null && mc.player.isDeadOrDying())) {
                all.remove();
                if (standIn) {
                    leave(body);
                }
                continue;
            }
            move(mc, body); // also if nobody looks
            if (TEST && !standIn && !body.who.isDeadOrDying() && ++ticks % 10 == 0) {
                Vec3 at = body.who.position();
                LOG.info("Limp: at {}, body {} away", String.format(java.util.Locale.ROOT, "%.2f %.2f %.2f", at.x, at.y, at.z),
                        String.format(java.util.Locale.ROOT, "%.2f", at.distanceTo(new Vec3(body.doll.x(), body.doll.y(), body.doll.z()))));
            }
            if (standIn) {
                body.who.setPos(body.doll.x(), body.doll.y() - 0.3, body.doll.z());
                body.who.setOldPosAndRot();
            }
        }
    }

    private static void getUp(Body body) {
        body.rises = 0;
        body.shown = new Ragdoll();
        body.shown.world(List.of()); // not on the floor of the stage
        if (TEST) {
            LOG.info("Body of {}: gets up", body.name);
        }
    }

    private static void leave(Body body) {
        for (int i = 0; i < 12 && Feature.LIMP.on(); i++) {
            level.addParticle(ParticleTypes.POOF, body.doll.x() + (Math.random() - 0.5) * 1.2, body.doll.y() + Math.random() * 0.4,
                    body.doll.z() + (Math.random() - 0.5) * 1.2, 0, 0.03, 0);
        }
        level.removeEntity(body.who.getId(), Entity.RemovalReason.DISCARDED);
        if (TEST) {
            LOG.info("Body of {}: gone", body.name);
        }
    }

    private static void fall(Minecraft mc, AbstractClientPlayer player) {
        Body body = new Body(player);
        body.doll.stand(player.getX(), player.getY(), player.getZ(), -Math.toRadians(player.yBodyRot));
        Vec3 moved = new Vec3(player.getX() - player.xo, player.getY() - player.yo, player.getZ() - player.zo);
        Vec3 speed = (moved.lengthSqr() > player.getDeltaMovement().lengthSqr() ? moved : player.getDeltaMovement()).scale(20);
        if (speed.length() > FASTEST) {
            speed = speed.normalize().scale(FASTEST);
        }
        if (speed.horizontalDistance() < 1.5) { // nobody dies standing
            double way = Math.toRadians(player.yBodyRot) + (Math.random() - 0.5) * 2 + (Math.random() < 0.3 ? Math.PI : 0);
            speed = new Vec3(Math.sin(way) * 1.9, Math.max(speed.y, -4), -Math.cos(way) * 1.9);
        }
        body.doll.hit(speed.x, speed.y + 1, speed.z);
        BODIES.put(player.getUUID(), body);
        if (player == mc.player && mc.options.getCameraType().isFirstPerson()) {
            cameraBefore = mc.options.getCameraType();
            mc.options.setCameraType(CameraType.THIRD_PERSON_BACK);
        }
        if (TEST) {
            LOG.info("Body of {}: falls", body.name);
        }
    }

    /** The game takes this one out of the world now. */
    public static void leaves(ClientLevel from, int id) {
        Entity entity = BODIES.isEmpty() ? null : from.getEntity(id);
        if (from == level && entity instanceof AbstractClientPlayer player && !isStandIn(player)) {
            replace(from, player);
        }
    }

    private static void replace(ClientLevel from, AbstractClientPlayer player) {
        Body body = BODIES.remove(player.getUUID());
        Minecraft mc = Minecraft.getInstance();
        if (body == null || !Feature.LIMP.on() || mc.getConnection() == null) {
            return;
        }
        StandIn standIn = new StandIn(from, player, mc.getConnection().getPlayerInfo(player.getUUID()));
        standIn.setPos(body.doll.x(), body.doll.y() - 0.3, body.doll.z());
        standIn.setOldPosAndRot();
        from.addEntity(standIn);
        body.who = standIn;
        body.age = 0;
        BODIES.put(standIn.getUUID(), body);
        if (TEST) {
            LOG.info("Body of {}: stays", body.name);
        }
    }

    /** Someone who lives is still where the game has them. The body must not get away from there, and comes along when they fall. */
    private static void follow(Body body, double time) {
        if (body.rises >= 0) {
            body.rises += time / RISES;
            return;
        }
        Vec3 way = body.who.position().add(0, 0.4, 0).subtract(body.doll.x(), body.doll.y(), body.doll.z());
        double aside = way.horizontalDistance();
        if (way.length() > 6) { // teleported
            body.doll.stand(body.who.getX(), body.who.getY(), body.who.getZ(), -Math.toRadians(body.who.yBodyRot));
            body.doll.hit(1.9, 0, 0);
            return;
        }
        double pull = aside > LEASH ? (aside - LEASH) / aside * 60 * time : 0;
        double down = Math.abs(way.y) > 1.5 ? way.y * 20 * time : 0;
        if (pull > 0 || down != 0) {
            body.doll.drag(way.x * pull, down, way.z * pull);
        }
    }

    private static void move(Minecraft mc, Body body) {
        long now = System.nanoTime();
        double time = Math.clamp((now - body.movedAt) / 1e9, 0, 0.1); // not everything at once after the game was stuck
        body.movedAt = now;
        if (mc.isPaused() || time == 0) {
            return;
        }
        body.age += time;
        body.looked += time;
        boolean still = body.doll.calm();
        if (!still || body.looked > 0.5) { // someone may dig away what it lies on
            body.looked = 0;
            double far = 1.5 + body.doll.speed() * time;
            List<Ragdoll.Box> boxes = new ArrayList<>();
            Vec3 at = new Vec3(body.doll.x(), body.doll.y(), body.doll.z());
            for (VoxelShape shape : level.getBlockCollisions(body.who, AABB.ofSize(at, far * 2, far * 2, far * 2))) {
                for (AABB b : shape.toAabbs()) {
                    boxes.add(new Ragdoll.Box(b.minX, b.minY, b.minZ, b.maxX, b.maxY, b.maxZ));
                }
            }
            // While it lies still, the same blocks give the same list
            body.doll.world(boxes);
        }
        if (!isStandIn(body.who) && !body.who.isDeadOrDying()) {
            follow(body, time);
        }
        if (!body.doll.calm()) {
            body.doll.move(time, 0, 0, 0, 0);
        }
        if (TEST && body.doll.calm() && !body.told) {
            body.told = true;
            Pose pose = body.doll.poseAt(0, 0, 0);
            LOG.info("Body of {}: lies still, {} in blocks, elbows {} {}, knees {} {}", body.name, String.format(java.util.Locale.ROOT, "%.3f", body.doll.stuck()),
                    -pose.bends[Pose.RIGHT_ARM], -pose.bends[Pose.LEFT_ARM], pose.bends[Pose.RIGHT_LEG], pose.bends[Pose.LEFT_LEG]);
        }
    }

    /** Null for everyone who is alive. */
    public static Emotes.Look look(Avatar player, AvatarRenderState state, float part) {
        Body body = BODIES.isEmpty() ? null : BODIES.get(player.getUUID());
        if (body == null || body.who != player) {
            return null;
        }
        move(Minecraft.getInstance(), body);
        // The body knows where it is and how it is turned, so the game must not turn it too
        state.bodyRot = 0;
        state.yRot = 0;
        state.xRot = 0;
        state.deathTime = 0;
        state.hasRedOverlay = player.hurtTime > 0;
        state.pose = net.minecraft.world.entity.Pose.STANDING;
        state.swimAmount = 0;
        state.isCrouching = false;
        state.isFallFlying = false;
        state.isVisuallySwimming = false;
        state.isAutoSpinAttack = false;
        state.isPassenger = false;
        state.isUpsideDown = false;
        if (isStandIn(player) || player.isDeadOrDying()) {
            state.nameTag = null;
        }
        double x = Mth.lerp(part, player.xo, player.getX());
        double y = Mth.lerp(part, player.yo, player.getY());
        double z = Mth.lerp(part, player.zo, player.getZ());
        Ragdoll doll = body.doll;
        if (body.rises >= 0) {
            Ragdoll stands = new Ragdoll();
            stands.stand(x, y, z, -Math.toRadians(player.yBodyRot));
            double much = Math.min(1, body.rises);
            doll = body.shown;
            doll.between(body.doll, stands, much * much * (3 - 2 * much));
        }
        return new Emotes.Look(doll.poseAt(x, y, z), 1);
    }
}
