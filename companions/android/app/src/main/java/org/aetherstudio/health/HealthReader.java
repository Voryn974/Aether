package org.aetherstudio.health;

import static android.health.connect.datatypes.ExerciseSessionType.*;
import static android.health.connect.datatypes.SleepSessionRecord.StageType.*;

import android.content.Context;
import android.content.pm.PackageManager;
import android.health.connect.HealthConnectException;
import android.health.connect.HealthConnectManager;
import android.health.connect.HealthPermissions;
import android.health.connect.ReadRecordsRequestUsingFilters;
import android.health.connect.ReadRecordsResponse;
import android.health.connect.TimeInstantRangeFilter;
import android.health.connect.datatypes.ExerciseSessionRecord;
import android.health.connect.datatypes.HeartRateVariabilityRmssdRecord;
import android.health.connect.datatypes.Record;
import android.health.connect.datatypes.RestingHeartRateRecord;
import android.health.connect.datatypes.SleepSessionRecord;
import android.os.OutcomeReceiver;

import java.time.Instant;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import java.util.function.Consumer;

/** A foreground-only read. One bounded page is in flight at a time. */
final class HealthReader {
    enum Kind {
        WORKOUT("Workouts", HealthPermissions.READ_EXERCISE),
        SLEEP("Sleep stages", HealthPermissions.READ_SLEEP),
        HEART("Resting heart rate", HealthPermissions.READ_RESTING_HEART_RATE),
        HRV("Heart rate variability", HealthPermissions.READ_HEART_RATE_VARIABILITY);

        final String label;
        final String permission;

        Kind(String label, String permission) {
            this.label = label;
            this.permission = permission;
        }
    }

    interface Result {
        void complete(ExportData.Preview preview);
        void failed(String message);
    }

    static final String ACCESS_ERROR =
        "Check Health Connect access for the selected types. For older records, try the last seven days.";
    private static final String TOO_MUCH =
        "This selection exceeds the preview limit. Choose fewer days for at most 64 rows per file.";
    private static final String UNAVAILABLE =
        "Could not read Health Connect. Check for a system update and try again in the foreground.";

    private final Context app;
    private final HealthConnectManager manager;
    private final ArrayDeque<Kind> queue;
    private final TimeInstantRangeFilter bounds;
    private final ExportData data;
    private Result result;

    HealthReader(Context context, Collection<Kind> types, ExportData data, Result result) {
        app = context.getApplicationContext();
        manager = app.getSystemService(HealthConnectManager.class);
        queue = new ArrayDeque<>(types);
        bounds = new TimeInstantRangeFilter.Builder().setStartTime(data.start).setEndTime(data.end).build();
        this.data = data;
        this.result = result;
    }

    void cancel() {
        result = null;
        queue.clear();
    }

    private void fail(String message) {
        Result listener = result;
        cancel();
        if (listener != null) listener.failed(message);
    }

    void next() {
        if (result == null) return;
        if (manager == null) {
            fail(UNAVAILABLE);
            return;
        }
        Kind kind = queue.pollFirst();
        if (kind == null) {
            try {
                ExportData.Preview preview = data.preview();
                Result listener = result;
                cancel();
                listener.complete(preview);
            } catch (IllegalArgumentException tooLarge) {
                fail(TOO_MUCH);
            }
            return;
        }
        switch (kind) {
            case WORKOUT -> page(kind, ExerciseSessionRecord.class, row -> {
                int type = row.getExerciseType();
                data.workout(row.getStartTime(), row.getEndTime(), classify(type), type);
            }, -1, 0);
            case SLEEP -> page(kind, SleepSessionRecord.class, this::sleep, -1, 0);
            case HEART -> page(kind, RestingHeartRateRecord.class, row ->
                data.restingHeart(row.getTime(), row.getBeatsPerMinute()), -1, 0);
            case HRV -> page(kind, HeartRateVariabilityRmssdRecord.class, row ->
                data.variability(row.getTime(), row.getHeartRateVariabilityMillis()), -1, 0);
        }
    }

    private <T extends Record> void page(
        Kind kind, Class<T> type, Consumer<T> collect, long token, int pages
    ) {
        if (result == null) return;
        if (pages >= 64) {
            fail(TOO_MUCH);
            return;
        }
        try {
            if (app.checkSelfPermission(kind.permission) != PackageManager.PERMISSION_GRANTED) {
                fail(ACCESS_ERROR);
                return;
            }
            ReadRecordsRequestUsingFilters.Builder<T> request =
                new ReadRecordsRequestUsingFilters.Builder<>(type).setTimeRangeFilter(bounds).setPageSize(250);
            if (token != -1) request.setPageToken(token);

            manager.readRecords(request.build(), app.getMainExecutor(),
                new OutcomeReceiver<ReadRecordsResponse<T>, HealthConnectException>() {
                    @Override public void onResult(ReadRecordsResponse<T> response) {
                        if (result == null) return;
                        try {
                            for (T record : response.getRecords()) collect.accept(record);
                            long following = response.getNextPageToken();
                            if (following == -1) next();
                            else page(kind, type, collect, following, pages + 1);
                        } catch (IllegalArgumentException tooLarge) {
                            fail(TOO_MUCH);
                        } catch (RuntimeException unavailable) {
                            fail(UNAVAILABLE);
                        }
                    }

                    @Override public void onError(HealthConnectException error) {
                        switch (error.getErrorCode()) {
                            case HealthConnectException.ERROR_SECURITY -> fail(ACCESS_ERROR);
                            case HealthConnectException.ERROR_RATE_LIMIT_EXCEEDED ->
                                fail("Health Connect has temporarily limited reads. Try again later.");
                            default -> fail(UNAVAILABLE);
                        }
                    }
                });
        } catch (SecurityException denied) {
            fail(ACCESS_ERROR);
        } catch (RuntimeException unavailable) {
            fail(UNAVAILABLE);
        }
    }

