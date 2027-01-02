package dev.piclient;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Locale;
import org.joml.Quaternionf;
import org.joml.Vector3f;

/** Writes where the game puts points of every part, for test_emotes.py. Arguments: .piemote files. */
public class PiEmotePoses {
    public static void main(String[] files) throws Exception {
        for (String file : files) {
            PiEmote e = PiEmote.read(Files.readAllBytes(Path.of(file)));
            for (int i = 0; i <= 40; i++) {
                double t = e.length * 1.3 * i / 40;
                Pose p = e.emote.pose(t * 20);
                StringBuilder line = new StringBuilder(Path.of(file).getFileName() + String.format(Locale.ROOT, " %.4f", t));
                for (int part = 1; part < 7; part++) {
                    for (Vector3f at : new Vector3f[] {new Vector3f(), new Vector3f(3, 0, 0), new Vector3f(0, 10, 1)}) {
                        float[] own = p.parts[part];
                        float[] root = p.parts[Pose.ROOT];
                        if (part >= Pose.RIGHT_ARM) {
                            Joint.move(at, p.bends[part], part < Pose.RIGHT_LEG ? Joint.ELBOW : Joint.KNEE);
                        }
                        for (float[] m : new float[][] {own, root}) {
                            new Quaternionf().rotationZYX(m[5], m[4], m[3]).transform(at).add(m[0], m[1], m[2]);
                        }
                        line.append(String.format(Locale.ROOT, " %.2f %.2f %.2f", at.x, at.y, at.z));
                    }
                }
                for (float[] hand : p.hands) {
                    for (float finger : hand) {
                        line.append(String.format(Locale.ROOT, " %.2f", finger));
                    }
                }
                System.out.println(line.toString().replace("-0.00", "0.00"));
            }
        }
    }
}
