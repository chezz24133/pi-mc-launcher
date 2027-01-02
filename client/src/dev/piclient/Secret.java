package dev.piclient;

import java.io.IOException;
import java.math.BigInteger;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.StandardOpenOption;
import java.nio.file.attribute.PosixFilePermissions;
import java.security.AlgorithmParameters;
import java.security.GeneralSecurityException;
import java.security.KeyFactory;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.MessageDigest;
import java.security.PrivateKey;
import java.security.PublicKey;
import java.security.SecureRandom;
import java.security.interfaces.ECPublicKey;
import java.security.spec.ECGenParameterSpec;
import java.security.spec.ECParameterSpec;
import java.security.spec.ECPoint;
import java.security.spec.ECPublicKeySpec;
import java.security.spec.PKCS8EncodedKeySpec;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Base64;
import java.util.Collection;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;
import javax.crypto.Cipher;
import javax.crypto.KeyAgreement;
import javax.crypto.Mac;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;

/** Locks messages and calls so that only the players in them can read them. The same as the launcher's secret.py, which explains it. */
final class Secret {
    static final SecureRandom RANDOM = new SecureRandom();
    static final int LOCKED = 16; // added to the kind of a packet in a call
    static final int MEDIA_HEAD = 9;
    private static final int POINT = 65;
    private static final byte[] ZERO = new byte[12];
    private static final String CURVE = "secp256r1";

    /** What goes to the server. The names are those of secret.py. */
    static final class Box {
        int v;
        String p;
        String e;
        String c;
        Map<String, String> k;
    }

    final String key;
    final String id;
    private final PrivateKey secret;

    private Secret(PrivateKey secret, String key) throws GeneralSecurityException {
        this.secret = secret;
        this.key = key;
        id = id(key);
    }

    static Secret make() throws GeneralSecurityException {
        KeyPair pair = pair();
        return new Secret(pair.getPrivate(), text(raw(pair.getPublic())));
    }

