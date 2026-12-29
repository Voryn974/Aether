package org.aetherstudio.health;

import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;

/** Small, bounded export model. No source notes, identifiers, routes or free-form text. */
final class ExportData {
    static final int MAX_ROWS = 64;
    static final int MAX_DAYS = 370;
    private static final int MAX_STAGES = 60_000;
    private static final String WORKOUT_HEADER = "date,name,type,minutes,distance,distance_unit\r\n";
    private static final String RECOVERY_HEADER =
        "date,sleep_minutes,resting_hr_bpm,hrv_ms,energy,stress\r\n";

    // Generate CSV text from a closed vocabulary. No device-supplied strings are exported.
    enum Activity {
        RUN("Run", "cardio"), WALK("Walk", "cardio"), CYCLE("Cycle", "cardio"),
        SWIM("Swim", "cardio"), ROW("Row", "cardio"), HIKE("Hike", "cardio"),
        WHEELCHAIR("Wheelchair workout", "cardio"), CARDIO("Cardio", "cardio"),
        LIFT("Weightlifting", "strength"), STRENGTH("Strength training", "strength"),
        STRETCH("Stretch", "mobility"), YOGA("Yoga", "mobility"), PILATES("Pilates", "mobility"),
        SPORT("Sport", "sport"), OTHER("Workout", "other");

        final String name;
        final String type;

        Activity(String name, String type) {
            this.name = name;
            this.type = type;
        }
    }

    static final class Preview {
        final String workouts;
        final String recovery;
        final int workoutCount;
        final int recoveryCount;
        final int omitted;
        final int mergedWorkouts;

        Preview(String workouts, String recovery, int workoutCount, int recoveryCount,
                int omitted, int mergedWorkouts) {
            this.workouts = workouts;
            this.recovery = recovery;
            this.workoutCount = workoutCount;
            this.recoveryCount = recoveryCount;
            this.omitted = omitted;
            this.mergedWorkouts = mergedWorkouts;
        }
    }

    // Keep precise times and the original exercise type in memory only. Two different
    // Health Connect types can share a generic label such as "Sport".
    private record Workout(Instant from, Instant to, Activity activity, int exerciseType) {
        long minutes() {
            return Math.round(Duration.between(from, to).toMillis() / 60_000d);
        }
    }

    private static final class Day {
        final List<long[]> spans = new ArrayList<>();
        double heartSum;
        double variabilitySum;
        int heartCount;
        int variabilityCount;

        // Overlapping recorded sleeping stages, for example from two devices,
        // count once. Gaps, awake stages and time in bed are not assumed asleep.
        int sleepMinutes() {
            spans.sort(Comparator.comparingLong(span -> span[0]));
            long total = 0;
            long through = Long.MIN_VALUE;
            for (long[] span : spans) {
                total += Math.max(0, span[1] - Math.max(through, span[0]));
                through = Math.max(through, span[1]);
            }
            return (int) Math.round(total / 60_000d);
        }
    }

    final Instant start;
    final Instant end;
    private final ZoneId zone;
    private final Map<LocalDate, Day> days = new TreeMap<>();
    private final Set<Workout> sessions = new TreeSet<>(Comparator.comparing(Workout::from)
        .thenComparing(Workout::to).thenComparing(item -> item.activity().name)
        .thenComparingInt(Workout::exerciseType));
    private int mergedWorkouts;
    private int stages;
    private int omitted;

    ExportData(LocalDate first, LocalDate last, ZoneId zone, Instant now) {
        LocalDate today = now.atZone(zone).toLocalDate();
        if (first.isBefore(today.minusDays(MAX_DAYS - 1)) || first.isAfter(last) || last.isAfter(today)) {
            throw new IllegalArgumentException("Choose dates within the last 370 days, including today.");
        }
        this.zone = zone;
        start = first.atStartOfDay(zone).toInstant();
        end = last.equals(today) ? now : last.plusDays(1).atStartOfDay(zone).toInstant();
        if (!start.isBefore(end)) {
            throw new IllegalArgumentException("Choose an earlier start date.");
        }
    }

    private boolean within(Instant time) {
        return !time.isBefore(start) && time.isBefore(end);
    }

