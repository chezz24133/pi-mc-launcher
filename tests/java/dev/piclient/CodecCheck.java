package dev.piclient;

/** Run by test_codecs.py: what is packed for a call has to come out again. */
public final class CodecCheck {
    public static void main(String[] args) throws Exception {
        Adpcm coder = new Adpcm();
        double wrong = 0;
        double loud = 0;
        for (int packet = 0; packet < 50; packet++) {
            short[] in = new short[640];
            for (int i = 0; i < in.length; i++) {
                double t = (packet * 640 + i) / 16000.0;
                in[i] = (short) (6000 * Math.sin(2 * Math.PI * 440 * t) + 3000 * Math.sin(2 * Math.PI * 1300 * t));
            }
            byte[] data = coder.encode(in);
            check(data.length == 323, "size of a packet: " + data.length);
            short[] out = Adpcm.decode(data, 0);
            for (int i = 0; packet > 0 && i < in.length; i++) {
                wrong += Math.pow(in[i] - out[i], 2);
                loud += Math.pow(in[i], 2);
            }
        }
        double better = 10 * Math.log10(loud / wrong);
        check(better > 20, "sound is only " + better + " dB better than the noise");
        byte[] nonsense = new byte[323];
        java.util.Arrays.fill(nonsense, (byte) 0x7F);
        Adpcm.decode(nonsense, 0);

        Jpeg jpeg = new Jpeg();
        int[] colors = new int[Jpeg.WIDTH * Jpeg.HEIGHT];
        java.util.Arrays.fill(colors, 0xFF8020);
        int[] back = Jpeg.read(jpeg.write(colors, 9000), 0);
        for (int shift : new int[] {0, 8, 16}) {
            check(Math.abs((back[9000] >> shift & 255) - (colors[0] >> shift & 255)) < 8, "color: " + Integer.toHexString(back[9000]));
        }
        java.util.Random random = new java.util.Random(1);
        java.util.Arrays.setAll(colors, i -> random.nextInt(0x1000000));
        byte[] last = null;
        for (int i = 0; i < 12; i++) {
            last = jpeg.write(colors, 9000);
        }
        check(last.length < 60_000, "the worst picture is too big for the server: " + last.length);

        java.io.ByteArrayOutputStream big = new java.io.ByteArrayOutputStream();
        javax.imageio.ImageIO.write(new java.awt.image.BufferedImage(4000, 4000, java.awt.image.BufferedImage.TYPE_INT_RGB), "jpg", big);
        boolean refused = false;
        try {
            Jpeg.read(big.toByteArray(), 0);
        } catch (java.io.IOException e) {
            refused = true;
        }
        check(refused, "a picture of another size was unpacked");
        System.out.printf("ok, %.1f dB, worst picture %d bytes%n", better, last.length);
    }

    private static void check(boolean good, String what) {
        if (!good) {
            throw new AssertionError(what);
        }
    }
}
