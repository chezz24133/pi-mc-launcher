package dev.piclient;

import com.mojang.blaze3d.ProjectionType;
import com.mojang.blaze3d.buffers.GpuBuffer;
import com.mojang.blaze3d.buffers.GpuBufferSlice;
import com.mojang.blaze3d.pipeline.BlendFunction;
import com.mojang.blaze3d.pipeline.RenderPipeline;
import com.mojang.blaze3d.pipeline.RenderTarget;
import com.mojang.blaze3d.platform.DepthTestFunction;
import com.mojang.blaze3d.shaders.UniformType;
import com.mojang.blaze3d.systems.CommandEncoder;
import com.mojang.blaze3d.systems.RenderPass;
import com.mojang.blaze3d.systems.RenderSystem;
import com.mojang.blaze3d.vertex.DefaultVertexFormat;
import com.mojang.blaze3d.vertex.VertexFormat;
import java.nio.ByteBuffer;
import java.util.ArrayList;
import java.util.List;
import java.util.OptionalDouble;
import java.util.OptionalInt;
import net.minecraft.client.Minecraft;
import net.minecraft.client.model.geom.builders.UVPair;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.renderer.CachedPerspectiveProjectionMatrixBuffer;
import net.minecraft.client.renderer.ItemBlockRenderTypes;
import net.minecraft.client.renderer.block.model.BakedQuad;
import net.minecraft.client.renderer.block.model.BlockModelPart;
import net.minecraft.client.renderer.chunk.ChunkSectionLayer;
import net.minecraft.client.renderer.texture.TextureAtlas;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.data.AtlasIds;
import net.minecraft.resources.Identifier;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import org.joml.Matrix4f;
import org.joml.Vector3f;
import org.joml.Vector3fc;
import org.joml.Vector4f;

/** Models of blocks, and drawing with the graphics chip, for {@link Scene}. This one is for 1.21.11. */
final class SceneGl {
    private static final Direction[] CULLS = {null, Direction.DOWN, Direction.UP, Direction.NORTH, Direction.SOUTH, Direction.WEST, Direction.EAST};

    private static GpuBuffer corners;
    private static int count;
    private static CachedPerspectiveProjectionMatrixBuffer projection;
    private static RenderPipeline pipeline;

    private SceneGl() {}

    // Blocks

    /** Changes when resource packs were loaded again. null: not there yet. */
    static Object models(Minecraft mc) {
        try {
            return mc.getModelManager().getBlockModelShaper().getBlockModel(Blocks.STONE.defaultBlockState());
        } catch (RuntimeException e) {
            return null;
        }
    }

    static void faces(BlockState state, RandomSource random, Mesh3d.Faces out) {
        List<BlockModelPart> parts = new ArrayList<>();
        Minecraft.getInstance().getModelManager().getBlockModelShaper().getBlockModel(state).collectParts(random, parts);
        boolean seeThrough = ItemBlockRenderTypes.getChunkRenderType(state) == ChunkSectionLayer.TRANSLUCENT;
        for (BlockModelPart part : parts) {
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
                    out.face(cull, quad.direction(), at, u, v, quad.tintIndex(), quad.lightEmission(), seeThrough);
                }
            }
        }
    }

    /** Grass and leaves without a biome. */
    static int tint(BlockState state, int index) {
        return Minecraft.getInstance().getBlockColors().getColor(state, null, null, index) & 0xFFFFFF;
    }

    /** The color it has at this place, or -1 for one without. */
    static int tint(BlockState state, ClientLevel level, BlockPos pos) {
        for (int index = 0; index < 2; index++) { // the stems of petals have the second one
            int color = Minecraft.getInstance().getBlockColors().getColor(state, level, pos, index);
            if ((color & 0xFFFFFF) != 0xFFFFFF) {
                return color & 0xFFFFFF;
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

    static void draw(Minecraft mc, Matrix4f view, float fov) throws ReflectiveOperationException {
        if (pipeline == null) {
            Identifier shader = Identifier.fromNamespaceAndPath(Bloom.NAMESPACE, "post/scene");
            projection = new CachedPerspectiveProjectionMatrixBuffer("pi client place", 0.1f, 1000);
            pipeline = RenderPipeline.builder()
                    .withLocation(Identifier.fromNamespaceAndPath(Bloom.NAMESPACE, "pipeline/scene"))
                    .withUniform("DynamicTransforms", UniformType.UNIFORM_BUFFER).withUniform("Projection", UniformType.UNIFORM_BUFFER)
                    .withVertexShader(shader).withFragmentShader(shader).withSampler("Sampler0")
                    .withBlend(BlendFunction.TRANSLUCENT).withDepthTestFunction(DepthTestFunction.LEQUAL_DEPTH_TEST).withDepthWrite(true).withCull(false)
                    .withVertexFormat(DefaultVertexFormat.POSITION_TEX_COLOR, VertexFormat.Mode.QUADS).build();
        }
        RenderTarget target = Compat.mainTarget(mc);
        RenderSystem.setProjectionMatrix(projection.getBuffer(target.width, target.height, fov), ProjectionType.PERSPECTIVE);
        GpuBufferSlice transforms = RenderSystem.getDynamicUniforms().writeTransform(view, new Vector4f(1, 1, 1, 1), new Vector3f(), new Matrix4f());
        RenderSystem.AutoStorageIndexBuffer indexes = RenderSystem.getSequentialBuffer(VertexFormat.Mode.QUADS);
        int most = count / 4 * 6;
        GpuBuffer index = indexes.getBuffer(most);
        TextureAtlas atlas = mc.getAtlasManager().getAtlasOrThrow(AtlasIds.BLOCKS);
        CommandEncoder encoder = RenderSystem.getDevice().createCommandEncoder();
        try (RenderPass p = encoder.createRenderPass(() -> "Pi Client place", target.getColorTextureView(), OptionalInt.empty(),
                target.getDepthTextureView(), OptionalDouble.of(1))) {
            p.setPipeline(pipeline);
            RenderSystem.bindDefaultUniforms(p);
            p.setVertexBuffer(0, corners);
            p.setIndexBuffer(index, indexes.type());
            p.setUniform("DynamicTransforms", transforms);
            p.bindTexture("Sampler0", atlas.getTextureView(), atlas.getSampler());
            p.drawIndexed(0, 0, most, 1);
        }
        encoder.clearDepthTexture(target.getDepthTexture(), 1); // for the menu on top
    }
}
