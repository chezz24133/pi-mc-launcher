package dev.piclient;

import java.nio.ByteBuffer;
import java.util.Arrays;
import java.util.Random;
import net.minecraft.core.Direction;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.WaterFluid;
import org.joml.Vector3f;
import org.joml.Vector3fc;
import org.lwjgl.system.MemoryUtil;

/**
 * Turns a place into one long list of corners for the graphics chip, with light and haze already in their colors. Only what
 * can be seen from where the player stands, so that it costs a small computer little. Near things come first: they hide
 * what is behind them before that is drawn. Runs beside the game.
 */
final class Mesh3d {
    static final int CORNER = 24; // bytes: three floats for the place, two for the picture, four bytes for the color
    private static final int MOST = 250_000; // faces
    private static final double SEEN = 92;
    private static final double HAZE = 52; // from here on it fades into the sky
    private static final Direction[] SIDES = Direction.values();

    /** What a model is made of. cull: the side of its block it lies on, or null. */
    interface Faces {
        void face(Direction cull, Direction to, Vector3fc[] corners, float[] u, float[] v, int tint, int shines, boolean seeThrough);
    }

    private final Place3d place;
    private final boolean[] solid;
    private float[] data = new float[1 << 20]; // eight for each corner: x y z, u v, and red green blue
    private float[] fades = new float[1 << 17];
    private float[] far = new float[1 << 15];
    private boolean[] clear = new boolean[1 << 15];
    private int faces;
    private final float[] skyLight = new float[3];
    private double cameraX, cameraY, cameraZ;
    private double sin, cos;

    private Mesh3d(Place3d place) {
        this.place = place;
        solid = new boolean[place.palette.size()];
        for (int i = 0; i < solid.length; i++) {
            solid[i] = place.palette.get(i).isSolidRender();
        }
    }

    /** The caller has to free it. */
    static ByteBuffer build(Place3d place, boolean onlySky) {
        Mesh3d mesh = new Mesh3d(place);
        mesh.sin = Math.sin(Math.toRadians(place.yaw));
        mesh.cos = Math.cos(Math.toRadians(place.yaw));
        mesh.cameraX = place.x + mesh.sin * Scene.USUAL_WAY;
        mesh.cameraY = place.y + Scene.USUAL_HEIGHT;
        mesh.cameraZ = place.z - mesh.cos * Scene.USUAL_WAY;
        mesh.sky();
        int first = mesh.faces;
        if (!onlySky) {
            mesh.blocks();
        }
        return mesh.sorted(first);
    }

    // Colors of the sky

    /** 1 at noon, 0 at night. */
    private static double day(int time) {
        double part = Math.floorMod(time - 6000, 24000) / 24000.0;
        double sun = part + (0.5 - Math.cos(part * Math.PI) / 2 - part) / 3; // as the game does it: the days are longer
        return Math.clamp(Math.cos(sun * 2 * Math.PI) * 2 + 0.5, 0, 1);
    }

    private static float[] mix(float[] a, float[] b, double much) {
        float[] c = new float[3];
        for (int i = 0; i < 3; i++) {
            c[i] = (float) (a[i] + (b[i] - a[i]) * much);
        }
        return c;
    }

    private static float[] color(int rgb) {
        return new float[] {(rgb >> 16 & 255) / 255f, (rgb >> 8 & 255) / 255f, (rgb & 255) / 255f};
    }

