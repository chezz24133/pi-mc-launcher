package dev.piclient;

import com.mojang.blaze3d.vertex.PoseStack;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.function.Function;
import net.minecraft.client.CameraType;
import net.minecraft.client.KeyMapping;
import net.minecraft.client.Minecraft;
import net.minecraft.client.model.HumanoidModel;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.multiplayer.PlayerInfo;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.client.renderer.entity.state.HumanoidRenderState;
import net.minecraft.client.resources.sounds.SimpleSoundInstance;
import net.minecraft.client.resources.sounds.SoundInstance;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.Mth;
import net.minecraft.world.entity.player.Player;
import org.joml.Matrix4f;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/** Who is doing an emote right now, and who else on this server uses Pi Client. All of it on the game's main thread. */
public final class Emotes {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final String[] PARTS = {"whole body", "head", "body", "right arm", "left arm", "right leg", "left leg"};
    private static final Set<String> TOLD = new HashSet<>();
    private static final Method GET_EXTRA = ofEssential("getExtra");
    private static final Method SET_EXTRA = ofEssential("setExtra");
    private static final boolean TEST = Boolean.getBoolean("piclient.test"); // for the tests with real games
    private static final int MOST_NEAR = 200; // the friends server takes no more
    private static final int ASK_EVERY = 40;
    private static final int MOST_BANDS = 4; // emotes you hear at once
    private static final float FADE = 4; // ticks from standing into an emote and back
    private static final double HEARD = 24;

    private record Playing(Emote emote, long since) {
        double age(float part) {
            return ticks - since + part;
        }

        boolean over() {
            return !emote.endless() && age(0) >= emote.ticks();
        }
    }

    /** What a player looks like in this frame. weight: how much of the emote shows, from 0 to 1. */
    public record Look(Pose pose, float weight) {}

    /** Every state that a player is drawn from carries one of these, see AvatarRenderStateMixin. */
    /** Whoever is drawn first with this decides how both stand. Other mods may move a player a bit further each time. */
    public static final class Twin {
        private static Method getRoot;
        private static Method setVariant;
        private static boolean noOtherBodies;
        private float[][] stands;
        private float[][] hands;

        /** Before the pose. A resource pack can give players another body, which would only be animated in one of the two. */
        public void usualBody(HumanoidModel<?> model) {
            if (noOtherBodies) {
                return;
            }
            try {
                if (getRoot == null) {
                    getRoot = Class.forName("traben.entity_model_features.models.IEMFModel").getMethod("emf$getEMFRootModel");
                    setVariant = Class.forName("traben.entity_model_features.models.parts.EMFModelPartRoot").getMethod("setVariantStateTo", int.class);
                }
                Object root = getRoot.invoke(model);
                if (root != null) {
                    setVariant.invoke(root, 0);
                    if (TEST && TOLD.add("usual body")) {
                        LOG.info("Lobby: the usual body instead of that of a resource pack");
                    }
                }
            } catch (ReflectiveOperationException | RuntimeException | LinkageError e) {
                noOtherBodies = true; // not installed, or another version of it
            }
        }

        public void same(HumanoidModel<?> model) {
            ModelPart[] parts = {model.root(), model.head, model.body, model.rightArm, model.leftArm, model.rightLeg, model.leftLeg};
            boolean first = stands == null;
            Joint.Bending right = (Joint.Bending) (Object) model.rightArm;
            Joint.Bending left = (Joint.Bending) (Object) model.leftArm;
            if (first) {
                hands = new float[][] {right.piclient$hand(), left.piclient$hand()};
                stands = new float[parts.length][];
            }
            for (int i = 0; i < parts.length; i++) {
                ModelPart part = parts[i];
                if (first) {
                    stands[i] = new float[] {part.x, part.y, part.z, part.xRot, part.yRot, part.zRot, part.xScale, part.yScale, part.zScale,
                            ((Joint.Bending) (Object) part).piclient$bend()};
                    continue;
                }
                float[] to = stands[i];
                part.x = to[0];
                part.y = to[1];
                part.z = to[2];
                part.xRot = to[3];
                part.yRot = to[4];
                part.zRot = to[5];
                part.xScale = to[6];
                part.yScale = to[7];
                part.zScale = to[8];
                bend(part, i, to[9]);
            }
            right.piclient$hand(hands[0], true);
            left.piclient$hand(hands[1], false);
        }
    }

