package dev.piclient;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.FloatBuffer;
import java.nio.IntBuffer;
import java.nio.file.Files;
import java.nio.file.Path;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.resources.Identifier;
import org.joml.Matrix3x2fStack;
import org.joml.Vector2f;
import org.lwjgl.opengl.GL33C;
import org.lwjgl.stb.STBImage;
import org.lwjgl.system.MemoryStack;
import org.lwjgl.system.MemoryUtil;

/** Draws boxes and pictures without the game, on whatever thread has an OpenGL context. All of it goes away with that context. */
final class GlPaper implements Loading.Paper {
    private static final int FLOATS = 8; // place, place in the picture, color
    private static final int MOST = 6 * 400;
    private static final String VERTEX = """
            #version 330 core
            layout(location = 0) in vec2 place;
            layout(location = 1) in vec2 uv;
            layout(location = 2) in vec4 color;
            uniform vec2 size;
            out vec2 at;
            out vec4 tint;
            void main() {
                gl_Position = vec4(place.x / size.x * 2.0 - 1.0, 1.0 - place.y / size.y * 2.0, 0.0, 1.0);
                at = uv;
                tint = color;
            }
            """;
    private static final String FRAGMENT = """
            #version 330 core
            in vec2 at;
            in vec4 tint;
            uniform sampler2D picture;
            out vec4 color;
            void main() {
                color = texture(picture, at) * tint;
            }
            """;

    private final Matrix3x2fStack pose = new Matrix3x2fStack(8);
    private final Vector2f corner = new Vector2f();
    private final FloatBuffer corners = MemoryUtil.memAllocFloat(MOST * FLOATS);
    private final int size;
    private final int white;
    private final int logo;
    private final int title;
    private final int font;
    private final int parts;
    private int bound;
    private int width;
    private int height;

    GlPaper() throws IOException {
        int program = GL33C.glCreateProgram();
        GL33C.glAttachShader(program, shader(GL33C.GL_VERTEX_SHADER, VERTEX));
        GL33C.glAttachShader(program, shader(GL33C.GL_FRAGMENT_SHADER, FRAGMENT));
        GL33C.glLinkProgram(program);
        if (GL33C.glGetProgrami(program, GL33C.GL_LINK_STATUS) == 0) {
            throw new IOException(GL33C.glGetProgramInfoLog(program));
        }
        GL33C.glUseProgram(program);
        size = GL33C.glGetUniformLocation(program, "size");
        GL33C.glBindVertexArray(GL33C.glGenVertexArrays());
        GL33C.glBindBuffer(GL33C.GL_ARRAY_BUFFER, GL33C.glGenBuffers());
        int[] sizes = {2, 2, 4};
        for (int i = 0, from = 0; i < sizes.length; from += sizes[i++]) {
            GL33C.glEnableVertexAttribArray(i);
            GL33C.glVertexAttribPointer(i, sizes[i], GL33C.GL_FLOAT, false, FLOATS * 4, from * 4L);
        }
        GL33C.glEnable(GL33C.GL_BLEND);
        GL33C.glBlendFunc(GL33C.GL_SRC_ALPHA, GL33C.GL_ONE_MINUS_SRC_ALPHA);
        try (MemoryStack stack = MemoryStack.stackPush()) {
            white = texture(stack.bytes((byte) -1, (byte) -1, (byte) -1, (byte) -1), 1, 1);
        }
        logo = load(Loading.LOGO);
        title = load(Loading.TITLE);
        font = load(Loading.FONT);
        parts = load(Loading.PARTS);
    }

    private static int shader(int type, String code) throws IOException {
        int shader = GL33C.glCreateShader(type);
        GL33C.glShaderSource(shader, code);
        GL33C.glCompileShader(shader);
        if (GL33C.glGetShaderi(shader, GL33C.GL_COMPILE_STATUS) == 0) {
            throw new IOException(GL33C.glGetShaderInfoLog(shader));
        }
        return shader;
    }

    private static int texture(ByteBuffer pixels, int w, int h) {
        int texture = GL33C.glGenTextures();
        GL33C.glBindTexture(GL33C.GL_TEXTURE_2D, texture);
        GL33C.glTexImage2D(GL33C.GL_TEXTURE_2D, 0, GL33C.GL_RGBA8, w, h, 0, GL33C.GL_RGBA, GL33C.GL_UNSIGNED_BYTE, pixels);
        GL33C.glGenerateMipmap(GL33C.GL_TEXTURE_2D);
        GL33C.glTexParameteri(GL33C.GL_TEXTURE_2D, GL33C.GL_TEXTURE_MIN_FILTER, GL33C.GL_LINEAR_MIPMAP_LINEAR);
        GL33C.glTexParameteri(GL33C.GL_TEXTURE_2D, GL33C.GL_TEXTURE_MAG_FILTER, GL33C.GL_LINEAR);
        GL33C.glTexParameteri(GL33C.GL_TEXTURE_2D, GL33C.GL_TEXTURE_WRAP_S, GL33C.GL_CLAMP_TO_EDGE);
        GL33C.glTexParameteri(GL33C.GL_TEXTURE_2D, GL33C.GL_TEXTURE_WRAP_T, GL33C.GL_CLAMP_TO_EDGE);
        return texture;
    }