    /** The one in this file, which the launcher reads too. Made if there is none. */
    static Secret load(Path file) throws GeneralSecurityException, IOException {
        try {
            String[] lines = Files.readString(file).split("\\s+");
            PrivateKey secret = KeyFactory.getInstance("EC").generatePrivate(new PKCS8EncodedKeySpec(bytes(lines[0], 0)));
            Secret device = new Secret(secret, lines[1]);
            Secret test = make(); // the two lines belong together
            if (Arrays.equals(agree(secret, test.key), agree(test.secret, device.key))) {
                return device;
            }
        } catch (IOException | GeneralSecurityException | RuntimeException e) {
            // none yet, or a broken one
        }
        KeyPair pair = pair();
        Secret device = new Secret(pair.getPrivate(), text(raw(pair.getPublic())));
        Files.createDirectories(file.toAbsolutePath().getParent());
        Path temp = file.resolveSibling(file.getFileName() + ".tmp");
        Files.deleteIfExists(temp);
        try {
            Files.createFile(temp, PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rw-------")));
        } catch (UnsupportedOperationException e) {
            Files.createFile(temp); // Windows: the user's folder is only for the user
        }
        Files.writeString(temp, text(pair.getPrivate().getEncoded()) + "\n" + device.key + "\n", StandardOpenOption.WRITE);
        Files.move(temp, file, StandardCopyOption.REPLACE_EXISTING);
        return device;
    }

    private static KeyPair pair() throws GeneralSecurityException {
        KeyPairGenerator maker = KeyPairGenerator.getInstance("EC");
        maker.initialize(new ECGenParameterSpec(CURVE), RANDOM);
        return maker.generateKeyPair();
    }

    static String text(byte[] data) {
        return Base64.getEncoder().encodeToString(data);
    }

    static byte[] bytes(String text, int size) throws GeneralSecurityException {
        try {
            byte[] data = Base64.getDecoder().decode(text);
            if (size == 0 || data.length == size) {
                return data;
            }
        } catch (IllegalArgumentException | NullPointerException e) {
            // below
        }
        throw new GeneralSecurityException("Not what it should be");
    }

    private static byte[] raw(PublicKey key) {
        ECPoint point = ((ECPublicKey) key).getW();
        byte[] all = new byte[POINT];
        all[0] = 4;
        put(point.getAffineX(), all, 1);
        put(point.getAffineY(), all, 33);
        return all;
    }

    private static void put(BigInteger number, byte[] all, int at) {
        byte[] some = number.toByteArray();
        int size = Math.min(32, some.length);
        System.arraycopy(some, some.length - size, all, at + 32 - size, size);
    }

    private static PublicKey open(String key) throws GeneralSecurityException {
        byte[] all = bytes(key, POINT);
        if (all[0] != 4) {
            throw new GeneralSecurityException("Not a key");
        }
        AlgorithmParameters curve = AlgorithmParameters.getInstance("EC");
        curve.init(new ECGenParameterSpec(CURVE));
        ECParameterSpec about = curve.getParameterSpec(ECParameterSpec.class);
        BigInteger x = new BigInteger(1, Arrays.copyOfRange(all, 1, 33));
        BigInteger y = new BigInteger(1, Arrays.copyOfRange(all, 33, 65));
        BigInteger p = ((java.security.spec.ECFieldFp) about.getCurve().getField()).getP();
        BigInteger right = x.pow(3).add(about.getCurve().getA().multiply(x)).add(about.getCurve().getB()).mod(p);
        if (x.compareTo(p) >= 0 || y.compareTo(p) >= 0 || !y.multiply(y).mod(p).equals(right)) { // a point elsewhere could give the secret away
            throw new GeneralSecurityException("Not a key");
        }
        return KeyFactory.getInstance("EC").generatePublic(new ECPublicKeySpec(new ECPoint(x, y), about));
    }

    static boolean isKey(String key) {
        try {
            open(key);
            return true;
        } catch (GeneralSecurityException | RuntimeException e) {
            return false;
        }
    }

    private static byte[] hash(byte[]... parts) throws GeneralSecurityException {
        MessageDigest sha = MessageDigest.getInstance("SHA-256");
        for (byte[] part : parts) {
            sha.update(part);
        }
        return sha.digest();
    }

    static String id(String key) throws GeneralSecurityException {
        return HexFormat.of().formatHex(hash(bytes(key, POINT)), 0, 8);
    }

    private static byte[] agree(PrivateKey mine, String theirs) throws GeneralSecurityException {
        KeyAgreement both = KeyAgreement.getInstance("ECDH");
        both.init(mine);
        both.doPhase(open(theirs), true);
        return both.generateSecret();
    }

    private static byte[] mac(byte[] key, byte[]... parts) throws GeneralSecurityException {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(key, "HmacSHA256"));
        for (byte[] part : parts) {
            mac.update(part);
        }
        return mac.doFinal();
    }

    private static byte[] wrapKey(byte[] point, byte[] one, byte[] two, String sender, String receiver) throws GeneralSecurityException {
        return mac(mac(point, one, two), utf8("pimc wrap 1|" + sender + "|" + receiver), new byte[] {1});
    }

    static byte[] utf8(String text) {
        return text.getBytes(StandardCharsets.UTF_8);
    }

    static byte[] gcm(boolean lock, byte[] key, byte[] nonce, byte[] data, int from, int size, byte[] about) throws GeneralSecurityException {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(lock ? Cipher.ENCRYPT_MODE : Cipher.DECRYPT_MODE, new SecretKeySpec(key, "AES"), new GCMParameterSpec(128, nonce));
        cipher.updateAAD(about);
        return cipher.doFinal(data, from, size);
    }

    private static byte[] gcm(boolean lock, byte[] key, byte[] data, byte[] about) throws GeneralSecurityException {
        return gcm(lock, key, ZERO, data, 0, data.length, about);
    }