    public interface Holder {
        Look piclient$look();

        void piclient$look(Look look);

        Face.Look piclient$face();

        void piclient$face(Face.Look face);

        /** Not null: draw all of these instead. */
        List<Lobby.Actor> piclient$cast();

        void piclient$cast(List<Lobby.Actor> cast);

        /** Not null: drawn twice, and this keeps both the same. */
        Twin piclient$twin();

        void piclient$twin(Twin twin);

        /** Drawn without anything see-through. */
        boolean piclient$solid();

        void piclient$solid(boolean solid);

        /** As thin as paper. */
        boolean piclient$flat();

        void piclient$flat(boolean flat);
    }

    private static boolean asked;
    private static final Map<UUID, Playing> PLAYING = new HashMap<>();
    private static final Map<UUID, Waiting> WAITING = new HashMap<>(); // for emotes that are still on their way

    private record Waiting(String id, long since) {}

    private static Set<UUID> here = Set.of(); // the friends server says so
    private static Set<UUID> home = Set.of(); // or the home network
    private static Set<UUID> told = Set.of();
    private static long ticks;
    private static long tickedAt;
    private static boolean inWorld;
    private static CameraType cameraBefore;

    private Emotes() {}

    // Who uses Pi Client

    static boolean isHere(UUID player) {
        return here.contains(player) || home.contains(player);
    }

    static void atHome(Set<UUID> players) {
        home = players;
        forgetStrangers();
    }

    static boolean isAtHome(UUID player) {
        return home.contains(player);
    }

    /** Everyone who sees you. */
    static void tell(String id) {
        Home.dances(id);
        Friends.send("emote", "id", id);
    }

    static void here(Set<UUID> players) {
        here = players;
        forgetStrangers();
    }

    /** Also when the party changes. */
    static void forgetStrangers() {
        PLAYING.keySet().removeIf(id -> !isHere(id) && !Friends.inParty(id) && !isMe(id));
        WAITING.keySet().removeIf(id -> !isHere(id) && !Friends.inParty(id));
        Bodies.forgetStrangers(id -> !isHere(id) && !Friends.inParty(id) && !isMe(id));
    }

    static UUID me() {
        LocalPlayer me = Minecraft.getInstance().player;
        return me != null ? me.getUUID() : Minecraft.getInstance().getUser().getProfileId();
    }

    static boolean isMe(UUID id) {
        return me().equals(id);
    }

    /** After connecting or losing the connection. */
    static void forget() {
        told = Set.of();
        here(Set.of());
    }

    private static void tellWhoIsNear(Minecraft mc) {
        Set<UUID> near = new HashSet<>();
        if (Feature.PEERS.on() && mc.player != null && mc.getConnection() != null) {
            mc.level.players().stream().filter(p -> !Bodies.isStandIn(p)).limit(MOST_NEAR).forEach(p -> near.add(p.getUUID())); // the closest ones first
            for (PlayerInfo info : mc.getConnection().getOnlinePlayers()) {
                if (near.size() >= MOST_NEAR) {
                    break;
                }
                near.add(info.getProfile().id());
            }
            near.remove(mc.player.getUUID());
        }
        if (Friends.connected() && !near.equals(told)) {
            told = near;
            Friends.send("near", "ids", near.stream().map(id -> id.toString().replace("-", "")).toList());
        }
    }

    /** Marks the players in the Tab list who use Pi Client too. */
    public static Component marked(PlayerInfo info, Component name) {
        UUID id = info.getProfile().id();
        if (!Feature.PEERS.on() || !Friends.connected() && !Home.on() || !isHere(id) && !isMe(id)) {
            return name;
        }
        return Component.empty().append(Component.literal("\u03c0 ").withColor(Settings.theme.accent() & 0xFFFFFF)).append(name);
    }