    private void sleep(SleepSessionRecord row) {
        List<Instant[]> spans = new ArrayList<>();
        for (SleepSessionRecord.Stage stage : row.getStages()) {
            switch (stage.getType()) {
                case STAGE_TYPE_SLEEPING, STAGE_TYPE_SLEEPING_LIGHT,
                     STAGE_TYPE_SLEEPING_DEEP, STAGE_TYPE_SLEEPING_REM ->
                    spans.add(new Instant[] {stage.getStartTime(), stage.getEndTime()});
            }
        }
        data.sleep(row.getStartTime(), row.getEndTime(), spans);
    }

    private static ExportData.Activity classify(int activity) {
        return switch (activity) {
            case EXERCISE_SESSION_TYPE_RUNNING, EXERCISE_SESSION_TYPE_RUNNING_TREADMILL ->
                ExportData.Activity.RUN;
            case EXERCISE_SESSION_TYPE_WALKING -> ExportData.Activity.WALK;
            case EXERCISE_SESSION_TYPE_BIKING, EXERCISE_SESSION_TYPE_BIKING_STATIONARY ->
                ExportData.Activity.CYCLE;
            case EXERCISE_SESSION_TYPE_ROWING, EXERCISE_SESSION_TYPE_ROWING_MACHINE ->
                ExportData.Activity.ROW;
            case EXERCISE_SESSION_TYPE_SWIMMING_OPEN_WATER, EXERCISE_SESSION_TYPE_SWIMMING_POOL ->
                ExportData.Activity.SWIM;
            case EXERCISE_SESSION_TYPE_HIKING -> ExportData.Activity.HIKE;
            case EXERCISE_SESSION_TYPE_WHEELCHAIR -> ExportData.Activity.WHEELCHAIR;
            case EXERCISE_SESSION_TYPE_YOGA -> ExportData.Activity.YOGA;
            case EXERCISE_SESSION_TYPE_PILATES -> ExportData.Activity.PILATES;
            case EXERCISE_SESSION_TYPE_STRETCHING -> ExportData.Activity.STRETCH;
            case EXERCISE_SESSION_TYPE_WEIGHTLIFTING -> ExportData.Activity.LIFT;
            case EXERCISE_SESSION_TYPE_STRENGTH_TRAINING, EXERCISE_SESSION_TYPE_CALISTHENICS ->
                ExportData.Activity.STRENGTH;
            case EXERCISE_SESSION_TYPE_HIGH_INTENSITY_INTERVAL_TRAINING, EXERCISE_SESSION_TYPE_DANCING,
                 EXERCISE_SESSION_TYPE_ELLIPTICAL, EXERCISE_SESSION_TYPE_STAIR_CLIMBING,
                 EXERCISE_SESSION_TYPE_STAIR_CLIMBING_MACHINE -> ExportData.Activity.CARDIO;
            case EXERCISE_SESSION_TYPE_BADMINTON, EXERCISE_SESSION_TYPE_BASEBALL,
                 EXERCISE_SESSION_TYPE_BASKETBALL, EXERCISE_SESSION_TYPE_BOXING,
                 EXERCISE_SESSION_TYPE_CRICKET, EXERCISE_SESSION_TYPE_FENCING,
                 EXERCISE_SESSION_TYPE_FOOTBALL_AMERICAN, EXERCISE_SESSION_TYPE_FOOTBALL_AUSTRALIAN,
                 EXERCISE_SESSION_TYPE_GOLF, EXERCISE_SESSION_TYPE_GYMNASTICS,
                 EXERCISE_SESSION_TYPE_HANDBALL, EXERCISE_SESSION_TYPE_ICE_HOCKEY,
                 EXERCISE_SESSION_TYPE_MARTIAL_ARTS, EXERCISE_SESSION_TYPE_ROCK_CLIMBING,
                 EXERCISE_SESSION_TYPE_RUGBY, EXERCISE_SESSION_TYPE_SKIING,
                 EXERCISE_SESSION_TYPE_SOCCER, EXERCISE_SESSION_TYPE_SOFTBALL,
                 EXERCISE_SESSION_TYPE_SQUASH, EXERCISE_SESSION_TYPE_TABLE_TENNIS,
                 EXERCISE_SESSION_TYPE_TENNIS, EXERCISE_SESSION_TYPE_VOLLEYBALL,
                 EXERCISE_SESSION_TYPE_WATER_POLO -> ExportData.Activity.SPORT;
            default -> ExportData.Activity.OTHER;
        };
    }
}
