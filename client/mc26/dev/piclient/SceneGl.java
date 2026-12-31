package dev.piclient;

import com.mojang.blaze3d.ProjectionType;
import com.mojang.blaze3d.pipeline.RenderTarget;
import com.mojang.blaze3d.systems.RenderSystem;
import com.mojang.renderpearl.api.buffers.GpuBuffer;
import com.mojang.renderpearl.api.buffers.GpuBufferSlice;
import com.mojang.renderpearl.api.commands.CommandEncoder;
import com.mojang.renderpearl.api.commands.RenderPass;
import com.mojang.renderpearl.api.pipeline.BlendFunction;
import com.mojang.renderpearl.api.pipeline.ColorTargetState;
import com.mojang.renderpearl.api.pipeline.CompiledRenderPipeline;
import com.mojang.renderpearl.api.pipeline.DepthStencilState;
import com.mojang.renderpearl.api.pipeline.PrimitiveTopology;
import com.mojang.renderpearl.api.textures.GpuSampler;
import com.mojang.renderpearl.api.textures.GpuTextureView;
import java.lang.reflect.Array;
import java.lang.reflect.Method;
import java.nio.ByteBuffer;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.OptionalDouble;
import java.util.function.Supplier;
import net.minecraft.client.Minecraft;
import net.minecraft.client.color.block.BlockTintSource;
import net.minecraft.client.model.geom.builders.UVPair;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.renderer.BindGroupLayouts;
import net.minecraft.client.renderer.Projection;
import net.minecraft.client.renderer.ProjectionMatrixBuffer;
import net.minecraft.client.renderer.block.dispatch.BlockStateModelPart;
import net.minecraft.client.renderer.chunk.ChunkSectionLayer;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import net.minecraft.client.resources.model.geometry.BakedQuad;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.data.AtlasIds;
import net.minecraft.resources.Identifier;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import org.joml.Matrix4f;
import org.joml.Vector3fc;
import org.joml.Vector4f;

/**
 * Models of blocks, and drawing with the graphics chip, for {@link Scene}. This one is for 26.3 and 26.4. They keep the
 * classes for how something is drawn in other places, so those are looked up by name.
 */
final class SceneGl {
    private static final Direction[] CULLS = {null, Direction.DOWN, Direction.UP, Direction.NORTH, Direction.SOUTH, Direction.WEST, Direction.EAST};

    private static GpuBuffer corners;
    private static int count;
    private static Projection projection;
    private static ProjectionMatrixBuffer projectionBuffer;
    private static Object pipeline;
    private static Method compiled;
    private static Method pass;
    private static Method subpass; // only in 26.4
    private static Object layout; // the same

    private SceneGl() {}

    // Blocks

    /** Changes when resource packs were loaded again. null: not there yet. */
    static Object models(Minecraft mc) {
        try {
            return Compat.loading(mc) && corners == null && mc.getModelManager().getBlockStateModelSet() == null ? null
                    : mc.getModelManager().getBlockStateModelSet().get(Blocks.STONE.defaultBlockState());
        } catch (RuntimeException e) {
            return null;
        }
    }

    static void faces(BlockState state, RandomSource random, Mesh3d.Faces out) {
        List<BlockStateModelPart> parts = new ArrayList<>();
        Minecraft.getInstance().getModelManager().getBlockStateModelSet().get(state).collectParts(random, parts);
        for (BlockStateModelPart part : parts) {
            for (Direction cull : CULLS) {
                for (BakedQuad quad : part.getQuads(cull)) {
                    Vector3fc[] at = new Vector3fc[4];
                    float[] u = new float[4];
                    float[] v = new float[4];
                    for (int i = 0; i < 4; i++) {
                        at[i] = quad.position(i);
                        u[i] = UVPair.unpackU(quad.packedUV(i));
                        v[i] = UVPair.unpackV(quad.packedUV(i));
                    }
                    BakedQuad.MaterialInfo info = quad.materialInfo();
                    out.face(cull, quad.direction(), at, u, v, info.tintIndex(), info.lightEmission(), info.layer() == ChunkSectionLayer.TRANSLUCENT);
                }
            }
        }
    }