    // Emotes

    /**
     * Resource packs like Fresh Moves give players another body through the mod Entity Model Features. An emote doesn't fit on
     * that one, so whoever does an emote has the usual body for as long as it takes. Does nothing without that mod.
     */
    static void askForUsualBody() {
        try {
            Class<?> entity = Class.forName("traben.entity_model_features.utils.EMFEntity");
            Method id = entity.getMethod("etf$getUuid");
            Function<Object, Boolean> dances = who -> {
                try {
                    return who != null && id.invoke(who) instanceof UUID uuid && (PLAYING.containsKey(uuid) || Bodies.has(uuid));
                } catch (ReflectiveOperationException e) {
                    return false;
                }
            };
            Class.forName("traben.entity_model_features.EMFAnimationApi").getMethod("registerVanillaModelCondition", Function.class).invoke(null, dances);
            LOG.info("Emotes: works together with Entity Model Features");
        } catch (ClassNotFoundException e) {
            // Not installed
        } catch (ReflectiveOperationException | LinkageError e) {
            LOG.warn("Emotes may look wrong together with this version of Entity Model Features: {}", e.toString());
        }
    }

    static void start(Minecraft mc, Emote emote) {
        LocalPlayer me = mc.player;
        if (me == null) { // in the lobby. Your party sees it too
            PLAYING.put(me(), new Playing(emote, ticks));
            if (TEST) {
                LOG.info("My emote: {}", emote.id());
            }
            tell(emote.id());
            return;
        }
        if (me.isPassenger() || me.isFallFlying() || me.isSwimming() || me.isSleeping() || me.isDeadOrDying() || me.isSpectator()) {
            PiClient.flash("You can't do that right now", 2);
            return;
        }
        Bodies.up();
        PLAYING.put(me.getUUID(), new Playing(emote, ticks));
        if (TEST) {
            LOG.info("My emote: {}", emote.id());
        }
        if (mc.options.getCameraType().isFirstPerson()) {
            cameraBefore = mc.options.getCameraType();
            mc.options.setCameraType(CameraType.THIRD_PERSON_FRONT);
        }
        tell(emote.id());
        if (!Friends.connected() && !Home.on() || !Feature.PEERS.on()) {
            PiClient.flash(Friends.connected() || Home.on() ? "Only you see this. Turn on \"Pi Client players\" to share it"
                    : "Only you see this. Turn on Friends to share it", 3);
        }
    }

    static void stop(Minecraft mc) {
        if (PLAYING.remove(me()) != null) {
            tell("");
        }
        if (cameraBefore != null) {
            if (mc.options.getCameraType() == CameraType.THIRD_PERSON_FRONT) { // or they chose another one meanwhile
                mc.options.setCameraType(cameraBefore);
            }
            cameraBefore = null;
        }
    }

    /** Someone else started or stopped one. */
    static void shown(UUID who, String id, long milliseconds) {
        if (isMe(who)) {
            return;
        }
        Bodies.shown(who, id.equals(Bodies.LIMP) && (isHere(who) || Friends.inParty(who)));
        Emote emote = Added.find(id);
        long since = ticks - Math.clamp(milliseconds / 50, 0, Integer.MAX_VALUE);
        WAITING.remove(who);
        if (TEST) {
            LOG.info("Emote of {}: {}", who, id.isEmpty() ? "stop" : id);
        }
        if (emote == null || !isHere(who) && !Friends.inParty(who)) { // also one from a newer version
            PLAYING.remove(who);
            if (emote == null && (isHere(who) || Friends.inParty(who)) && Added.ask(id)) {
                WAITING.put(who, new Waiting(id, since));
            }
        } else {
            PLAYING.put(who, new Playing(emote, since));
        }
    }