    private void sky() {
        double day = day(place.time);
        float[] top = mix(color(0x04060F), color(0x4F86E8), day);
        float[] low = mix(color(0x0E1322), color(0xBFD9FF), day);
        double evening = Math.clamp(1 - Math.abs(Math.abs(place.time - 18000) / 1000.0 - 5.3) / 1.6, 0, 1);
        low = mix(low, color(0xF2914B), evening * 0.75);
        float[] light = mix(color(0x2A3350), color(0xFFFFFF), day);
        light = mix(light, color(0xFFC89A), evening * 0.5);
        if (place.sky == Place3d.Sky.NETHER) {
            top = low = color(0x330A08);
            light = color(0x6A4A42);
        } else if (place.sky == Place3d.Sky.END) {
            top = color(0x0B0812);
            low = color(0x1A1424);
            light = color(0x6E6480);
        }
        System.arraycopy(light, 0, skyLight, 0, 3);
        int around = 24;
        double[] heights = {-90, -4, 3, 12, 28, 50, 90};
        double[] blue = {0, 0, 0.05, 0.3, 0.65, 0.9, 1};
        for (int ring = 0; ring + 1 < heights.length; ring++) {
            float[] a = mix(low, top, blue[ring]);
            float[] b = mix(low, top, blue[ring + 1]);
            for (int i = 0; i < around; i++) {
                double from = i * 2 * Math.PI / around;
                double to = (i + 1) * 2 * Math.PI / around;
                float[][] corners = {dome(from, heights[ring]), dome(to, heights[ring]), dome(to, heights[ring + 1]), dome(from, heights[ring + 1])};
                plain(corners, new float[][] {a, a, b, b}, 1);
            }
        }
        if (place.sky != Place3d.Sky.OPEN) {
            return;
        }
        Random random = new Random(7);
        if (day < 0.5) {
            for (int i = 0; i < 260; i++) {
                double angle = random.nextDouble() * 2 * Math.PI;
                double up = Math.toDegrees(Math.asin(random.nextDouble()));
                double size = 0.08 + random.nextDouble() * 0.12;
                square(angle, up + 3, size, new float[] {1, 1, 1}, (float) ((0.5 - day) * (0.8 + random.nextDouble())), 380);
            }
        }
        // It rises in the east and is never in the picture at noon, so it stands a bit lower
        double turn = place.time / 24000.0 * 2 * Math.PI;
        double sunUp = Math.toDegrees(Math.asin(Math.sin(turn)));
        double east = Math.cos(turn) >= 0 ? 0 : Math.PI;
        if (sunUp > -6) {
            square(east, sunUp, 4.2, new float[] {1, 0.98f, 0.8f}, 1, 375);
        }
        if (sunUp < 6) {
            square(east + Math.PI, -sunUp, 3, new float[] {0.85f, 0.88f, 0.95f}, 1, 375);
        }
        float[] white = mix(color(0x20263A), color(0xFFFFFF), day);
        double high = Math.max(cameraY + 46, place.h + 14);
        for (int i = -22; i < 22; i++) {
            for (int j = -22; j < 22; j++) {
                double cloud = Math.sin(i * 0.55 + j * 0.2) + Math.sin(j * 0.75 - i * 0.12 + 2) + Math.sin(i * 1.7 + j * 1.3) * 0.7;
                double away = Math.hypot(i, j) / 22;
                if (cloud > 0.75 && away < 1) {
                    double x = cameraX + i * 12;
                    double z = cameraZ + j * 12;
                    float[][] corners = {at(x, high, z), at(x + 12, high, z), at(x + 12, high, z + 12), at(x, high, z + 12)};
                    plain(corners, new float[][] {white, white, white, white}, (float) (0.75 * (1 - away * away)));
                }
            }
        }
    }

    private static float[] at(double x, double y, double z) {
        return new float[] {(float) x, (float) y, (float) z};
    }

    private float[] dome(double angle, double up) {
        return round(angle, up, 400);
    }

    private float[] round(double angle, double up, double size) {
        double flat = Math.cos(Math.toRadians(up)) * size;
        return at(cameraX + Math.cos(angle) * flat, cameraY + Math.sin(Math.toRadians(up)) * size, cameraZ + Math.sin(angle) * flat);
    }

    private void square(double angle, double up, double degrees, float[] color, float solid, double away) {
        double wide = Math.toRadians(degrees) / Math.max(0.2, Math.cos(Math.toRadians(up)));
        float[][] corners = {round(angle - wide, up - degrees, away), round(angle + wide, up - degrees, away),
                round(angle + wide, up + degrees, away), round(angle - wide, up + degrees, away)};
        plain(corners, new float[][] {color, color, color, color}, Math.clamp(solid, 0, 1));
    }

