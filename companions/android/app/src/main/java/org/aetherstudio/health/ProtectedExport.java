package org.aetherstudio.health;

import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.util.Arrays;
import java.util.Base64;

import javax.crypto.Cipher;
import javax.crypto.NoSuchPaddingException;
import javax.crypto.spec.IvParameterSpec;
import javax.crypto.spec.SecretKeySpec;

/** Only document goes to the picker. The fresh key stays in memory on this phone. */
final class ProtectedExport {
    private static final byte[] CONTEXT = "Aether Health 1".getBytes(StandardCharsets.UTF_8);
    private static final SecureRandom RANDOM = new SecureRandom();
    final byte[] document;
    private byte[] key;

    private ProtectedExport(byte[] document, byte[] key) {
        this.document = document;
        this.key = key;
    }

    String keyText() {
        if (key == null) throw new IllegalStateException("Key cleared.");
        return Base64.getUrlEncoder().withoutPadding().encodeToString(key);
    }

    void clear() {
        if (key != null) Arrays.fill(key, (byte) 0);
        key = null;
    }

    private static void append(StringBuilder json, String field, Review.Table table) {
        if (table.count() == 0) return;
        String csv = table.csv();
        // The generator uses only these ASCII characters. CR and LF are the
        // only characters that require escaping within these JSON strings.
        if (csv.length() > 65_536 || !csv.matches("[a-zA-Z0-9_,. \\r\\n-]+")) {
            throw new IllegalArgumentException("Invalid health export.");
        }
        json.append(",\"").append(field).append("\":\"")
            .append(csv.replace("\r", "\\r").replace("\n", "\\n")).append('"');
    }

    private static byte[] payload(Review reviewed) {
        if (reviewed.empty()) throw new IllegalArgumentException("Select at least one row.");
        StringBuilder json = new StringBuilder("{\"format\":\"aether.health/1\",\"source\":\"android\"");
        append(json, "workouts", reviewed.workouts);
        append(json, "recovery", reviewed.recovery);
        byte[] data = json.append('}').toString().getBytes(StandardCharsets.UTF_8);
        if (data.length > 65_536) {
            Arrays.fill(data, (byte) 0);
            throw new IllegalArgumentException("Choose a smaller export.");
        }
        return data;
    }

    private static Cipher cipher() throws GeneralSecurityException {
        try {
            return Cipher.getInstance("ChaCha20/Poly1305/NoPadding");
        } catch (NoSuchAlgorithmException | NoSuchPaddingException unavailable) {
            // The same IETF construction is registered under this name on JDK 17.
            return Cipher.getInstance("ChaCha20-Poly1305");
        }
    }

    static ProtectedExport seal(Review reviewed) throws GeneralSecurityException {
        byte[] plaintext = payload(reviewed);
        byte[] key = new byte[32];
        try {
            byte[] nonce = new byte[12];
            RANDOM.nextBytes(key);
            RANDOM.nextBytes(nonce);
            Cipher cipher = cipher();
            cipher.init(Cipher.ENCRYPT_MODE, new SecretKeySpec(key, "ChaCha20"), new IvParameterSpec(nonce));
            cipher.updateAAD(CONTEXT);
            byte[] document = Arrays.copyOf(nonce, nonce.length + plaintext.length + 16);
            int size = cipher.doFinal(plaintext, 0, plaintext.length, document, nonce.length);
            if (size != plaintext.length + 16) throw new GeneralSecurityException();
            return new ProtectedExport(document, key);
        } catch (GeneralSecurityException | RuntimeException error) {
            Arrays.fill(key, (byte) 0);
            throw error;
        } finally {
            Arrays.fill(plaintext, (byte) 0);
        }
    }
}
