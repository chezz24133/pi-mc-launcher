package dev.piclient;

import java.awt.Color;
import java.awt.Font;
import java.awt.Graphics2D;
import java.awt.RenderingHints;
import java.awt.image.BufferedImage;
import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import javax.imageio.ImageIO;

/**
 * Draws the pictures of docs/piemote.md with the same code that moves the players.
 * Arguments: the picture of all parts, that of the hands, then pairs of a .piemote file and its picture.
 */
public class PiEmotePictures {
    private static final int W = 104;
    private static final int H = 148;
    private static final String[][] PARTS = {
        {"\"right_arm\": 90", "\"right_arm\": 180", "\"right_arm\": [0, 90]", "\"right_arm\": [90, 0, 45]", "\"right_arm\": -40", "\"left_arm\": 90"},
        {"\"body\": 40", "\"body\": [0, 45]", "\"body\": [0, 0, 30]", "\"head\": 30", "\"head\": [0, 45]", "\"head\": [0, 0, 25]"},
        {"\"right_elbow\": 90", "\"right_arm\": 90, \"right_elbow\": 90", "\"right_arm\": [0, 90, -90], \"right_elbow\": 90",
            "\"right_knee\": 90", "\"right_leg\": 90, \"right_knee\": 90", "\"right_leg\": 45, \"right_knee\": 90, \"left_leg\": 45, \"left_knee\": 90"},
        {"\"right_leg\": 60", "\"right_leg\": [0, 40]", "\"left_leg\": 60", "\"hips\": 4", "\"hips\": [0, 4]", "\"up\": 12"},
        {"\"spin\": 90", "\"spin\": 180", "\"flip\": 90", "\"flip\": -90", "\"flip\": [0, 90]", "\"flip\": [180, 0, 12]"},
    };

    private static Graphics2D paper(BufferedImage image) {
        Graphics2D g = image.createGraphics();
        g.setRenderingHint(RenderingHints.KEY_ANTIALIASING, RenderingHints.VALUE_ANTIALIAS_ON);
        g.setRenderingHint(RenderingHints.KEY_TEXT_ANTIALIASING, RenderingHints.VALUE_TEXT_ANTIALIAS_ON);
        g.setColor(new Color(0x30343C));
        g.fillRect(0, 0, image.getWidth(), image.getHeight());
        g.setFont(new Font(Font.SANS_SERIF, Font.PLAIN, 11));
        return g;
    }

    private static void cell(Graphics2D g, Pose pose, String label, int column, int row) {
        int x = column * W;
        int floor = row * H + H - 34;
        g.setColor(new Color(0x555B66));
        g.drawLine(x + 8, floor, x + W - 8, floor);
        EmoteCheck.draw(g, pose, x + W / 2, floor, 2.3f);
        g.setColor(Color.WHITE);
        String[] lines = label.split("(?<=[\\]\\d]), (?=[a-z])"); // one for each part
        if (lines.length > 2) {
            lines = new String[] {"both legs: 45", "both knees: 90"};
        }
        for (int i = 0; i < lines.length; i++) {
            int down = lines.length == 1 ? 10 : 18 - 13 * i;
            g.drawString(lines[i], x + (W - g.getFontMetrics().stringWidth(lines[i])) / 2, row * H + H - down);
        }
    }

    /** The right hand from close up, arm in the pose of someone who waves. */
    private static void hands(String file) throws Exception {
        String[][] shapes = {{"Open", "[-20, 0, 0, 0, 0, 13]"}, {"Fist", "88"}, {"Pointing", "[75, 0, 88, 88, 88]"}, {"Peace", "[90, 0, 0, 90, 90, 18]"},
            {"Thumbs up", "[-40, 90, 90, 90, 90]"}, {"Rock on", "[85, 0, 90, 90, 0, 8]"}};
        BufferedImage image = new BufferedImage(shapes.length * W, W + 24, BufferedImage.TYPE_INT_RGB);
        Graphics2D g = paper(image);
        for (int i = 0; i < shapes.length; i++) {
            String arm = i == 4 ? "\"right_arm\": 45, \"right_elbow\": 45" : "\"right_arm\": [0, 90, -90], \"right_elbow\": 90";
            String text = "{\"name\": \"x\", \"length\": 1, \"frames\": [{\"time\": 0, " + arm + ", \"right_fingers\": " + shapes[i][1] + "}]}";
            Graphics2D part = (Graphics2D) g.create(i * W, 0, W, W);
            part.setRenderingHints(g.getRenderingHints());
            EmoteCheck.drawHand(part, PiEmote.read(text.getBytes(StandardCharsets.UTF_8)).emote.pose(0), W / 2, W / 2, 10);
            g.setColor(Color.WHITE);
            g.drawString(shapes[i][0], i * W + (W - g.getFontMetrics().stringWidth(shapes[i][0])) / 2, W + 16);
        }
        ImageIO.write(image, "png", new File(file));
    }

    public static void main(String[] args) throws Exception {
        BufferedImage all = new BufferedImage(PARTS[0].length * W, PARTS.length * H, BufferedImage.TYPE_INT_RGB);
        Graphics2D g = paper(all);
        for (int row = 0; row < PARTS.length; row++) {
            for (int column = 0; column < PARTS[row].length; column++) {
                String text = "{\"name\": \"x\", \"length\": 1, \"frames\": [{\"time\": 0, " + PARTS[row][column] + "}]}";
                cell(g, PiEmote.read(text.getBytes(StandardCharsets.UTF_8)).emote.pose(0), PARTS[row][column].replace("\"", ""), column, row);
            }
        }
        ImageIO.write(all, "png", new File(args[0]));
        hands(args[1]);
        for (int i = 2; i + 1 < args.length; i += 2) {
            PiEmote e = PiEmote.read(Files.readAllBytes(Path.of(args[i])));
            int frames = 8;
            BufferedImage strip = new BufferedImage(frames * W, H, BufferedImage.TYPE_INT_RGB);
            Graphics2D s = paper(strip);
            for (int f = 0; f < frames; f++) {
                double at = e.length * f / (e.loop ? frames : frames - 1);
                cell(s, e.emote.pose(at * 20), String.format(java.util.Locale.ROOT, "%.2f s", at), f, 0);
            }
            ImageIO.write(strip, "png", new File(args[i + 1]));
        }
    }
}
