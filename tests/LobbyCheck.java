package dev.piclient;

import java.awt.Color;
import java.awt.Graphics2D;
import java.awt.image.BufferedImage;
import java.io.File;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Random;
import javax.imageio.ImageIO;

/**
 * Throws the players of the title screen around and lets faces talk, without the game. With a file name and skins it also
 * draws which parts of the faces it found. Compile together with Pose, Doll and Face; needs only JOML.
 */
public class LobbyCheck {
    private static final List<String> PROBLEMS = new ArrayList<>();

    private static void check(boolean good, String problem) {
        if (!good) {
            PROBLEMS.add(problem);
        }
    }

    private static void settle(Doll doll, String how) {
        doll.drop();
        double lowest = 9;
        for (int i = 0; i < 60 * 15; i++) {
            doll.move(1 / 60.0, 0, 0);
            lowest = Math.min(lowest, doll.y);
            check(Double.isFinite(doll.x + doll.y + doll.tilt) && Math.abs(doll.x) <= doll.wide + 0.5 && doll.y < doll.high + 1, how + ": left the stage at " + doll.x + " " + doll.y);
        }
        check(lowest > 0.15, how + ": sank into the floor, " + lowest);
        check(!doll.loose() && Math.abs(doll.x - doll.home) < 0.03 && Math.abs(Math.sin(doll.tilt)) < 0.02 && Math.cos(doll.tilt) > 0.9,
                how + ": did not get home and up, " + doll.x + " " + doll.tilt + " " + doll.loose());
        check(doll.wild() < 0.02 && doll.pace() < 0.02, how + ": still moving, " + doll.wild() + " " + doll.pace());
    }

    private static void dolls() {
        Doll walker = new Doll(3, 0);
        double fastest = 0;
        for (int i = 0; i < 300; i++) {
            double before = walker.x;
            walker.move(1 / 60.0, 0, 0);
            fastest = Math.max(fastest, Math.abs(walker.x - before) * 60);
        }
        check(Math.abs(walker.x) < 0.03 && fastest < 2.5 && walker.steps() > 5, "walks home: " + walker.x + " at " + fastest);

        Doll upright = new Doll(0, 0);
        check(upright.has(0, 1.7) && upright.has(0, 0.1) && !upright.has(0.6, 1) && !upright.has(0, 2.1), "wrong size to grab");
        upright.grab(0, 1.7);
        for (int i = 0; i < 400; i++) {
            upright.move(1 / 60.0, 0.5, 2.6);
        }
        check(Math.abs(upright.tilt) < 0.1 && Math.abs(upright.y - 1.8) < 0.1 && Math.abs(upright.x - 0.5) < 0.1, "hangs from the head: " + upright.x + " " + upright.y + " " + upright.tilt);
        settle(upright, "let go");

        Doll upsideDown = new Doll(0, 0);
        upsideDown.grab(0.1, 0.1);
        for (int i = 0; i < 900; i++) {
            upsideDown.move(1 / 60.0, 0, 2.6 + 0.01 * (i % 2));
        }
        check(Math.cos(upsideDown.tilt) < -0.9, "hangs from the feet: " + upsideDown.tilt);
        settle(upsideDown, "dropped on the head");

        Random random = new Random(5);
        for (int n = 0; n < 60; n++) {
            Doll doll = new Doll(random.nextDouble() * 4 - 2, random.nextDouble() * 4 - 2);
            doll.grab(doll.x + random.nextDouble() * 0.6 - 0.3, random.nextDouble() * 1.8);
            double x = 0;
            double y = 1;
            for (int i = 0; i < 90; i++) {
                x = Math.clamp(x + random.nextGaussian() * 0.6, -3, 3);
                y = Math.clamp(y + random.nextGaussian() * 0.6, 0, 3);
                doll.move(random.nextInt(20) == 0 ? 0.4 : 1 / 60.0, x, y);
                check(Double.isFinite(doll.tilt) && Math.abs(doll.x) < 5 && doll.y < 5 && doll.y > 0.1, "shaken: " + doll.x + " " + doll.y);
                for (float[] part : doll.pose().parts) {
                    for (float value : part) {
                        check(Float.isFinite(value), "a pose without numbers");
                    }
                }
            }
            settle(doll, "thrown " + n);
        }
        Doll jumper = new Doll(0, 0);
        jumper.hop();
        double highest = 0;
        for (int i = 0; i < 60; i++) {
            jumper.move(1 / 60.0, 0, 0);
            highest = Math.max(highest, jumper.y);
        }
        check(highest > 1.4 && highest < 2.4 && !jumper.loose(), "hop: " + highest);
    }