    /** Grass and leaves without a biome. */
    static int tint(BlockState state, int index) {
        BlockTintSource source = Minecraft.getInstance().getBlockColors().getTintSource(state, index);
        return source == null ? 0xFFFFFF : source.color(state) & 0xFFFFFF;
    }

    /** The color it has at this place, or -1 for one without. */
    static int tint(BlockState state, ClientLevel level, BlockPos pos) {
        for (int index = 0; index < 2; index++) { // the stems of petals have the second one
            BlockTintSource source = Minecraft.getInstance().getBlockColors().getTintSource(state, index);
            int color = source == null ? 0xFFFFFF : source.colorInWorld(state, level, pos) & 0xFFFFFF;
            if (color != 0xFFFFFF) {
                return color;
            }
        }
        return -1;
    }

    static float[] fluid(boolean water) {
        TextureAtlasSprite sprite = Minecraft.getInstance().getAtlasManager().getAtlasOrThrow(AtlasIds.BLOCKS)
                .getSprite(Identifier.withDefaultNamespace(water ? "block/water_still" : "block/lava_still"));
        return new float[] {sprite.getU0(), sprite.getV0(), sprite.getU1(), sprite.getV1()};
    }

    // Drawing

    static void upload(ByteBuffer bytes) {
        GpuBuffer old = corners;
        corners = RenderSystem.getDevice().createBuffer(() -> "Pi Client place", GpuBuffer.USAGE_VERTEX, bytes);
        count = bytes.remaining() / Mesh3d.CORNER;
        if (old != null) {
            old.close();
        }
    }

    private static Class<?> either(String a, String b) throws ClassNotFoundException {
        try {
            return Class.forName(a);
        } catch (ClassNotFoundException e) {
            return Class.forName(b);
        }
    }

    /** Calls the method with this name that takes these. */
    private static Object with(Object builder, String name, Object... values) throws ReflectiveOperationException {
        for (Method method : builder.getClass().getMethods()) {
            Class<?>[] takes = method.getParameterTypes();
            boolean fits = method.getName().equals(name) && takes.length == values.length;
            for (int i = 0; fits && i < takes.length; i++) {
                fits = takes[i].isInstance(values[i]) || takes[i] == int.class && values[i] instanceof Integer || takes[i] == boolean.class && values[i] instanceof Boolean;
            }
            if (fits) {
                return method.invoke(builder, values);
            }
        }
        throw new NoSuchMethodException(name);
    }

    private static void prepare() throws ReflectiveOperationException {
        Class<?> kind = either("com.mojang.renderpearl.api.pipeline.RenderPipeline", "com.mojang.blaze3d.pipeline.RenderPipeline");
        Class<?> snippet = Class.forName(kind.getName() + "$Snippet");
        Object builder = kind.getMethod("builder", snippet.arrayType()).invoke(null, Array.newInstance(snippet, 0));
        Identifier shader = Identifier.fromNamespaceAndPath(Bloom.NAMESPACE, "post/scene");
        Object format = Class.forName("com.mojang.blaze3d.vertex.DefaultVertexFormat").getField("POSITION_TEX_COLOR").get(null);
        builder = with(builder, "withLocation", Identifier.fromNamespaceAndPath(Bloom.NAMESPACE, "pipeline/scene"));
        builder = with(builder, "withBindGroupLayout", BindGroupLayouts.GLOBALS);
        builder = with(builder, "withBindGroupLayout", BindGroupLayouts.PROJECTION);
        builder = with(builder, "withBindGroupLayout", BindGroupLayouts.DYNAMIC_TRANSFORMS);
        builder = with(builder, "withBindGroupLayout", BindGroupLayouts.SAMPLER0);
        builder = with(builder, "withVertexShader", shader);
        builder = with(builder, "withFragmentShader", shader);
        builder = with(builder, "withVertexBinding", 0, format);
        builder = with(builder, "withPrimitiveTopology", PrimitiveTopology.QUADS);
        builder = with(builder, "withColorTargetState", new ColorTargetState(BlendFunction.TRANSLUCENT));
        builder = with(builder, "withDepthStencilState", DepthStencilState.DEFAULT);
        builder = with(builder, "withCull", false);
        Object made = with(builder, "build");
        for (Method method : RenderSystem.class.getMethods()) {
            if (method.getName().equals("getCompiledPipeline")) {
                compiled = method;
            }
        }
        for (Method method : CommandEncoder.class.getMethods()) {
            Class<?>[] takes = method.getParameterTypes();
            if (method.getName().equals("createRenderPass") && takes.length >= 5 && takes[takes.length - 1] == OptionalDouble.class && takes[takes.length - 2] == GpuTextureView.class
                    && takes[takes.length - 3] == Optional.class && takes[takes.length - 4] == GpuTextureView.class) {
                pass = method;
            }
        }
        if (compiled == null || pass == null) {
            throw new NoSuchMethodException("createRenderPass or getCompiledPipeline");
        }
        if (pass.getParameterCount() == 6) {
            layout = Class.forName("net.minecraft.client.renderer.RenderPassLayouts").getField("COLOR_DEPTH").get(null);
        }
        if (compiled.getParameterCount() == 2) {
            subpass = RenderPass.class.getMethod("activeSubpass");
        }
        projection = new Projection();
        projectionBuffer = new ProjectionMatrixBuffer("pi client place");
        pipeline = made;
    }