    private void plain(float[][] corners, float[][] colors, float opacity) {
        for (int i = 0; i < 4; i++) {
            corner(i, corners[i][0], corners[i][1], corners[i][2], -1, -1, colors[i][0], colors[i][1], colors[i][2], opacity);
        }
        end(0, false);
    }

    // The list

    private void corner(int i, float x, float y, float z, float u, float v, float r, float g, float b, float opacity) {
        int at = (faces * 4 + i) * 8;
        if (at + 8 > data.length) {
            data = Arrays.copyOf(data, data.length * 2);
            fades = Arrays.copyOf(fades, fades.length * 2);
        }
        data[at] = x;
        data[at + 1] = y;
        data[at + 2] = z;
        data[at + 3] = u;
        data[at + 4] = v;
        data[at + 5] = r;
        data[at + 6] = g;
        data[at + 7] = b;
        fades[faces * 4 + i] = opacity;
    }

    private void end(double away, boolean seeThrough) {
        if (faces == far.length) {
            far = Arrays.copyOf(far, far.length * 2);
            clear = Arrays.copyOf(clear, clear.length * 2);
        }
        far[faces] = (float) away;
        clear[faces++] = seeThrough;
    }

    private ByteBuffer sorted(int first) {
        long[] order = new long[faces - first];
        for (int i = first; i < faces; i++) {
            // First everything solid from near to far, then what one can see through, the other way round
            long key = clear[i] ? 2_000_000L - (long) (far[i] * 1000) + 1_000_000L : (long) (far[i] * 1000);
            order[i - first] = key << 32 | i;
        }
        Arrays.sort(order);
        ByteBuffer bytes = MemoryUtil.memAlloc(faces * 4 * CORNER);
        for (int n = 0; n < faces; n++) {
            int face = n < first ? n : (int) order[n - first];
            for (int i = face * 4; i < face * 4 + 4; i++) {
                for (int k = 0; k < 5; k++) {
                    bytes.putFloat(data[i * 8 + k]);
                }
                for (int k = 5; k < 8; k++) {
                    bytes.put((byte) Math.round(Math.clamp(data[i * 8 + k], 0f, 1f) * 255));
                }
                bytes.put((byte) Math.round(Math.clamp(fades[i], 0f, 1f) * 255));
            }
        }
        return bytes.flip();
    }

    // Blocks

    private void blocks() {
        RandomSource random = RandomSource.create(0);
        for (int y = 0; y < place.h; y++) {
            for (int z = 0; z < place.d; z++) {
                for (int x = 0; x < place.w; x++) {
                    int number = place.blocks[place.at(x, y, z)];
                    if (number == 0 || faces > MOST) {
                        continue;
                    }
                    // Seen from the feet: how far to the front, and how far to the side
                    double dx = x + 0.5 - place.x;
                    double dz = z + 0.5 - place.z;
                    double front = dz * cos - dx * sin;
                    double side = Math.abs(dx * cos + dz * sin);
                    if (front < -Scene.USUAL_WAY || front > SEEN || side > 7 + (front + Scene.USUAL_WAY) * 1.15) {
                        continue;
                    }
                    if (front < 0.8 && y + 0.5 > place.y) {
                        continue; // would stand between you and the players
                    }
                    block(x, y, z, place.palette.get(number), random);
                }
            }
        }
    }

    private boolean hides(BlockState state, int x, int y, int z, Direction to) {
        int nx = x + to.getStepX();
        int ny = y + to.getStepY();
        int nz = z + to.getStepZ();
        if (!place.has(nx, ny, nz)) {
            return ny < place.h; // nobody should see where the place was cut off
        }
        int other = place.blocks[place.at(nx, ny, nz)];
        return solid[other] || state.skipRendering(place.palette.get(other), to);
    }