    private Day daily(Instant time) {
        return days.computeIfAbsent(time.atZone(zone).toLocalDate(), key -> new Day());
    }

    void workout(Instant from, Instant to, Activity activity) {
        workout(from, to, activity, -1);
    }

    void workout(Instant from, Instant to, Activity activity, int exerciseType) {
        if (!within(from) || to.isAfter(end) || !to.isAfter(from)) {
            omitted++;
            return;
        }
        Workout session = new Workout(from, to, activity, exerciseType);
        long minutes = session.minutes();
        if (minutes < 1 || minutes > 1440) {
            omitted++;
            return;
        }
        if (sessions.contains(session)) {
            mergedWorkouts++;
            return;
        }
        if (sessions.size() >= MAX_ROWS) {
            throw new IllegalArgumentException("Over 64 workouts. Choose a shorter date range.");
        }
        sessions.add(session);
    }

    private String workoutCsv() {
        StringBuilder csv = new StringBuilder(WORKOUT_HEADER);
        Map<String, Integer> occurrences = new HashMap<>();
        for (Workout session : sessions) {
            Activity activity = session.activity();
            String prefix = session.from().atZone(zone).toLocalDate() + "," + activity.name;
            int ordinal = occurrences.merge(prefix, 1, Integer::sum);
            csv.append(prefix);
            if (ordinal > 1) csv.append(' ').append(ordinal);
            csv.append(',').append(activity.type).append(',').append(session.minutes()).append(",0,km\r\n");
        }
        return csv.toString();
    }

    void restingHeart(Instant at, long bpm) {
        if (!within(at) || bpm < 1 || bpm > 300) {
            omitted++;
            return;
        }
        Day day = daily(at);
        day.heartSum += bpm;
        day.heartCount++;
    }

    void variability(Instant at, double milliseconds) {
        if (!within(at) || !Double.isFinite(milliseconds) || milliseconds <= 0 || milliseconds > 2000) {
            omitted++;
            return;
        }
        Day day = daily(at);
        day.variabilitySum += milliseconds;
        day.variabilityCount++;
    }

    void sleep(Instant sessionStart, Instant sessionEnd, List<Instant[]> sleeping) {
        if (!within(sessionStart) || sessionEnd.isAfter(end) || !sessionEnd.isAfter(sessionStart)
            || sleeping.isEmpty()) {
            omitted++;
            return;
        }
        for (Instant[] span : sleeping) {
            if (span[0].isBefore(sessionStart) || span[1].isAfter(sessionEnd)
                || !span[1].isAfter(span[0])) {
                omitted++;
                continue;
            }
            if (++stages > MAX_STAGES) {
                throw new IllegalArgumentException("Too many sleep stages. Choose fewer days.");
            }
            daily(sessionStart).spans.add(new long[]{span[0].toEpochMilli(), span[1].toEpochMilli()});
        }
    }

    private static String mean(double total, int count) {
        long rounded = count == 0 ? 0 : Math.round(total / count);
        return rounded > 0 ? Long.toString(rounded) : "";
    }

    Preview preview() {
        int count = 0;
        int skipped = omitted;
        StringBuilder recovery = new StringBuilder(RECOVERY_HEADER);
        for (Map.Entry<LocalDate, Day> entry : days.entrySet()) {
            Day day = entry.getValue();
            int minutes = day.sleepMinutes();
            if (minutes > 1440) {
                skipped++;
                minutes = 0;
            }
            String heart = mean(day.heartSum, day.heartCount);
            String hrv = mean(day.variabilitySum, day.variabilityCount);
            if (minutes == 0 && heart.isEmpty() && hrv.isEmpty()) continue;
            if (++count > MAX_ROWS) {
                throw new IllegalArgumentException("Over 64 recovery days. Choose a shorter date range.");
            }
            recovery.append(entry.getKey()).append(',').append(minutes > 0 ? String.valueOf(minutes) : "")
                .append(',').append(heart).append(',').append(hrv).append(",,\r\n");
        }
        return new Preview(workoutCsv(), recovery.toString(), sessions.size(), count, skipped,
                           mergedWorkouts);
    }
}
