package dev.piclient;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import net.minecraft.client.CameraType;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.multiplayer.PlayerInfo;
import net.minecraft.client.player.AbstractClientPlayer;
import net.minecraft.client.player.RemotePlayer;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.util.Mth;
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
 * second, or when they respawn: then a stand-in that only this game knows lies there for a while.
 */
public final class Bodies {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final boolean TEST = Boolean.getBoolean("piclient.test");
    private static final int MOST = 8;
    private static final double STAYS = 10; // seconds
    private static final double FASTEST = 14;
    private static final Map<UUID, Body> BODIES = new HashMap<>();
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

    static void tick(Minecraft mc) {
        if (mc.level != level) {
            level = mc.level;
            BODIES.clear();
        }
        if (level == null) {
            cameraBefore = null;
            return;
        }
        if (Feature.LIMP.on()) {
            for (AbstractClientPlayer player : level.players()) {
                if (player.isDeadOrDying() && !player.isSpectator() && !BODIES.containsKey(player.getUUID()) && BODIES.size() < MOST
                        && Math.abs(player.getScale() - 1) < 0.01) {
                    fall(mc, player);
                }
            }
        }
        if (cameraBefore != null && mc.player != null && !mc.player.isDeadOrDying()) {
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
            if (!Feature.LIMP.on() || body.who.isRemoved() || !standIn && !body.who.isDeadOrDying() || standIn && body.age > STAYS && !(body.mine && mc.player != null && mc.player.isDeadOrDying())) {
                all.remove();
                if (standIn) {
                    leave(body);
                }
                continue;
            }
            move(mc, body); // also if nobody looks
            if (standIn) {
                body.who.setPos(body.doll.x(), body.doll.y() - 0.3, body.doll.z());
                body.who.setOldPosAndRot();
            }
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
        state.nameTag = null;
        return new Emotes.Look(body.doll.poseAt(Mth.lerp(part, player.xo, player.getX()), Mth.lerp(part, player.yo, player.getY()),
                Mth.lerp(part, player.zo, player.getZ())), 1);
    }
}