    /** An emote of someone else has arrived. */
    static void came(String id) {
        for (Map.Entry<UUID, Waiting> waiting : List.copyOf(WAITING.entrySet())) {
            if (waiting.getValue().id.equals(id)) {
                shown(waiting.getKey(), id, (ticks - waiting.getValue().since) * 50);
            }
        }
    }

    private static boolean moved(Minecraft mc, LocalPlayer me) {
        for (KeyMapping key : new KeyMapping[] {mc.options.keyUp, mc.options.keyDown, mc.options.keyLeft, mc.options.keyRight, mc.options.keyJump,
                mc.options.keyShift, mc.options.keyAttack, mc.options.keyUse}) {
            if (key.isDown()) {
                return true;
            }
        }
        return me.hurtTime > 0 || me.isPassenger() || me.isFallFlying() || me.isSwimming() || me.isSleeping() || me.isDeadOrDying();
    }

    static void tick(Minecraft mc) {
        if (!asked) {
            asked = true;
            askForUsualBody();
        }
        if (inWorld != (mc.level != null)) {
            inWorld = !inWorld;
            if (PLAYING.remove(me()) != null) {
                tell("");
            }
            cameraBefore = null;
        }
        if (mc.isPaused()) {
            Jingles.now(List.of());
            return;
        }
        ticks++;
        tickedAt = System.nanoTime();
        if (ticks % ASK_EVERY == 0) {
            tellWhoIsNear(mc);
            List.copyOf(WAITING.values()).forEach(w -> Added.ask(w.id)); // again, if it didn't come
            Added.danced = PLAYING.values().stream().map(p -> p.emote.id()).collect(java.util.stream.Collectors.toUnmodifiableSet());
        }
        Playing mine = PLAYING.get(me());
        if (mine != null && (mine.over() || mc.player != null && moved(mc, mc.player))) {
            stop(mc);
        }
        PLAYING.values().removeIf(Playing::over);
        List<Jingles.Now> jingles = new ArrayList<>();
        if (Compat.screen(mc) instanceof AddEmoteScreen screen) { // what you try out now, and nothing else
            Jingles.Now trying = screen.playing();
            Jingles.now(trying == null ? jingles : List.of(new Jingles.Now(trying.who(), trying.emote(), trying.age(),
                    trying.volume() * mc.options.getFinalSoundSourceVolume(SoundSource.RECORDS))));
            return;
        }
        if (Feature.EMOTE_SOUND.on() && mc.player != null) {
            playMusic(mc, jingles);
        } else if (Feature.EMOTE_SOUND.on() && Lobby.open()) {
            PLAYING.values().stream().map(p -> p.emote).distinct().limit(MOST_BANDS).forEach(emote -> {
                Playing playing = PLAYING.values().stream().filter(p -> p.emote == emote).findFirst().orElseThrow();
                emote.tune().play((int) playing.age(0), emote.endless(), (voice, note) -> note(mc, null, voice, note));
                jingle(mc, jingles, "lobby " + emote.id(), playing, 0.7f);
            });
        }
        Jingles.now(jingles);
    }

    static boolean dances(UUID id) {
        return PLAYING.containsKey(id);
    }

    /** The closest ones. Two players with the same emote don't play it twice. */
    private static void playMusic(Minecraft mc, List<Jingles.Now> jingles) {
        List<Player> bands = new ArrayList<>();
        for (Player player : mc.level.players()) {
            if (PLAYING.containsKey(player.getUUID()) && player.distanceTo(mc.player) < HEARD) {
                bands.add(player);
            }
        }
        bands.sort(Comparator.comparingDouble(p -> p.distanceTo(mc.player)));
        Set<Emote> heard = new HashSet<>();
        for (Player player : bands) {
            Playing playing = PLAYING.get(player.getUUID());
            if (heard.size() < MOST_BANDS && heard.add(playing.emote)) {
                playing.emote.tune().play((int) playing.age(0), playing.emote.endless(), (voice, note) -> note(mc, player, voice, note));
                jingle(mc, jingles, player.getUUID().toString(), playing, (float) (1 - player.distanceTo(mc.player) / HEARD));
            }
        }
    }