    private static int load(Identifier name) throws IOException {
        Path path = FabricLoader.getInstance().getModContainer(Bloom.NAMESPACE).orElseThrow()
                .findPath("shaderpack/assets/" + name.getNamespace() + "/" + name.getPath()).orElseThrow(() -> new IOException(name + " is missing"));
        byte[] bytes = Files.readAllBytes(path);
        ByteBuffer file = MemoryUtil.memAlloc(bytes.length);
        try (MemoryStack stack = MemoryStack.stackPush()) {
            IntBuffer w = stack.mallocInt(1);
            IntBuffer h = stack.mallocInt(1);
            ByteBuffer pixels = STBImage.stbi_load_from_memory(file.put(bytes).flip(), w, h, stack.mallocInt(1), 4);
            if (pixels == null) {
                throw new IOException(STBImage.stbi_failure_reason());
            }
            try {
                return texture(pixels, w.get(0), h.get(0));
            } finally {
                STBImage.stbi_image_free(pixels);
            }
        } finally {
            MemoryUtil.memFree(file);
        }
    }

    void begin(int width, int height) {
        this.width = Math.max(1, width);
        this.height = Math.max(1, height);
        pose.clear();
        GL33C.glViewport(0, 0, this.width, this.height);
        GL33C.glUniform2f(size, this.width, this.height);
        GL33C.glClearColor((Loading.BACK >> 16 & 255) / 255f, (Loading.BACK >> 8 & 255) / 255f, (Loading.BACK & 255) / 255f, 1);
        GL33C.glClear(GL33C.GL_COLOR_BUFFER_BIT);
    }

    void end() {
        if (corners.position() > 0) {
            corners.flip();
            GL33C.glBindTexture(GL33C.GL_TEXTURE_2D, bound);
            GL33C.glBufferData(GL33C.GL_ARRAY_BUFFER, corners, GL33C.GL_STREAM_DRAW);
            GL33C.glDrawArrays(GL33C.GL_TRIANGLES, 0, corners.limit() / FLOATS);
            corners.clear();
        }
    }

    void free() {
        MemoryUtil.memFree(corners);
    }

    @Override
    public int width() {
        return width;
    }

    @Override
    public int height() {
        return height;
    }

    @Override
    public void push(float x, float y, float scale, float angle) {
        pose.pushMatrix().translate(x, y).rotate(angle).scale(scale, scale);
    }

    @Override
    public void pop() {
        pose.popMatrix();
    }

    @Override
    public void fill(int x1, int y1, int x2, int y2, int color) {
        box(white, x1, y1, x2, y2, 0, 0, 1, 1, color);
    }

    @Override
    public void picture(Identifier texture, int x, int y, int w, int h) {
        box(texture.equals(Loading.LOGO) ? logo : title, x, y, x + w, y + h, 0, 0, 1, 1, -1);
    }

    @Override
    public void quad(int u, int v, int w, int h, double x, double y, double ux, double uy, double vx, double vy, int color) {
        room(parts);
        float u1 = u / (float) LoadingArt.WIDE;
        float v1 = v / (float) LoadingArt.HIGH;
        float u2 = (u + w) / (float) LoadingArt.WIDE;
        float v2 = (v + h) / (float) LoadingArt.HIGH;
        corner((float) x, (float) y, u1, v1, color);
        corner((float) (x + vx), (float) (y + vy), u1, v2, color);
        corner((float) (x + ux + vx), (float) (y + uy + vy), u2, v2, color);
        corner((float) x, (float) y, u1, v1, color);
        corner((float) (x + ux + vx), (float) (y + uy + vy), u2, v2, color);
        corner((float) (x + ux), (float) (y + uy), u2, v1, color);
    }

    void design() {
        Loading.design(this, width, height);
    }

    float wide(String text, float high) {
        return text.length() * high / 2;
    }

    void text(String text, float x, float y, float high, int color) {
        for (int i = 0; i < text.length(); i++) {
            int c = text.charAt(i);
            c = c < ' ' || c > '~' ? '?' - ' ' : c - ' ';
            if (c > 0) {
                box(font, x + i * high / 2, y, x + (i + 1) * high / 2, y + high, c % 16 / 16f, c / 16 / 6f, (c % 16 + 1) / 16f, (c / 16 + 1) / 6f, color);
            }
        }
    }

    private void room(int texture) {
        if (texture != bound || corners.remaining() < 6 * FLOATS) {
            end();
            bound = texture;
        }
    }

    private void box(int texture, float x1, float y1, float x2, float y2, float u1, float v1, float u2, float v2, int color) {
        room(texture);
        corner(x1, y1, u1, v1, color);
        corner(x1, y2, u1, v2, color);
        corner(x2, y2, u2, v2, color);
        corner(x1, y1, u1, v1, color);
        corner(x2, y2, u2, v2, color);
        corner(x2, y1, u2, v1, color);
    }

    private void corner(float x, float y, float u, float v, int color) {
        pose.transformPosition(corner.set(x, y));
        corners.put(corner.x).put(corner.y).put(u).put(v);
        corners.put((color >> 16 & 255) / 255f).put((color >> 8 & 255) / 255f).put((color & 255) / 255f).put((color >>> 24) / 255f);
    }
}
