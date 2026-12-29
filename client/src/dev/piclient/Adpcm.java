package dev.piclient;

/** IMA ADPCM: four bits for each sample instead of sixteen. Each packet can be read on its own, so a lost one does no harm. */
final class Adpcm {
    private static final int[] STEPS = new int[89];
    private static final int[] MOVE = {-1, -1, -1, -1, 2, 4, 6, 8};
    static final int HEAD = 3;

    static {
        int[] table = {7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80, 88, 97, 107, 118,
            130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282,
            1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493,
            10442, 11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767};
        System.arraycopy(table, 0, STEPS, 0, STEPS.length);
    }

    private int value;
    private int index;

    /** The number of samples has to be even. The encoder goes on where the last packet ended. */
    byte[] encode(short[] samples) {
        byte[] out = new byte[HEAD + samples.length / 2];
        out[0] = (byte) (value >> 8);
        out[1] = (byte) value;
        out[2] = (byte) index;
        for (int i = 0; i < samples.length; i++) {
            int step = STEPS[index];
            int gap = samples[i] - value;
            int code = gap < 0 ? 8 : 0;
            gap = Math.abs(gap);
            for (int bit = 4, part = step; bit > 0; bit >>= 1, part >>= 1) {
                if (gap >= part) {
                    code |= bit;
                    gap -= part;
                }
            }
            follow(code);
            out[HEAD + i / 2] |= (byte) (i % 2 == 0 ? code << 4 : code);
        }
        return out;
    }

    static short[] decode(byte[] data, int from) {
        Adpcm state = new Adpcm();
        state.value = (short) (data[from] << 8 | data[from + 1] & 255);
        state.index = Math.clamp(data[from + 2], 0, 88); // it comes from someone else
        short[] out = new short[(data.length - from - HEAD) * 2];
        for (int i = 0; i < out.length; i++) {
            int pair = data[from + HEAD + i / 2];
            state.follow(i % 2 == 0 ? pair >> 4 & 15 : pair & 15);
            out[i] = (short) state.value;
        }
        return out;
    }

    private void follow(int code) {
        int step = STEPS[index];
        int change = step >> 3;
        change += (code & 4) != 0 ? step : 0;
        change += (code & 2) != 0 ? step >> 1 : 0;
        change += (code & 1) != 0 ? step >> 2 : 0;
        value = Math.clamp(value + ((code & 8) != 0 ? -change : change), Short.MIN_VALUE, Short.MAX_VALUE);
        index = Math.clamp(index + MOVE[code & 7], 0, 88);
    }
}