    /** The sound of an added emote, if this is one with a sound. */
    private static void jingle(Minecraft mc, List<Jingles.Now> jingles, String who, Playing playing, float near) {
        PiEmote added = playing.emote.kind() == Emote.Kind.ADDED ? Added.get(playing.emote.id()) : null;
        float volume = near * mc.options.getFinalSoundSourceVolume(SoundSource.RECORDS);
        if (added != null && added.soundPieces() > 0 && volume > 0) {
            jingles.add(new Jingles.Now(who, added, playing.age(0) * 50, volume));
            if (TEST && TOLD.add("sound " + added.id)) {
                LOG.info("Emote sound: {}", added.id);
            }
        }
    }

    /** at: null for the lobby, where it comes from nowhere. */
    private static void note(Minecraft mc, Player at, String voice, int note) {
        float pitch = (float) Math.pow(2, (note - 12) / 12.0);
        Identifier sound = Identifier.withDefaultNamespace("block.note_block." + voice);
        if (mc.getSoundManager().getSoundEvent(sound) == null) { // 1.21.11 has no trumpet yet
            sound = Identifier.withDefaultNamespace("block.note_block.bit");
        }
        if (at == null) {
            mc.getSoundManager().play(new SimpleSoundInstance(sound, SoundSource.RECORDS, voice.equals("hat") ? 0.15f : 0.35f, pitch,
                    SoundInstance.createUnseededRandom(), false, 0, SoundInstance.Attenuation.NONE, 0, 0, 0, true));
            return;
        }
        mc.getSoundManager().play(new SimpleSoundInstance(sound, SoundSource.RECORDS, voice.equals("hat") ? 0.3f : 0.6f, pitch,
                SoundInstance.createUnseededRandom(), false, 0, SoundInstance.Attenuation.LINEAR, at.getX(), at.getY() + 1, at.getZ(), false));
    }

    // Drawing

    /** For the lobby, which has no time of its own. */
    static Look look(UUID player) {
        return look(player, Math.clamp((System.nanoTime() - tickedAt) / 50e6f, 0, 1));
    }

    public static Look look(UUID player, float part) {
        Playing playing = PLAYING.isEmpty() ? null : PLAYING.get(player);
        if (playing == null || playing.over()) {
            return null;
        }
        double age = Math.max(0, playing.age(part));
        double left = playing.emote.endless() ? FADE : playing.emote.ticks() - age;
        return new Look(playing.emote.pose(age), (float) Math.clamp(Math.min(age, left) / FADE, 0, 1));
    }

    /** Also for armor: it has a model of its own that is posed the same way. */
    public static void apply(Look look, HumanoidModel<?> model, HumanoidRenderState state) {
        ModelPart[] parts = {model.root(), model.head, model.body, model.rightArm, model.leftArm, model.rightLeg, model.leftLeg};
        for (int i = 0; i < parts.length; i++) {
            ModelPart part = parts[i];
            float[] to = look.pose.parts[i];
            part.x = Mth.lerp(look.weight, part.x, to[0]);
            part.y = Mth.lerp(look.weight, part.y, to[1]);
            part.z = Mth.lerp(look.weight, part.z, to[2]);
            part.xRot = turned(look.weight, part.xRot, to[3]);
            part.yRot = turned(look.weight, part.yRot, to[4]);
            part.zRot = turned(look.weight, part.zRot, to[5]);
            bend(part, i, look.weight * look.pose.bends[i]);
        }
        if (model instanceof PlayerModel) { // armor has no hands
            hand(model.rightArm, state.rightHandItemState.isEmpty() ? look.pose.hands[0] : Pose.GRIP, true);
            hand(model.leftArm, state.leftHandItemState.isEmpty() ? look.pose.hands[1] : Pose.GRIP, false);
        }
    }

    /** For the tests: the log says once that it works. */
    public static void drewBent(String what) {
        if (TEST && TOLD.add("bent " + what)) {
            LOG.info("Emotes: drew a bent {}", what);
        }
    }

