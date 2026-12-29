package org.aetherstudio.health;

import android.app.Activity;
import android.app.DatePickerDialog;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Bundle;
import android.os.Process;
import android.view.View;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.time.format.FormatStyle;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.EnumMap;
import java.util.EnumSet;
import java.util.List;

/** Export only after an explicit foreground request, preview and system save dialog. */
public final class MainActivity extends Activity implements HealthReader.Result {
    private static final int PERMISSIONS = 10;
    private static final int SAVE_WORKOUT = 11;
    private static final int SAVE_RECOVERY = 12;
    private static final DateTimeFormatter DATE = DateTimeFormatter.ofLocalizedDate(FormatStyle.MEDIUM);
    private final EnumMap<HealthReader.Kind, CheckBox> boxes = new EnumMap<>(HealthReader.Kind.class);
    private Layout ui;
    private Button from, until, load, saveWorkout, saveRecovery;
    private TextView status, counts;
    private LinearLayout results;
    private LocalDate first, last;
    private HealthReader reader;
    private ExportData.Preview preview;
    private boolean foreground, awaitingConsent, readOnResume, writing;
    private int pendingDocument;

    @Override protected void onCreate(Bundle state) {
        Layout.prepare(this);
        super.onCreate(state);
        ui = new Layout(this, "Export to Aether");
        ui.description(ui.page, "Read selected Health Connect data on this phone. Preview first, "
            + "then save local CSVs for Aether Full.");
        last = LocalDate.now();
        first = last.minusDays(6);
        LinearLayout period = ui.card("Dates");
        LinearLayout dates = ui.row(period);
        from = ui.button(dates, "", false, view -> chooseDate(true));
        until = ui.button(dates, "", false, view -> chooseDate(false));
        datesChanged();
        ui.description(period, "Sessions use their start date in phone time. Health Connect usually "
            + "limits history to 30 days before the first permission grant.");

        LinearLayout data = ui.card("Data to include");
        for (HealthReader.Kind kind : HealthReader.Kind.values()) {
            CheckBox box = ui.checkbox(data, kind.label);
            boxes.put(kind, box);
            box.setOnCheckedChangeListener((v, enabled) -> reset(""));
        }
        ui.description(data, "Exercise type and elapsed minutes only. Sleep requires recorded sleeping "
            + "stages. Heart measurements are daily averages. No routes, notes or distance access.");

        load = ui.button(ui.page, "Check access and preview", true, view -> requestRead());
        status = ui.description(ui.page, "");
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        results = ui.card("Preview");
        counts = ui.label(results, "", 16, true);
        ui.description(results, "Up to 64 rows per file. CSV files are unencrypted. Select a local "
            + "folder such as Downloads. Cloud-backed folders may sync your data.");
        saveWorkout = ui.button(results, "Save workouts CSV", true, view -> chooseFile(SAVE_WORKOUT));
        saveRecovery = ui.button(results, "Save recovery CSV", true, view -> chooseFile(SAVE_RECOVERY));
        ui.button(results, "Clear preview", false, view -> reset("Preview cleared."));
        ui.button(ui.page, "Privacy & permissions", false, view ->
            startActivity(new Intent(this, PrivacyActivity.class)));
        reset("Select at least one type to preview.");
    }

    private void chooseDate(boolean starting) {
        LocalDate chosen = starting ? first : last;
        DatePickerDialog dialog = new DatePickerDialog(this, (picker, y, m, d) -> {
            LocalDate day = LocalDate.of(y, m + 1, d);
            if (starting) first = day;
            else last = day;
            datesChanged();
            reset("");
        }, chosen.getYear(), chosen.getMonthValue() - 1, chosen.getDayOfMonth());
        ZoneId zone = ZoneId.systemDefault();
        LocalDate today = LocalDate.now(zone);
        dialog.getDatePicker().setMaxDate(today.atStartOfDay(zone).toInstant().toEpochMilli());
        dialog.getDatePicker().setMinDate(today.minusDays(ExportData.MAX_DAYS - 1)
            .atStartOfDay(zone).toInstant().toEpochMilli());
        dialog.show();
    }