    private void block(int x, int y, int z, BlockState state, RandomSource random) {
        boolean covered = true;
        for (Direction to : SIDES) {
            covered &= hides(state, x, y, z, to);
        }
        if (covered) {
            return;
        }
        FluidState fluid = state.getFluidState();
        if (!fluid.isEmpty()) {
            fluid(x, y, z, state, fluid);
        }
        random.setSeed(x * 3129871L ^ z * 116129781L ^ y);
        int tint = place.tint[place.at(x, y, z)] & 255;
        SceneGl.faces(state, random, (cull, to, corners, u, v, tinted, shines, seeThrough) -> {
            if (cull != null && hides(state, x, y, z, cull)) {
                return;
            }
            int color = tinted < 0 ? 0xFFFFFF : tint > 0 && tint < place.tints.size() ? place.tints.get(tint) : SceneGl.tint(state, tinted);
            face(x, y, z, to, corners, u, v, color, shines, seeThrough ? 0.62f : 1, seeThrough);
        });
    }

    private void face(int x, int y, int z, Direction to, Vector3fc[] corners, float[] u, float[] v, int color, int shines, float opacity, boolean seeThrough) {
        float ax = corners[1].x() - corners[0].x();
        float ay = corners[1].y() - corners[0].y();
        float az = corners[1].z() - corners[0].z();
        float bx = corners[2].x() - corners[1].x();
        float by = corners[2].y() - corners[1].y();
        float bz = corners[2].z() - corners[1].z();
        double nx = ay * bz - az * by;
        double ny = az * bx - ax * bz;
        double nz = ax * by - ay * bx;
        double length = Math.sqrt(nx * nx + ny * ny + nz * nz);
        if (length < 1e-7) {
            return;
        }
        double seen = ((cameraX - x - corners[0].x()) * nx + (cameraY - y - corners[0].y()) * ny + (cameraZ - z - corners[0].z()) * nz) / length;
        if (seen < -1.6) {
            return; // its back, also when the camera moves a bit
        }
        boolean straight = Math.max(Math.abs(nx), Math.max(Math.abs(ny), Math.abs(nz))) / length > 0.999;
        float shade = !straight ? 0.92f : to.getAxis() == Direction.Axis.Y ? to == Direction.UP ? 1 : 0.5f : to.getAxis() == Direction.Axis.Z ? 0.8f : 0.62f;
        float red = (color >> 16 & 255) / 255f * shade;
        float green = (color >> 8 & 255) / 255f * shade;
        float blue = (color & 255) / 255f * shade;
        double nearest = 1e9;
        for (int i = 0; i < 4; i++) {
            Vector3fc c = corners[i];
            float px = x + c.x();
            float py = y + c.y();
            float pz = z + c.z();
            light(x, y, z, c, straight ? to : null, shines);
            double away = Math.sqrt((px - cameraX) * (px - cameraX) + (py - cameraY) * (py - cameraY) + (pz - cameraZ) * (pz - cameraZ));
            nearest = Math.min(nearest, away);
            float haze = (float) Math.clamp(1 - (away - HAZE) / (SEEN - HAZE), 0, 1);
            corner(i, px, py, pz, u[i], v[i], red * lit[0], green * lit[1], blue * lit[2], opacity * haze * (2 - haze));
        }
        end(nearest, seeThrough);
    }

    private final float[] lit = new float[3];

    /** What the brightness slider does in the middle, where it is at first. */
    private static double lift(double light) {
        return light + (1 - Math.pow(1 - light, 4) - light) / 2;
    }