    /** Also for helmets, whose model has a head of its own. */
    public static void bigHead(HumanoidModel<?> model) {
        if (Feature.BIG_HEADS.on()) {
            model.head.xScale = model.head.yScale = model.head.zScale = 1.9f;
        }
    }

    private static void hand(ModelPart arm, float[] fingers, boolean right) {
        ((Joint.Bending) (Object) arm).piclient$hand(fingers, right);
    }

    private static void bend(ModelPart part, int i, float turn) {
        ((Joint.Bending) (Object) part).piclient$bend(turn, i == Pose.RIGHT_ARM || i == Pose.LEFT_ARM ? Joint.ELBOW : Joint.KNEE);
    }

    /** What is in a hand goes where the forearm goes. */
    public static void toForearm(ModelPart arm, PoseStack poses) {
        Joint.Bending bending = (Joint.Bending) (Object) arm;
        if (Joint.bent(bending.piclient$bend())) {
            drewBent("arm with something in its hand");
            float at = bending.piclient$bendAt() / 16;
            poses.translate(0, at, 0);
            poses.mulPose(new Matrix4f().rotationX(bending.piclient$bend()));
            poses.translate(0, -at, 0);
        }
    }

    /** For the player's own model. Once an emote is fully there, it replaces whatever other mods did to it. */
    public static void applyLast(Look look, HumanoidModel<?> model, HumanoidRenderState state) {
        if (look.weight < 1) {
            return;
        }
        ModelPart[] parts = {model.root(), model.head, model.body, model.rightArm, model.leftArm, model.rightLeg, model.leftLeg};
        for (int i = 0; i < parts.length; i++) {
            ModelPart part = parts[i];
            tellWhoMovedIt(i, part, look.pose.parts[i]);
            part.xScale = part.yScale = part.zScale = 1;
            dropExtra(i, part);
        }
        apply(look, model, state);
    }

    /** Once for each part, so that the log of a player with other mods says what goes on. */
    private static void tellWhoMovedIt(int i, ModelPart part, float[] to) {
        if (TOLD.contains(PARTS[i])) {
            return;
        }
        double turned = Math.abs(Math.IEEEremainder(part.xRot - to[3], 2 * Math.PI))
                + Math.abs(Math.IEEEremainder(part.yRot - to[4], 2 * Math.PI))
                + Math.abs(Math.IEEEremainder(part.zRot - to[5], 2 * Math.PI));
        double moved = Math.abs(part.x - to[0]) + Math.abs(part.y - to[1]) + Math.abs(part.z - to[2]);
        if (turned > 0.02 || moved > 0.02) {
            TOLD.add(PARTS[i]);
            LOG.info("Emotes: another mod turned the {} by {} and moved it by {}, undone", PARTS[i], turned, moved);
        }
    }

    /** Essential has one more transformation in each part. It comes on top of the pose, only while drawing. */
    private static void dropExtra(int i, ModelPart part) {
        if (GET_EXTRA == null || SET_EXTRA == null) {
            return;
        }
        try {
            if (GET_EXTRA.invoke(part) != null) {
                SET_EXTRA.invoke(part, (Object) null);
                if (TOLD.add("extra " + PARTS[i])) {
                    LOG.info("Emotes: Essential transformed the {}, undone", PARTS[i]);
                }
            }
        } catch (ReflectiveOperationException e) {
            if (TOLD.add("extra")) {
                LOG.warn("Emotes: can't undo what Essential does to the player", e);
            }
        }
    }

    private static Method ofEssential(String name) {
        for (Class<?> type : ModelPart.class.getInterfaces()) {
            if (type.getName().endsWith(".ExtraTransformHolder")) {
                for (Method method : type.getMethods()) {
                    if (method.getName().equals(name)) {
                        return method;
                    }
                }
            }
        }
        return null;
    }

    /** The short way around. */
    private static float turned(float weight, float from, float to) {
        return from + weight * (float) Math.IEEEremainder(to - from, 2 * Math.PI);
    }
}