    private static Object part(Object texture, Class<?> kind) throws ReflectiveOperationException {
        for (Method method : texture.getClass().getMethods()) {
            if (method.getParameterCount() == 0 && method.getReturnType() == kind) {
                method.setAccessible(true);
                return method.invoke(texture);
            }
        }
        throw new NoSuchMethodException(kind.getSimpleName());
    }

    static void draw(Minecraft mc, Matrix4f view, float fov) throws ReflectiveOperationException {
        if (pipeline == null) {
            prepare();
        }
        RenderTarget target = Compat.mainTarget(mc);
        projection.setupPerspective(0.1f, 1000, fov, target.width, target.height);
        RenderSystem.setProjectionMatrix(projectionBuffer.getBuffer(projection), ProjectionType.PERSPECTIVE);
        GpuBufferSlice transforms = RenderSystem.getDynamicUniforms().writeTransform(view, new Vector4f(1, 1, 1, 1));
        RenderSystem.AutoStorageIndexBuffer indexes = RenderSystem.getSequentialBuffer(PrimitiveTopology.QUADS);
        int most = count / 4 * 6;
        GpuBuffer index = indexes.getBuffer(most);
        Object atlas = mc.getAtlasManager().getAtlasOrThrow(AtlasIds.BLOCKS);
        for (Method method : atlas.getClass().getMethods()) { // in 26.4 the atlas isn't a texture, it has one
            if (method.getName().equals("getTexture") && method.getReturnType().getSimpleName().equals("TextureResources")) {
                atlas = method.invoke(atlas);
                break;
            }
        }
        GpuTextureView picture = (GpuTextureView) part(atlas, GpuTextureView.class);
        GpuSampler sampler = (GpuSampler) part(atlas, GpuSampler.class);
        CommandEncoder encoder = RenderSystem.getDevice().createCommandEncoder();
        Supplier<String> name = () -> "Pi Client place";
        OptionalDouble farthest = OptionalDouble.of(RenderSystem.DEFAULT_DEPTH_CLEAR_VALUE);
        GpuTextureView color = target.getColorTextureView();
        GpuTextureView depth = target.getDepthTextureView();
        try (RenderPass p = (RenderPass) (layout == null ? pass.invoke(encoder, name, color, Optional.empty(), depth, farthest)
                : pass.invoke(encoder, name, layout, color, Optional.empty(), depth, farthest))) {
            p.setPipeline((CompiledRenderPipeline) (subpass == null ? compiled.invoke(null, pipeline) : compiled.invoke(null, pipeline, subpass.invoke(p))));
            RenderSystem.bindDefaultUniforms(p);
            p.setVertexBuffer(0, corners.slice());
            p.setIndexBuffer(index, indexes.type());
            p.setUniform("DynamicTransforms", transforms);
            p.setUniform("Sampler0", picture, sampler);
            p.drawIndexed(most, 1, 0, 0, 0);
        }
        encoder.clearDepthTexture(target.getDepthTexture(), RenderSystem.DEFAULT_DEPTH_CLEAR_VALUE); // for the menu on top
    }
}