    private void datesChanged() {
        from.setText("From\n" + DATE.format(first));
        until.setText("Through\n" + DATE.format(last));
    }

    private EnumSet<HealthReader.Kind> selected() {
        EnumSet<HealthReader.Kind> selection = EnumSet.noneOf(HealthReader.Kind.class);
        for (HealthReader.Kind kind : boxes.keySet()) {
            if (boxes.get(kind).isChecked()) selection.add(kind);
        }
        return selection;
    }

    private List<String> missing() {
        List<String> permissions = new ArrayList<>();
        for (HealthReader.Kind kind : selected()) {
            if (checkSelfPermission(kind.permission) != PackageManager.PERMISSION_GRANTED) {
                permissions.add(kind.permission);
            }
        }
        return permissions;
    }

    private void updateControls() {
        boolean idle = !awaitingConsent && !readOnResume && reader == null && pendingDocument == 0 && !writing;
        from.setEnabled(idle);
        until.setEnabled(idle);
        for (CheckBox box : boxes.values()) box.setEnabled(idle);
        load.setEnabled(idle && !selected().isEmpty());
        load.setAlpha(load.isEnabled() ? 1f : 0.5f);
        saveWorkout.setEnabled(idle);
        saveRecovery.setEnabled(idle);
    }

    private void reset(String message) {
        if (reader != null) reader.cancel();
        reader = null;
        preview = null;
        counts.setText("");
        results.setVisibility(View.GONE);
        status.setText(message);
        updateControls();
    }

    private void requestRead() {
        reset("");
        if (selected().isEmpty()) return;
        if (first.isAfter(last)) {
            status.setText("Choose a start date on or before the last date.");
            return;
        }
        List<String> needed = missing();
        if (needed.isEmpty()) {
            beginRead();
            return;
        }
        awaitingConsent = true;
        updateControls();
        try {
            requestPermissions(needed.toArray(new String[0]), PERMISSIONS);
        } catch (RuntimeException unavailable) {
            awaitingConsent = false;
            reset(HealthReader.ACCESS_ERROR);
        }
    }

    @Override public void onRequestPermissionsResult(int code, String[] permissions, int[] grants) {
        super.onRequestPermissionsResult(code, permissions, grants);
        if (code != PERMISSIONS || !awaitingConsent) return;
        awaitingConsent = false;
        if (grants.length == 0 || !missing().isEmpty()) {
            reset("Some permissions are missing. Deselect those types or allow access in Health Connect.");
        } else if (foreground) {
            beginRead();
        } else {
            readOnResume = true;
        }
    }

    private void beginRead() {
        if (!foreground || selected().isEmpty() || !missing().isEmpty()) {
            reset(HealthReader.ACCESS_ERROR);
            return;
        }
        try {
            ExportData data = new ExportData(first, last, ZoneId.systemDefault(), Instant.now());
            reader = new HealthReader(this, selected(), data, this);
            status.setText("Reading selected data on this phone…");
            updateControls();
            reader.next();
        } catch (RuntimeException unavailable) {
            reset("Check the date range and that Health Connect is available on this phone.");
        }
    }

    @Override public void complete(ExportData.Preview value) {
        reader = null;
        if (!foreground || !missing().isEmpty()) {
            reset(HealthReader.ACCESS_ERROR);
            return;
        }
        String omissions = value.omitted > 0
            ? "\nOmitted " + value.omitted + " incomplete, unstaged or out-of-range items." : "";
        if (value.workoutCount == 0 && value.recoveryCount == 0) {
            reset("No usable readings in this range. Check your wearable's Health Connect sync." + omissions);
            return;
        }
        preview = value;
        String merged = value.mergedWorkouts > 0
            ? "\nDuplicate workout readings merged  ·  " + value.mergedWorkouts : "";
        counts.setText("Workout rows  ·  " + value.workoutCount + "\nRecovery days  ·  "
            + value.recoveryCount + merged + omissions);
        saveWorkout.setVisibility(value.workoutCount > 0 ? View.VISIBLE : View.GONE);
        saveRecovery.setVisibility(value.recoveryCount > 0 ? View.VISIBLE : View.GONE);
        results.setVisibility(View.VISIBLE);
        status.setText("Ready in memory. No file saved yet.");
        updateControls();
        ui.scroll.post(() -> ui.scroll.smoothScrollTo(0, results.getTop()));
    }