    private static void faces() {
        int[] skin = new int[64];
        Arrays.fill(skin, 0xE0B090);
        Arrays.fill(skin, 0, 8, 0x402010);
        for (int x : new int[] {1, 6}) {
            skin[32 + x] = 0xFFFFFF;
        }
        skin[34] = skin[37] = 0x3050A0;
        skin[6 * 8 + 3] = skin[6 * 8 + 4] = 0x804040;
        Face face = Face.find(skin);
        check(new String(face.marks).equals(".".repeat(32) + ".ee..ee." + ".".repeat(8) + "...mm..." + ".".repeat(8)), "found " + new String(face.marks));
        check(face.pair(Face.EYE).length == 2 && face.pair(Face.EYE)[0].equals(new Face.Box(1, 4, 3, 5)), "eyes: " + Arrays.toString(face.pair(Face.EYE)));
        check(face.text().equals(Face.read(face.text()).text()), "text and back");
        check(Face.read(face.text().substring(0, 86)).height == Face.USUAL, "a face from before the brows had a height");
        for (Face.Box eye : face.pair(Face.EYE)) {
            for (float raised = -1; raised <= 2; raised += 0.05f) {
                for (float top : face.brow(eye, eye.y1() - 0.95f, 0.6f, eye, raised)) {
                    check(top >= 0 && top + 0.6f <= eye.y1() + 1e-4, "a brow in the eye: " + top + " when raised by " + raised);
                }
            }
            float usual = face.brow(eye, 3, 0.6f, eye, 0)[0];
            face.height = Face.USUAL + 4;
            check(Math.abs(usual - 1 - face.brow(eye, 3, 0.6f, eye, 0)[0]) < 1e-4, "the slider moves the brows a pixel up");
            face.height = Face.USUAL;
        }
        for (String wrong : new String[] {null, "", "2" + face.text().substring(1), face.text() + "0", face.text().replace('e', 'x')}) {
            check(Face.read(wrong) == null, "took " + wrong);
        }
        Face.Mood mood = new Face.Mood(3);
        int blinks = 0;
        boolean closed = false;
        float quiet = 0;
        float widest = 0;
        float brows = 0;
        for (int i = 0; i < 60 * 60; i++) {
            double now = i / 60.0;
            boolean talks = now > 30;
            Face.Look look = mood.look(face, skin, skin, talks ? 0.6 + 0.4 * Math.sin(now * 9) : 0, now);
            check(look.closed() >= 0 && look.closed() <= 1 && look.open() >= 0 && look.open() <= 1 && look.raised() >= -1 && look.raised() <= 1.01, "out of range: " + look);
            blinks += !closed && look.closed() > 0.5 ? 1 : 0;
            closed = look.closed() > 0.5;
            quiet = talks ? quiet : Math.max(quiet, look.open());
            widest = Math.max(widest, look.open());
            brows = Math.max(brows, look.raised());
        }
        check(blinks > 8 && blinks < 40, blinks + " blinks in a minute");
        check(quiet < 0.01 && widest > 0.6 && brows > 0.6, "mouth " + quiet + " to " + widest + ", brows " + brows);
    }

    /** Each skin's face, and next to it what was found: eyes blue, brows none, mouth red, and the three colors. */
    private static void draw(String to, List<String> skins) throws Exception {
        int cell = 12;
        BufferedImage out = new BufferedImage(8 * cell * 2 + 50, skins.size() * (8 * cell + 8), BufferedImage.TYPE_INT_RGB);
        Graphics2D g = out.createGraphics();
        for (int n = 0; n < skins.size(); n++) {
            BufferedImage skin = ImageIO.read(new File(skins.get(n)));
            int[] colors = new int[64];
            for (int i = 0; i < 64; i++) {
                int hat = skin.getRGB(40 + i % 8, 8 + i / 8);
                colors[i] = (hat >>> 24 > 128 ? hat : skin.getRGB(8 + i % 8, 8 + i / 8)) & 0xFFFFFF;
            }
            Face face = Face.find(colors);
            for (int i = 0; i < 64; i++) {
                int x = i % 8 * cell;
                int y = i / 8 * cell + n * (8 * cell + 8);
                g.setColor(new Color(colors[i]));
                g.fillRect(x, y, cell, cell);
                g.fillRect(x + 8 * cell + 8, y, cell, cell);
                char mark = face.marks[i];
                if (mark != Face.NONE) {
                    g.setColor(mark == Face.EYE ? Color.BLUE : mark == Face.MOUTH ? Color.RED : Color.GREEN);
                    g.drawRect(x + 8 * cell + 9, y + 1, cell - 3, cell - 3);
                    g.drawRect(x + 8 * cell + 10, y + 2, cell - 5, cell - 5);
                }
            }
            int[] own = {face.lid, face.brow, face.mouth};
            for (int i = 0; i < 3; i++) {
                g.setColor(new Color(own[i]));
                g.fillRect(16 * cell + 16, n * (8 * cell + 8) + i * 32, 28, 28);
            }
        }
        ImageIO.write(out, "png", new File(to));
    }

    /** Arms and legs go faster the faster someone is moved around. */
    private static double busy(double mouse) {
        Doll doll = new Doll(0, 0);
        doll.grab(0, 1.5);
        double before = 0;
        for (int i = 0; i < 240; i++) {
            if (i == 120) {
                before = doll.phase();
            }
            doll.move(1 / 60.0, Math.sin(i / 60.0 * mouse) * 1.5, 1.8);
        }
        return doll.phase() - before;
    }

    private static void hurry() {
        double still = busy(0);
        double slow = busy(3);
        double fast = busy(9);
        if (!(still < 10 && slow > still * 1.5 && fast > slow * 1.4)) {
            PROBLEMS.add("Moving faster must look faster: " + still + ", " + slow + ", " + fast);
        }
    }

    public static void main(String[] args) throws Exception {
        dolls();
        hurry();
        faces();
        if (args.length > 1) {
            draw(args[0], Arrays.asList(args).subList(1, args.length));
        }
        PROBLEMS.stream().distinct().limit(20).forEach(System.out::println);
        System.out.println(PROBLEMS.isEmpty() ? "The lobby is fine" : PROBLEMS.size() + " problems");
        System.exit(PROBLEMS.isEmpty() ? 0 : 1);
    }
}