    /** The light at one corner: of the four blocks around it in front of the face, as the game's smooth lighting does. */
    private void light(int x, int y, int z, Vector3fc c, Direction to, int shines) {
        double sky = 0;
        double lamp = 0;
        double open = 1;
        if (to == null) {
            int light = place.light[place.at(x, y, z)];
            sky = light >> 4 & 15;
            lamp = light & 15;
        } else {
            double depth = switch (to.getAxis()) {
                case X -> c.x();
                case Y -> c.y();
                case Z -> c.z();
            };
            boolean outside = to.getAxisDirection() == Direction.AxisDirection.POSITIVE ? depth > 0.99 : depth < 0.01;
            int bx = x + (outside ? to.getStepX() : 0);
            int by = y + (outside ? to.getStepY() : 0);
            int bz = z + (outside ? to.getStepZ() : 0);
            int sx = c.x() > 0.5 ? 1 : -1;
            int sy = c.y() > 0.5 ? 1 : -1;
            int sz = c.z() > 0.5 ? 1 : -1;
            int count = 0;
            int dark = 0;
            for (int i = 0; i < 4; i++) {
                int a = i & 1;
                int b = i >> 1;
                int px = bx;
                int py = by;
                int pz = bz;
                switch (to.getAxis()) {
                    case X -> {
                        py += a * sy;
                        pz += b * sz;
                    }
                    case Y -> {
                        px += a * sx;
                        pz += b * sz;
                    }
                    case Z -> {
                        px += a * sx;
                        py += b * sy;
                    }
                }
                if (!place.has(px, py, pz)) {
                    sky += py >= place.h ? 15 : 0;
                    count += py >= place.h ? 1 : 0;
                    continue;
                }
                int at = place.at(px, py, pz);
                if (solid[place.blocks[at]]) {
                    dark++;
                    continue;
                }
                int light = place.light[at];
                sky += light >> 4 & 15;
                lamp += light & 15;
                count++;
            }
            if (count > 0) {
                sky /= count;
                lamp /= count;
            }
            open = 1 - dark * 0.2;
        }
        lamp = Math.max(lamp, shines);
        // As bright as in the game: 1 for 15, and quickly darker below
        double s = lift(sky / (60 - 3 * sky));
        double l = lift(lamp / (60 - 3 * lamp));
        float least = place.sky == Place3d.Sky.OPEN ? 0.05f : 0.38f;
        lit[0] = (float) (Math.min(1, Math.max(least, Math.max(s * skyLight[0], l))) * open);
        lit[1] = (float) (Math.min(1, Math.max(least, Math.max(s * skyLight[1], l * 0.86))) * open);
        lit[2] = (float) (Math.min(1, Math.max(least, Math.max(s * skyLight[2], l * 0.64))) * open);
    }

    static boolean water(FluidState fluid) {
        return fluid.getType() instanceof WaterFluid;
    }

    /** Water and lava, without the slope of what flows. */
    private void fluid(int x, int y, int z, BlockState state, FluidState fluid) {
        boolean water = water(fluid);
        boolean below = place.has(x, y + 1, z) && !place.get(x, y + 1, z).getFluidState().isEmpty();
        float top = below ? 1 : Math.max(0.1f, fluid.getOwnHeight());
        int tint = place.tint[place.at(x, y, z)] & 255;
        int color = !water ? 0xFFFFFF : tint > 0 && tint < place.tints.size() ? place.tints.get(tint) : 0x3F76E4;
        float[] picture = SceneGl.fluid(water);
        for (Direction to : SIDES) {
            int nx = x + to.getStepX();
            int ny = y + to.getStepY();
            int nz = z + to.getStepZ();
            boolean up = to == Direction.UP;
            if (!place.has(nx, ny, nz) ? !up : !place.get(nx, ny, nz).getFluidState().isEmpty() || solid[place.blocks[place.at(nx, ny, nz)]] && !up || up && below) {
                continue;
            }
            Vector3f[] c = switch (to) {
                case UP -> corners(0, top, 0, 0, top, 1, 1, top, 1, 1, top, 0);
                case DOWN -> corners(0, 0, 1, 0, 0, 0, 1, 0, 0, 1, 0, 1);
                case NORTH -> corners(1, top, 0, 1, 0, 0, 0, 0, 0, 0, top, 0);
                case SOUTH -> corners(0, top, 1, 0, 0, 1, 1, 0, 1, 1, top, 1);
                case WEST -> corners(0, top, 0, 0, 0, 0, 0, 0, 1, 0, top, 1);
                case EAST -> corners(1, top, 1, 1, 0, 1, 1, 0, 0, 1, top, 0);
            };
            float[] u = {picture[0], picture[0], picture[2], picture[2]};
            float[] v = {picture[1], picture[3], picture[3], picture[1]};
            face(x, y, z, to, c, u, v, color, water ? 0 : 15, water ? 0.78f : 1, water);
        }
    }

    private static Vector3f[] corners(float... at) {
        Vector3f[] corners = new Vector3f[4];
        for (int i = 0; i < 4; i++) {
            corners[i] = new Vector3f(at[i * 3], at[i * 3 + 1], at[i * 3 + 2]);
        }
        return corners;
    }
}