    @Override public void failed(String message) {
        reset(message);
    }

    private void chooseFile(int code) {
        if (preview == null || pendingDocument != 0 || writing) return;
        if (!missing().isEmpty()) {
            reset(HealthReader.ACCESS_ERROR);
            return;
        }
        String type = code == SAVE_WORKOUT ? "workouts" : "recovery";
        Intent picker = new Intent(Intent.ACTION_CREATE_DOCUMENT)
            .addCategory(Intent.CATEGORY_OPENABLE)
            .setType("text/csv")
            .putExtra(Intent.EXTRA_LOCAL_ONLY, true)
            .putExtra(Intent.EXTRA_TITLE, "aether-" + type + ".csv");
        pendingDocument = code;
        updateControls();
        try {
            startActivityForResult(picker, code);
        } catch (ActivityNotFoundException | SecurityException error) {
            pendingDocument = 0;
            status.setText("A system document picker is required.");
            updateControls();
        }
    }

    @Override protected void onActivityResult(int code, int resultCode, Intent intent) {
        super.onActivityResult(code, resultCode, intent);
        if (pendingDocument == 0 || code != pendingDocument || preview == null) return;
        pendingDocument = 0;
        updateControls();
        if (resultCode != RESULT_OK || intent == null) {
            status.setText("Save cancelled.");
            return;
        }
        if (!missing().isEmpty()) {
            reset(HealthReader.ACCESS_ERROR);
            return;
        }
        Uri destination = intent.getData();
        if (destination == null || !"content".equals(destination.getScheme())
            || checkUriPermission(destination, Process.myPid(), Process.myUid(),
                Intent.FLAG_GRANT_WRITE_URI_PERMISSION) != PackageManager.PERMISSION_GRANTED) {
            status.setText("Choose a writable local document.");
            return;
        }
        String content = code == SAVE_WORKOUT ? preview.workouts : preview.recovery;
        byte[] bytes = content.getBytes(StandardCharsets.UTF_8);
        writing = true;
        updateControls();
        new Thread(() -> writeDocument(destination, bytes), "aether-save").start();
    }

    private void writeDocument(Uri destination, byte[] bytes) {
        boolean success = false;
        try {
            try (OutputStream stream = getContentResolver().openOutputStream(destination, "wt")) {
                if (stream == null) throw new IOException();
                stream.write(bytes);
            }
            success = true;
        } catch (IOException | RuntimeException problem) {
            // Filenames, provider messages and health data are never logged.
        } finally {
            Arrays.fill(bytes, (byte) 0);
        }
        String message = success ? "File saved. Review it in Aether Full under Insights, then Sources."
            : "Could not finish saving. Check for an incomplete file and try a local folder.";
        runOnUiThread(() -> {
            if (isDestroyed()) return;
            writing = false;
            status.setText(message);
            updateControls();
        });
    }

    @Override protected void onResume() {
        super.onResume();
        foreground = true;
        if (readOnResume) {
            readOnResume = false;
            beginRead();
        } else if (preview != null && !missing().isEmpty()) {
            pendingDocument = 0;
            reset(HealthReader.ACCESS_ERROR);
        }
    }

    @Override protected void onPause() {
        foreground = false;
        if (reader != null) reset("Preview cancelled. Keep Aether Health in the foreground.");
        super.onPause();
    }

    @Override protected void onStop() {
        if (pendingDocument == 0 && preview != null) reset("Preview cleared.");
        super.onStop();
    }

    @Override protected void onDestroy() {
        if (reader != null) reader.cancel();
        reader = null;
        preview = null;
        super.onDestroy();
    }
}
