package org.aetherstudio.health;

import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneOffset;
import java.util.Arrays;
import java.util.Base64;

import javax.crypto.AEADBadTagException;
import javax.crypto.Cipher;
import javax.crypto.spec.IvParameterSpec;
import javax.crypto.spec.SecretKeySpec;

/** Synthetic selections, fresh keys and the standard JDK provider. */
public final class ProtectedExportTest {
    private static final String FORMAT = "{\"format\":\"aether.health/1\",\"source\":\"android\"";
    private static final String WORKOUTS = ",\"workouts\":\"date,name,type,minutes,distance,distance_unit"
        + "\\r\\n2024-07-01,Walk 2,cardio,15,0,km\\r\\n\"";
    private static final String RECOVERY = ",\"recovery\":\"date,sleep_minutes,resting_hr_bpm,hrv_ms,energy,stress"
        + "\\r\\n2024-07-02,,65,42,,\\r\\n\"";

    private static void require(boolean result) {
        if (!result) throw new AssertionError("Unexpected protected export");
    }

    private static String read(ProtectedExport export) throws GeneralSecurityException {
        require(export.keyText().matches("[a-zA-Z0-9_-]{43}"));
        byte[] key = Base64.getUrlDecoder().decode(export.keyText());
        require(key.length == 32);
        Cipher cipher = Cipher.getInstance("ChaCha20-Poly1305");
        cipher.init(Cipher.DECRYPT_MODE, new SecretKeySpec(key, "ChaCha20"),
            new IvParameterSpec(export.document, 0, 12));
        Arrays.fill(key, (byte) 0);
        cipher.updateAAD("Aether Health 1".getBytes(StandardCharsets.UTF_8));
        byte[] plain = cipher.doFinal(export.document, 12, export.document.length - 12);
        require(plain.length <= 65_536 && export.document.length == plain.length + 28);
        return new String(plain, StandardCharsets.UTF_8);
    }

    private static void rejected(Review reviewed) throws GeneralSecurityException {
        try {
            ProtectedExport.seal(reviewed);
            throw new AssertionError("Expected rejected export");
        } catch (IllegalArgumentException expected) {
            // No file or key created.
        }
    }

    public static void main(String[] args) throws GeneralSecurityException {
        Instant noon = Instant.parse("2024-07-02T12:00:00Z");
        LocalDate day = LocalDate.of(2024, 7, 2);
        ExportData data = new ExportData(day.minusDays(2), day, ZoneOffset.UTC, noon);
        Instant first = noon.minusSeconds(86_400);
        data.workout(first, first.plusSeconds(1800), ExportData.Activity.WALK);
        data.workout(first.plusSeconds(3600), first.plusSeconds(4500), ExportData.Activity.WALK);
        data.restingHeart(first, 80);
        data.restingHeart(noon.minusSeconds(300), 65);
        data.variability(noon.minusSeconds(300), 42);
        ExportData.Preview original = data.preview();
        Review reviewed = new Review(original);
        require(reviewed.workouts.csv().equals(original.workouts));
        require(reviewed.recovery.csv().equals(original.recovery));
        require(reviewed.workouts.label(1).contains("Walk 2") && reviewed.recovery.label(1).contains("42 ms"));
        reviewed.workouts.select(0, false);
        reviewed.recovery.select(0, false);
        require(reviewed.workouts.count() == 1 && reviewed.recovery.count() == 1);
        require(!reviewed.workouts.csv().contains("30,0,km") && !reviewed.recovery.csv().contains(",80,"));

        ProtectedExport one = ProtectedExport.seal(reviewed);
        ProtectedExport two = ProtectedExport.seal(reviewed);
        require(!one.keyText().equals(two.keyText()));
        require(!Arrays.equals(Arrays.copyOf(one.document, 12), Arrays.copyOf(two.document, 12)));
        require(read(one).equals(FORMAT + WORKOUTS + RECOVERY + "}"));
        require(read(one).equals(read(two)));
        one.document[one.document.length - 1] ^= 1;
        try {
            read(one);
            throw new AssertionError("Modified file accepted");
        } catch (AEADBadTagException expected) {
            // Never use a modified file.
        }
        one.clear();
        two.clear();
        try {
            one.keyText();
            throw new AssertionError("Cleared key remained available");
        } catch (IllegalStateException expected) {
            // The in-memory key was discarded.
        }

        reviewed.workouts.select(1, false);
        require(read(ProtectedExport.seal(reviewed)).equals(FORMAT + RECOVERY + "}"));
        reviewed.workouts.select(1, true);
        reviewed.recovery.select(1, false);
        require(read(ProtectedExport.seal(reviewed)).equals(FORMAT + WORKOUTS + "}"));
        reviewed.workouts.select(1, false);
        rejected(reviewed);

        ExportData max = new ExportData(day.minusDays(63), day, ZoneOffset.UTC, noon);
        for (int i = 0; i < 64; i++) {
            Instant start = noon.minusSeconds(i * 86_400L + 900);
            max.workout(start, start.plusSeconds(900), ExportData.Activity.WALK);
            max.restingHeart(start, 65);
        }
        require(read(ProtectedExport.seal(new Review(max.preview()))).contains("2024-07-02"));
        rejected(new Review(new ExportData.Preview("header\r\n" + "a".repeat(65_500) + "\r\n",
            "header\r\n", 1, 0, 0, 0)));
        rejected(new Review(new ExportData.Preview("header\r\nunsafe\"\r\n", "header\r\n", 1, 0, 0, 0)));
        System.out.println("Protected file, selection, key lifecycle and size checks passed.");
    }
}