    static byte[] random(int size) {
        byte[] data = new byte[size];
        RANDOM.nextBytes(data);
        return data;
    }

    Box lock(byte[] data, String about, Collection<String> devices) throws GeneralSecurityException {
        KeyPair fresh = pair();
        byte[] point = raw(fresh.getPublic());
        byte[] inner = random(32);
        byte[] inside = gcm(true, inner, data, utf8(about));
        byte[] seal = hash(utf8(about + "|"), inside);
        Box box = new Box();
        box.v = 1;
        box.p = key;
        box.e = text(point);
        box.c = text(inside);
        box.k = new LinkedHashMap<>();
        for (String device : new LinkedHashSet<>(devices)) {
            byte[] wrap = wrapKey(point, agree(fresh.getPrivate(), device), agree(secret, device), key, device);
            box.k.put(id(device), text(gcm(true, wrap, inner, seal)));
        }
        return box;
    }

    /** Also proves that whoever has the private key of box.p made it. */
    byte[] unlock(Box box, String about) throws GeneralSecurityException {
        if (box == null || box.v != 1 || box.k == null || !box.k.containsKey(id)) {
            throw new GeneralSecurityException("Not for this device");
        }
        byte[] point = bytes(box.e, POINT);
        byte[] inside = bytes(box.c, 0);
        byte[] wrap = wrapKey(point, agree(secret, box.e), agree(secret, box.p), box.p, key);
        byte[] seal = hash(utf8(about + "|"), inside);
        return gcm(false, gcm(false, wrap, bytes(box.k.get(id), 48), seal), inside, utf8(about));
    }

    /** Two friends who see the same numbers use the real keys of each other. */
    static String code(String one, Collection<String> ones, String other, Collection<String> others) {
        try {
            String a = one + ":" + String.join(",", new TreeSet<>(ones));
            String b = other + ":" + String.join(",", new TreeSet<>(others));
            byte[] all = hash(utf8("pimc code 1|" + (one.compareTo(other) < 0 ? a + "|" + b : b + "|" + a)));
            List<String> parts = new ArrayList<>();
            for (int i = 0; i < 6; i++) {
                long number = ByteBuffer.wrap(all, i * 5, 4).getInt() & 0xFFFFFFFFL;
                parts.add(String.format(java.util.Locale.ROOT, "%05d", (number << 8 | all[i * 5 + 4] & 255) % 100000));
            }
            return String.join(" ", parts);
        } catch (GeneralSecurityException e) {
            return "";
        }
    }

    /** What one player sends in a call: a key, and how far it is. */
    static final class Stream {
        final int number;
        final byte[] key;
        private long count;

        Stream(int number, byte[] key) {
            this.number = number;
            this.key = key;
        }

        private byte[] about(int kind, String who) {
            return ByteBuffer.allocate(18).put((byte) kind).put((byte) number).put(HexFormat.of().parseHex(who)).array();
        }

        /** kind: of the packet, without LOCKED. */
        byte[] lock(String me, int kind, byte[] data) throws GeneralSecurityException {
            count++;
            byte[] nonce = ByteBuffer.allocate(12).putInt(0).putLong(count).array();
            byte[] inside = gcm(true, key, nonce, data, 0, data.length, about(kind + LOCKED, me));
            return ByteBuffer.allocate(1 + MEDIA_HEAD + inside.length).put((byte) (kind + LOCKED)).put((byte) number).putLong(count).put(inside).array();
        }

        /** packet: everything after its kind. Null if it is an old one again. */
        byte[] unlock(String who, int kind, byte[] packet) throws GeneralSecurityException {
            long now = ByteBuffer.wrap(packet, 1, 8).getLong();
            if (now <= count) {
                return null;
            }
            byte[] nonce = ByteBuffer.allocate(12).putInt(0).putLong(now).array();
            byte[] inside = gcm(false, key, nonce, packet, MEDIA_HEAD, packet.length - MEDIA_HEAD, about(kind, who));
            count = now;
            return inside;
        }
    }
}
