package dev.piclient;

import java.awt.Color;
import java.awt.Graphics2D;
import java.awt.RenderingHints;
import java.awt.geom.Path2D;
import java.awt.image.BufferedImage;
import java.io.File;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import javax.imageio.ImageIO;
import org.joml.Matrix4f;
import org.joml.Vector3f;

/**
 * Tries every emote without the game: moves without jumps, feet on the ground, notes a note block can play. With a file
 * name it also draws them all. Compile together with Pose, Tune and Emote; needs only JOML.
 */
public class EmoteCheck {
    private static final Set<String> VOICES = Set.of("harp", "bit", "pling", "bass", "xylophone", "iron_xylophone", "guitar", "chime", "bell",
            "banjo", "flute", "cow_bell", "didgeridoo", "trumpet", "basedrum", "snare", "hat");
    /** x, y, z, width, height, depth and color of each part, as in the game. */
    private static final float[][] BOXES = {
        {}, {-4, -8, -4, 8, 8, 8}, {-4, 0, -2, 8, 12, 4}, {-3, -2, -2, 4, 12, 4}, {-1, -2, -2, 4, 12, 4}, {-2, 0, -2, 4, 12, 4}, {-2, 0, -2, 4, 12, 4},
    };
    private static final int[] COLORS = {0, 0xE0A97E, 0x2FA7B5, 0xE07A3F, 0x4A7DD6, 0x7A4FB5, 0x47418F};
    private static final int[][] FACES = {{0, 1, 3, 2}, {4, 5, 7, 6}, {0, 1, 5, 4}, {2, 3, 7, 6}, {0, 2, 6, 4}, {1, 3, 7, 5}};
    static final List<String> PROBLEMS = new ArrayList<>();

    private static Vector3f[] corners(Pose pose, int part) {
        Matrix4f m = new Matrix4f();
        for (int i : new int[] {Pose.ROOT, part}) {
            float[] p = pose.parts[i];
            m.translate(p[0], p[1], p[2]).rotateZYX(p[5], p[4], p[3]);
        }
        float[] b = BOXES[part];
        Vector3f[] out = new Vector3f[8];
        for (int i = 0; i < 8; i++) {
            out[i] = m.transformPosition(new Vector3f(b[0] + (i & 1) * b[3], b[1] + (i >> 1 & 1) * b[4], b[2] + (i >> 2) * b[5]));
        }
        return out;
    }

    private static void problem(Emote e, String what) {
        PROBLEMS.add(e.id() + ": " + what);
    }

    static void check(Emote e) {
        int length = e.endless() ? e.tune().beatTicks() * 32 : e.ticks();
        Vector3f[][] before = null;
        float deepest = 0;
        float fastest = 0;
        for (int i = 0; i <= length * 4; i++) {
            Vector3f[][] now = new Vector3f[7][];
            Pose pose = e.pose(i / 4.0);
            for (int part = 1; part < 7; part++) {
                now[part] = corners(pose, part);
                for (int c = 0; c < 8; c++) {
                    if (!now[part][c].isFinite()) {
                        problem(e, "not a number");
                        return;
                    }
                    deepest = Math.max(deepest, now[part][c].y - 24);
                    fastest = before == null ? 0 : Math.max(fastest, now[part][c].distance(before[part][c]));
                }
            }
            before = now;
        }
        if (deepest > 3) {
            problem(e, "is " + deepest + " pixels in the ground");
        }
        if (fastest > 6) {
            problem(e, "jumps " + fastest + " pixels in a quarter tick");
        }
        int[] notes = {0};
        for (int tick = 0; tick < length; tick++) {
            e.tune().play(tick, e.endless(), (voice, note) -> {
                notes[0]++;
                if (!VOICES.contains(voice) || note < 0 || note > 24) {
                    problem(e, "can't play " + voice + " " + note);
                }
            });
        }
        if (notes[0] == 0 && e.tune() != Tune.SILENT) {
            problem(e, "has no sound");
        }
        if (!e.id().matches("[a-z_]{1,24}") || e.title().length() > 16) {
            problem(e, "has a bad name");
        }
    }

    static void draw(Graphics2D g, Pose pose, int left, int top, float size) {
        record Face(Path2D shape, float depth, Color color) {}
        List<Face> faces = new ArrayList<>();
        Matrix4f view = new Matrix4f().rotateX(-0.25f).rotateY(-0.55f);
        for (int part = 1; part < 7; part++) {
            Vector3f[] c = corners(pose, part);
            for (int f = 0; f < 6; f++) {
                Path2D shape = new Path2D.Float();
                float depth = 0;
                for (int i = 0; i < 4; i++) {
                    Vector3f v = view.transformPosition(new Vector3f(c[FACES[f][i]]).sub(0, 24, 0));
                    depth += v.z;
                    float x = left + v.x * size; // as seen from the front, so the right arm is on the left side
                    float y = top + v.y * size;
                    if (i == 0) {
                        shape.moveTo(x, y);
                    } else {
                        shape.lineTo(x, y);
                    }
                }
                shape.closePath();
                Color color = new Color(COLORS[part]);
                faces.add(new Face(shape, depth, f == 0 ? part == Pose.HEAD ? new Color(0xFFE0B0) : color.brighter() : f < 2 ? color.darker() : color));
            }
        }
        faces.sort(Comparator.comparingDouble(Face::depth).reversed());
        for (Face f : faces) {
            g.setColor(f.color);
            g.fill(f.shape);
            g.setColor(new Color(0x40000000, true));
            g.draw(f.shape);
        }
    }

    public static void main(String[] args) throws Exception {
        Set<Integer> looks = new HashSet<>();
        for (Emote e : Emote.ALL.values()) {
            check(e);
            looks.add(java.util.Arrays.deepHashCode(e.pose(7.3).parts));
        }
        if (looks.size() != Emote.ALL.size()) {
            PROBLEMS.add("two emotes are the same");
        }
        if (args.length > 0) {
            int frames = 6;
            int columns = 3;
            int w = 52;
            int h = 84;
            List<Emote> all = List.copyOf(Emote.ALL.values());
            int rows = (all.size() + columns - 1) / columns;
            BufferedImage sheet = new BufferedImage(columns * (frames * w + 16), rows * h, BufferedImage.TYPE_INT_RGB);
            Graphics2D g = sheet.createGraphics();
            g.setRenderingHint(RenderingHints.KEY_ANTIALIASING, RenderingHints.VALUE_ANTIALIAS_ON);
            g.setColor(new Color(0x30343C));
            g.fillRect(0, 0, sheet.getWidth(), sheet.getHeight());
            for (int i = 0; i < all.size(); i++) {
                Emote e = all.get(i);
                int x = i % columns * (frames * w + 16);
                int y = i / columns * h;
                g.setColor(new Color(0x555B66));
                g.drawLine(x, y + h - 12, x + frames * w, y + h - 12);
                for (int f = 0; f < frames; f++) {
                    double age = e.endless() ? f * e.tune().beatTicks() * 0.7 + 1 : e.ticks() * (f + 0.5) / frames;
                    draw(g, e.pose(age), x + w / 2 + f * w, y + h - 12, 1.45f);
                }
                g.setColor(Color.WHITE);
                g.drawString(e.title(), x + 3, y + 11);
            }
            ImageIO.write(sheet, "png", new File(args[0]));
        }
        PROBLEMS.forEach(System.out::println);
        System.out.println(Emote.ALL.size() + " emotes, " + PROBLEMS.size() + " problems");
        System.exit(PROBLEMS.isEmpty() ? 0 : 1);
    }
}
