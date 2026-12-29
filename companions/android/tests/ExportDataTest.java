package org.aetherstudio.health;

import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.List;

/** Synthetic fixtures only. Run from verify.py on a workstation. */
public final class ExportDataTest {
    private static final LocalDate DAY = LocalDate.of(2024, 3, 10);
    private static final Instant NOW = Instant.parse("2024-03-10T18:00:00Z");

    private static ExportData recent() {
        return new ExportData(DAY.minusDays(6), DAY, ZoneOffset.UTC, NOW);
    }

    private static void require(boolean result) {
        if (!result) throw new AssertionError("Unexpected export");
    }

    private static void rejects(Runnable attempt) {
        try {
            attempt.run();
        } catch (IllegalArgumentException expected) {
            return;
        }
        throw new AssertionError("Expected a rejected range or batch");
    }

    private static void repeatedWorkouts() {
        Instant morning = NOW.minusSeconds(8 * 3600);
        Instant evening = NOW.minusSeconds(1800);
        Instant run = morning.plusSeconds(3600);
        ExportData recent = recent();
        // Reverse the source order and repeat the same morning record.
        recent.workout(evening, NOW, ExportData.Activity.WALK, 1);
        recent.workout(morning, morning.plusSeconds(1800), ExportData.Activity.WALK, 1);
        recent.workout(run, run.plusSeconds(900), ExportData.Activity.RUN, 2);
        recent.workout(morning, morning.plusSeconds(1800), ExportData.Activity.WALK, 1);
        ExportData.Preview result = recent.preview();
        require(result.workoutCount == 3 && result.mergedWorkouts == 1 && result.omitted == 0);
        require(result.workouts.equals(
            "date,name,type,minutes,distance,distance_unit\r\n"
            + "2024-03-10,Walk,cardio,30,0,km\r\n"
            + "2024-03-10,Run,cardio,15,0,km\r\n"
            + "2024-03-10,Walk 2,cardio,30,0,km\r\n"));
        require(result.workouts.equals(recent.preview().workouts));

        // Equal rounded minutes or generic labels do not establish identical records.
        ExportData ties = recent();
        ties.workout(evening, NOW, ExportData.Activity.SPORT, 3);
        ties.workout(evening, NOW.minusMillis(1), ExportData.Activity.SPORT, 3);
        ties.workout(evening, NOW, ExportData.Activity.SPORT, 4);
        ties.workout(evening, NOW, ExportData.Activity.SPORT, 4);
        require(ties.preview().workoutCount == 3 && ties.preview().mergedWorkouts == 1);
        require(ties.preview().workouts.endsWith("2024-03-10,Sport 3,sport,30,0,km\r\n"));

        // Two UTC starts on March 10 fall on different local days in New York.
        ExportData local = new ExportData(DAY.minusDays(1), DAY, ZoneId.of("America/New_York"), NOW);
        Instant early = Instant.parse("2024-03-10T04:00:00Z");
        local.workout(morning, morning.plusSeconds(1800), ExportData.Activity.WALK);
        local.workout(early, early.plusSeconds(1800), ExportData.Activity.WALK);
        require(local.preview().workouts.endsWith(
            "2024-03-09,Walk,cardio,30,0,km\r\n2024-03-10,Walk,cardio,30,0,km\r\n"));
    }

    public static void main(String[] args) {
        repeatedWorkouts();
        rejects(() -> new ExportData(DAY, DAY.minusDays(1), ZoneOffset.UTC, NOW));
        rejects(() -> new ExportData(DAY.minusDays(370), DAY, ZoneOffset.UTC, NOW));
        rejects(() -> new ExportData(DAY, DAY.plusDays(1), ZoneOffset.UTC, NOW));
        ExportData window = new ExportData(DAY.minusDays(369), DAY, ZoneOffset.UTC, NOW);
        require(window.end.equals(NOW));
        require(window.preview().workoutCount == 0 && window.preview().recoveryCount == 0);

        ExportData run = recent();
        run.workout(NOW.minusSeconds(1800), NOW, ExportData.Activity.RUN);
        run.workout(NOW.minusSeconds(15), NOW, ExportData.Activity.WALK);
        run.workout(NOW, NOW.plusSeconds(900), ExportData.Activity.CYCLE);
        run.workout(run.start.minusSeconds(30), run.start.plusSeconds(100), ExportData.Activity.HIKE);
        require(run.preview().workoutCount == 1 && run.preview().omitted == 3);
        require(run.preview().workouts.equals(
            "date,name,type,minutes,distance,distance_unit\r\n2024-03-10,Run,cardio,30,0,km\r\n"));
        for (ExportData.Activity item : ExportData.Activity.values()) {
            require(item.name.matches("[A-Za-z][a-zA-Z ]*"));
            require(item.type.matches("strength|cardio|mobility|sport|other"));
        }

        // The overnight session crosses the spring daylight saving change.
        ExportData sleep = new ExportData(DAY.minusDays(1), DAY, ZoneId.of("America/New_York"), NOW);
        Instant from = Instant.parse("2024-03-10T04:00:00Z");
        Instant to = Instant.parse("2024-03-10T10:00:00Z");
        sleep.sleep(from, to, List.of(
            new Instant[]{from,from.plusSeconds(3600)},
            new Instant[]{from.plusSeconds(1800),from.plusSeconds(7200)},
            new Instant[]{from.plusSeconds(3 * 3600),to}));
        sleep.sleep(from, to, List.<Instant[]>of(new Instant[]{from,from.plusSeconds(3600)}));
        sleep.sleep(from, to, List.of());
        sleep.restingHeart(from, 62);
        sleep.restingHeart(from.plusSeconds(300), 63);
        sleep.variability(from, 42.4);
        sleep.variability(from.plusSeconds(300), 41.8);
        sleep.variability(NOW.minusSeconds(30), 39.1);
        sleep.variability(NOW.minusSeconds(30), Double.NaN);
        sleep.restingHeart(NOW.plusSeconds(300), 63);
        sleep.restingHeart(NOW.minusSeconds(60), 301);
        require(sleep.preview().recoveryCount == 2);
        require(sleep.preview().omitted == 4);
        require(sleep.preview().recovery.equals(
            "date,sleep_minutes,resting_hr_bpm,hrv_ms,energy,stress\r\n"
            + "2024-03-09,300,63,42,,\r\n2024-03-10,,,39,,\r\n"));

        for (int i=0; i<64; i++) {
            window.restingHeart(NOW.minusSeconds(1 + i * 86400L), 61);
            window.workout(NOW.minusSeconds(120 + i * 86400L), NOW.minusSeconds(i * 86400L),
                ExportData.Activity.OTHER);
        }
        require(window.preview().workoutCount == 64 && window.preview().recoveryCount == 64);
        window.workout(NOW.minusSeconds(120), NOW, ExportData.Activity.OTHER);
        require(window.preview().workoutCount == 64 && window.preview().mergedWorkouts == 1);
        rejects(() -> window.workout(from, to, ExportData.Activity.ROW));
        window.restingHeart(NOW.minusSeconds(1 + 64 * 86400L), 60);
        rejects(window::preview);
        System.out.println("Synthetic Health Connect export checks passed.");
    }
}
