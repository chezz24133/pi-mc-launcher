package dev.piclient;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.List;
import java.util.Random;

/** Tries the examples of the guide, files with mistakes, and damaged ones, without the game. Arguments: .piemote files. */
public class PiEmoteCheck {
    private static int problems;

    private static void check(boolean good, String what) {
        if (!good) {
            problems++;
            System.out.println("WRONG: " + what);
        }
    }

    private static PiEmote read(String text) throws PiEmote.Problem {
        return PiEmote.read(text.getBytes(StandardCharsets.UTF_8));
    }

    private static String frames(String frames) {
        return "{\"name\":\"X\",\"length\":2,\"frames\":[" + frames + "]}";
    }

    private static void wrong(String text, String says) {
        try {
            read(text);
            check(false, "no complaint about " + text);
        } catch (PiEmote.Problem e) {
            check(e.getMessage().contains(says), text + " says: " + e.getMessage());
        }
    }

    private static double lift(PiEmote e, double seconds) {
        return -Math.toDegrees(e.emote.pose(seconds * 20).parts[Pose.RIGHT_ARM][3]);
    }

    public static void main(String[] args) throws Exception {
        for (String name : args) {
            PiEmote e = PiEmote.read(Files.readAllBytes(Path.of(name)));
            float[][] before = null;
            double fastest = 0;
            for (double age = 0; age < e.length * 20 * 2; age += 0.25) {
                float[][] now = e.emote.pose(age).parts;
                for (int part = 0; part < 7; part++) {
                    for (int i = 0; i < 6; i++) {
                        check(Float.isFinite(now[part][i]), name + " is no number");
                    }
                    if (before != null) {
                        double turned = Math.abs(Math.IEEEremainder(now[part][3] - before[part][3], 2 * Math.PI));
                        fastest = Math.max(fastest, turned);
                    }
                }
                before = now;
            }
            check(fastest < 0.6, name + " jumps by " + fastest);
            EmoteCheck.check(e.emote); // feet on the ground, no jumps
            check(EmoteCheck.PROBLEMS.isEmpty(), name + " doesn't move well: " + EmoteCheck.PROBLEMS);
            System.out.println(name + ": " + e.name + ", " + e.length + " s, " + e.id);
        }

        PiEmote e = read(frames("{\"time\":0,\"right_arm\":0},{\"time\":1,\"ease\":\"linear\",\"right_arm\":90},{\"time\":1.5,\"head\":5},{\"time\":2,\"ease\":\"jump\",\"right_arm\":10}"));
        check(Math.abs(lift(e, 0.5) - 45) < 0.01, "linear: " + lift(e, 0.5));
        check(Math.abs(lift(e, 1.9) - 90) < 0.01, "jump waits, and a frame without the arm leaves it alone: " + lift(e, 1.9));
        check(Math.abs(lift(e, 2) - 10) < 0.01 && e.emote.ticks() == 40, "the end: " + lift(e, 2));
        PiEmote around = read("{'name':'Loop','loop':true,'length':2,'frames':[{'time':0,'right_arm':0},{'time':1,'right_arm':90}]}");
        check(Math.abs(lift(around, 1.5) - 45) < 0.01 && Math.abs(lift(around, 201.5) - 45) < 0.01, "a loop leads back: " + lift(around, 1.5));
        check(around.emote.endless() && around.author.isEmpty(), "goes on");

        Pose bent = read(frames("{\"time\":0,\"right_elbow\":90,\"left_elbow\":[-20],\"right_knee\":45}")).emote.pose(0);
        check(Math.abs(Math.toDegrees(bent.bends[Pose.RIGHT_ARM]) + 90) < 0.01 && Math.abs(Math.toDegrees(bent.bends[Pose.LEFT_ARM]) - 20) < 0.01
                && Math.abs(Math.toDegrees(bent.bends[Pose.RIGHT_LEG]) - 45) < 0.01 && bent.bends[Pose.LEFT_LEG] == 0, "elbows and knees");
        wrong(frames("{\"time\":0,\"right_elbow\":151}"), "more than 150");
        float[][] hands = read(frames("{\"time\":0,\"right_fingers\":80,\"left_fingers\":[10,20]}")).emote.pose(0).hands;
        check(Math.abs(Math.toDegrees(hands[0][4]) - 80) < 0.01 && Math.toDegrees(hands[0][5]) < 5 && Math.abs(Math.toDegrees(hands[1][1]) - 20) < 0.01
                && hands[1][2] == 0, "fingers");
        wrong(frames("{\"time\":0,\"right_fingers\":[1,2,3,4,5,6,7]}"), "6 numbers");
        wrong(frames("{\"time\":0,\"left_knee\":[1,2]}"), "1 number");

        wrong("", "start with {");
        wrong("[1]", "start with {");
        wrong("{\"name\": \"X\"\n\"loop\": true}", "line 2");
        wrong("{\"frames\":[]}", "name");
        wrong("{\"name\":\"X\"}", "frames");
        wrong("{\"name\":\"X\",\"nmae\":1,\"frames\":[{\"time\":0}]}", "nmae");
        wrong("{\"name\":\"" + "x".repeat(21) + "\",\"frames\":[{\"time\":0}]}", "too long");
        wrong("{\"name\":\"X\",\"format\":2,\"frames\":[{\"time\":0}]}", "newer");
        wrong("{\"name\":\"X\",\"loop\":\"yes\",\"frames\":[{\"time\":0}]}", "true or false");
        wrong("{\"name\":\"X\",\"frames\":[{\"time\":0}]}", "length");
        wrong(frames("{\"head\":1}"), "time");
        wrong(frames("{\"time\":0},{\"time\":0}"), "later");
        wrong(frames("{\"time\":3}"), "after the");
        wrong(frames("{\"time\":0,\"rightarm\":1}"), "rightarm");
        wrong(frames("{\"time\":0,\"up\":[1,2]}"), "1 number");
        wrong(frames("{\"time\":0,\"head\":\"a\"}"), "number");
        wrong(frames("{\"time\":0,\"head\":NaN}"), "number");
        wrong(frames("{\"time\":0,\"head\":1e99}"), "more than");
        wrong(frames("{\"time\":0,\"up\":{}}"), "number");
        wrong(frames("{\"time\":0,\"ease\":\"fast\"}"), "smooth");
        wrong(frames("5"), "{ }");
        wrong("[".repeat(60_000), "");
        check(read("{\"name\":\"\u00a7cA\\u202e\\nB\",\"length\":1,\"frames\":[{\"time\":0}]}").name.equals("cAB"), "tricks in names");

        short[] tone = new short[PiEmote.RATE * 2 + 100];
        for (int i = 0; i < tone.length; i++) {
            tone[i] = (short) (12_000 * Math.sin(i * 2 * Math.PI * 440 / PiEmote.RATE));
        }
        PiEmote loud = e.with(PiEmote.pieces(tone));
        check(loud.soundPieces() == 101 && !loud.id.equals(e.id) && PiEmote.isId(loud.id), "sound");
        short[] back = loud.soundPiece(50);
        double off = 0;
        for (int i = 0; i < back.length; i++) {
            off = Math.max(off, Math.abs(back[i] - tone[50 * PiEmote.PACKET + i]));
        }
        check(off < 1500, "the sound is off by " + off);
        check(PiEmote.pieces(new short[PiEmote.RATE * 40]).length == PiEmote.LONGEST_SOUND * PiEmote.RATE / PiEmote.PACKET * PiEmote.PIECE, "too long");
        byte[] packed = loud.pack();
        PiEmote again = PiEmote.unpack(packed);
        check(again.id.equals(loud.id) && Arrays.equals(again.pack(), packed) && packed.length <= PiEmote.MOST, "there and back");
        byte[] plain = e.pack();
        Random random = new Random(1);
        int read = 0;
        for (int i = 0; i < 20_000; i++) { // from someone who means harm
            byte[] from = i % 2 == 0 ? packed : plain;
            byte[] bad = Arrays.copyOf(from, random.nextInt(8) == 0 ? 1 + random.nextInt(from.length - 1) : from.length);
            for (int n = random.nextInt(4); n >= 0; n--) {
                bad[random.nextInt(Math.min(bad.length, 300))] = (byte) random.nextInt(256);
            }
            try {
                PiEmote.unpack(bad).emote.pose(5);
                read++;
            } catch (PiEmote.Problem expected) {
                // as it should be
            }
        }
        System.out.println(read + " of 20000 damaged emotes could still be read, " + problems + " problems");
        System.exit(problems == 0 ? 0 : 1);
    }
}
