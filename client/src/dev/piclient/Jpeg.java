package dev.piclient;

import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import javax.imageio.IIOImage;
import javax.imageio.ImageIO;
import javax.imageio.ImageReader;
import javax.imageio.ImageWriteParam;
import javax.imageio.ImageWriter;
import javax.imageio.stream.MemoryCacheImageInputStream;
import javax.imageio.stream.MemoryCacheImageOutputStream;

/** The pictures of a call. All of them have this size. */
final class Jpeg {
    static final int WIDTH = 320;
    static final int HEIGHT = 180;
    private static final int GOOD_SIZE = 13_000; // bytes, so that ten in a second stay well below what the server passes on

    private final ImageWriter writer = ImageIO.getImageWritersByFormatName("jpeg").next();
    private float quality = 0.6f;

    /** Colors are 0xRRGGBB. Pictures with many details get a little rougher instead of bigger. */
    byte[] write(int[] colors) throws IOException {
        BufferedImage image = new BufferedImage(WIDTH, HEIGHT, BufferedImage.TYPE_INT_RGB);
        image.setRGB(0, 0, WIDTH, HEIGHT, colors, 0, WIDTH);
        ByteArrayOutputStream out = new ByteArrayOutputStream(GOOD_SIZE * 2);
        ImageWriteParam how = writer.getDefaultWriteParam();
        how.setCompressionMode(ImageWriteParam.MODE_EXPLICIT);
        how.setCompressionQuality(quality);
        try (MemoryCacheImageOutputStream stream = new MemoryCacheImageOutputStream(out)) {
            writer.setOutput(stream);
            writer.write(null, new IIOImage(image, null, null), how);
        }
        quality = Math.clamp(quality + (out.size() > GOOD_SIZE ? -0.07f : out.size() < GOOD_SIZE * 0.7 ? 0.03f : 0), 0.15f, 0.8f);
        return out.toByteArray();
    }

    /** The size is checked before anything is unpacked, since the picture comes from someone else. */
    static int[] read(byte[] data, int from) throws IOException {
        ImageReader reader = ImageIO.getImageReadersByFormatName("jpeg").next();
        try (MemoryCacheImageInputStream stream = new MemoryCacheImageInputStream(new ByteArrayInputStream(data, from, data.length - from))) {
            reader.setInput(stream, true, true);
            if (reader.getWidth(0) != WIDTH || reader.getHeight(0) != HEIGHT) {
                throw new IOException("Not a picture of a call");
            }
            return reader.read(0).getRGB(0, 0, WIDTH, HEIGHT, null, 0, WIDTH);
        } finally {
            reader.dispose();
        }
    }
}
