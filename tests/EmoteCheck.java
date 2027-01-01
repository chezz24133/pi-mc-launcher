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
 * name it also draws them all. Compile together with Pose, Joint, Tune and Emote; needs only JOML.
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

    private static Matrix4f place(Pose pose, int part) {
        Matrix4f m = new Matrix4f();
        for (int i : new int[] {Pose.ROOT, part}) {
            float[] p = pose.parts[i];
            m.translate(p[0], p[1], p[2]).rotateZYX(p[5], p[4], p[3]);
        }
        return m;
    }

    private static float joint(int part) {
        return part == Pose.RIGHT_ARM || part == Pose.LEFT_ARM ? Joint.ELBOW : Joint.KNEE;
    }

    private static Vector3f[] box(int part) {
        float[] b = BOXES[part];
        Vector3f[] out = new Vector3f[8];
        for (int i = 0; i < 8; i++) {
            out[i] = new Vector3f(b[0] + (i & 1) * b[3], b[1] + (i >> 1 & 1) * b[4], b[2] + (i >> 2) * b[5]);
        }
        return out;
    }

    private static Vector3f[] corners(Pose pose, int part) {
        Matrix4f m = place(pose, part);
        Vector3f[] out = box(part);
        for (Vector3f v : out) {
            if (pose.bends[part] != 0) {
                Joint.move(v, pose.bends[part], joint(part));
            }
            m.transformPosition(v);
        }
        return out;
    }

    /** One side of a part as the game draws it, in two pieces if it is bent there. */
    private static List<Vector3f[]> pieces(Pose pose, int part, int[] face) {
        Vector3f[] box = box(part);
        Joint.Corner[] corners = new Joint.Corner[4];
        for (int i = 0; i < 4; i++) {
            Vector3f v = box[face[i]];
            corners[i] = new Joint.Corner(v.x, v.y, v.z, 0, 0);
        }
        List<Joint.Corner[]> sides = new ArrayList<>();
        if (Joint.bent(pose.bends[part])) {
            Joint.side(corners, pose.bends[part], joint(part), (four, lower) -> sides.add(four));
        } else {
            sides.add(corners);
        }
        Matrix4f m = place(pose, part);
        return sides.stream().map(four -> java.util.Arrays.stream(four).map(c -> m.transformPosition(new Vector3f(c.x(), c.y(), c.z()))).toArray(Vector3f[]::new)).toList();
    }

    private static void problem(Emote e, String what) {
        PROBLEMS.add(e.id() + ": " + what);
    }

    /** A bent arm has to stay one piece, as long as before, and keep the whole skin. */
    private static void checkJoint() {
        for (int tenths = -26; tenths <= 26; tenths++) {
            float turn = tenths / 10f;
            Set<String> ends = new HashSet<>();
            for (int[] face : FACES) {
                Joint.Corner[] side = new Joint.Corner[4];
                for (int i = 0; i < 4; i++) {
                    Vector3f v = box(Pose.RIGHT_ARM)[face[i]];
                    side[i] = new Joint.Corner(v.x, v.y, v.z, v.x + v.z, v.y);
                }
                Joint.side(side, turn, Joint.ELBOW, (four, lower) -> {
                    for (int i = 0; i < 4; i++) {
                        Joint.Corner a = four[i];
                        Joint.Corner b = four[(i + 1) % 4];
                        // Every edge has to belong to two sides, or there is a hole
                        String one = Math.round(a.x() * 50) + " " + Math.round(a.y() * 50) + " " + Math.round(a.z() * 50);
                        String two = Math.round(b.x() * 50) + " " + Math.round(b.y() * 50) + " " + Math.round(b.z() * 50);
                        String edge = one.compareTo(two) < 0 ? one + "," + two : two + "," + one;
                        if (!ends.remove(edge)) {
                            ends.add(edge);
                        }
                        if (a.v() < -2 || a.v() > 10 || lower != (Math.max(a.v(), Math.max(b.v(), four[(i + 2) % 4].v())) > Joint.ELBOW + 0.01f)) {
                            PROBLEMS.add("the skin is wrong on an arm bent by " + turn);
                        }
                    }
                });
            }
            if (!ends.isEmpty()) {
                PROBLEMS.add("an arm bent by " + turn + " has a hole");
            }
            Vector3f hand = Joint.move(new Vector3f(0, 10, 0), turn, Joint.ELBOW);
            if (Math.abs(hand.distance(0, Joint.ELBOW, 0) - 6) > 0.01) {
                PROBLEMS.add("a forearm bent by " + turn + " is longer or shorter");
            }
        }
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
            for (int f = 0; f < 6; f++) {
                for (Vector3f[] piece : pieces(pose, part, FACES[f])) {
                    Path2D shape = new Path2D.Float();
                    float depth = 0;
                    for (int i = 0; i < 4; i++) {
                        Vector3f v = view.transformPosition(new Vector3f(piece[i]).sub(0, 24, 0));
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
        checkJoint();
        Set<Integer> looks = new HashSet<>();
        for (Emote e : Emote.ALL.values()) {
            check(e);
            Pose pose = e.pose(7.3);
            looks.add(31 * java.util.Arrays.deepHashCode(pose.parts) + java.util.Arrays.hashCode(pose.bends));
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
