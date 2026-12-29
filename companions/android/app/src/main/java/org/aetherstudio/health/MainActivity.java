package org.aetherstudio.health;

import android.app.Activity;
import android.app.DatePickerDialog;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Typeface;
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
import java.security.GeneralSecurityException;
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
    private static final int SAVE_PROTECTED = 13;
    private static final String SAVE_INTERRUPTED = "saveInterrupted";
    private static final String INTERRUPTED_MESSAGE =
        "Save interrupted or key cleared. Check for an incomplete file. Export again if you need a new key.";
    private static final DateTimeFormatter DATE = DateTimeFormatter.ofLocalizedDate(FormatStyle.MEDIUM);
    private final EnumMap<HealthReader.Kind, CheckBox> boxes = new EnumMap<>(HealthReader.Kind.class);
    private Layout ui;
    private Button from, until, load, saveWorkout, saveRecovery, saveProtected, clear, reveal;
    private TextView status, counts, keyText;
    private LinearLayout results, rowList, saved;
    private final List<CheckBox> choices = new ArrayList<>();
    private LocalDate first, last;
    private HealthReader reader;
    private Review review;
    private ProtectedExport transfer;
    private boolean foreground, awaitingConsent, readOnResume, writing, interrupted;
    private int pendingDocument;

    @Override protected void onCreate(Bundle state) {
        Layout.prepare(this);
        super.onCreate(state);
        ui = new Layout(this, "Export to Aether");
        ui.description(ui.page, "Read selected Health Connect data on this phone. Preview first, "
            + "then save a protected file or CSVs for Aether Full.");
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
        ui.description(results, "Review the rows below. Uncheck any to leave them out of both kinds of export.");
        rowList = new LinearLayout(this);
        rowList.setOrientation(LinearLayout.VERTICAL);
        results.addView(rowList);
        ui.description(results, "Save all selected rows in one encrypted .aetherhealth file. "
            + "Keep this screen open for your separate key. Use a local folder. Cloud folders can sync files.");
        saveProtected = ui.button(results, "Save protected file", true, view -> chooseFile(SAVE_PROTECTED));
        ui.description(results, "Separate CSV files are unencrypted.");
        saveWorkout = ui.button(results, "Save workouts CSV", false, view -> chooseFile(SAVE_WORKOUT));
        saveRecovery = ui.button(results, "Save recovery CSV", false, view -> chooseFile(SAVE_RECOVERY));
        clear = ui.button(results, "Clear preview", false, view -> reset("Preview cleared."));
        saved = ui.card("Protected file saved");
        ui.description(saved, "On your computer, open Aether Full 0.7 or later, then Insights and Sources. "
            + "Select Enter key first and check all 43 characters before leaving this screen. "
            + "Move only the file and start review within five minutes.");
        ui.description(saved, "Keep this key separate from the file. Clearing it or leaving the app "
            + "loses the key. If lost, export again.");
        keyText = ui.label(saved, "", 19, true);
        keyText.setTypeface(Typeface.MONOSPACE);
        keyText.setTextDirection(View.TEXT_DIRECTION_LTR);
        keyText.setSaveEnabled(false);
        reveal = ui.button(saved, "Show key", true, view -> toggleKey());
        ui.button(saved, "Clear key and finish", false, view -> reset("Key and preview cleared."));
        ui.button(ui.page, "Privacy & permissions", false, view ->
            startActivity(new Intent(this, PrivacyActivity.class)));
        reset(state != null && state.getBoolean(SAVE_INTERRUPTED)
            ? INTERRUPTED_MESSAGE : "Select at least one type to preview.");
        restorePicker();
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
        boolean idle = !awaitingConsent && !readOnResume && reader == null && pendingDocument == 0
            && !writing && transfer == null;
        from.setEnabled(idle);
        until.setEnabled(idle);
        for (CheckBox box : boxes.values()) box.setEnabled(idle);
        load.setEnabled(idle && !selected().isEmpty());
        load.setAlpha(load.isEnabled() ? 1f : 0.5f);
        for (CheckBox box : choices) box.setEnabled(idle);
        clear.setEnabled(idle);
        saveProtected.setEnabled(idle && review != null && !review.empty());
        saveProtected.setAlpha(saveProtected.isEnabled() ? 1f : 0.5f);
        saveWorkout.setEnabled(idle && review != null && review.workouts.count() > 0);
        saveRecovery.setEnabled(idle && review != null && review.recovery.count() > 0);
    }

    private void reset(String message) {
        if (reader != null) reader.cancel();
        reader = null;
        review = null;
        rowList.removeAllViews();
        choices.clear();
        clearKey();
        counts.setText("");
        results.setVisibility(View.GONE);
        status.setText(message);
        updateControls();
    }

    private void clearKey() {
        if (transfer != null) transfer.clear();
        transfer = null;
        hideKey();
        saved.setVisibility(View.GONE);
    }

    private void hideKey() {
        keyText.setText("");
        keyText.setVisibility(View.GONE);
        reveal.setText("Show key");
    }

    private void toggleKey() {
        if (transfer == null || !foreground) return;
        if (keyText.getVisibility() == View.VISIBLE) {
            hideKey();
            return;
        }
        keyText.setText(transfer.keyText());
        keyText.setVisibility(View.VISIBLE);
        reveal.setText("Hide key");
    }

    private void requestRead() {
        interrupted = false;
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
        if (value.workoutCount == 0 && value.recoveryCount == 0) {
            reset("No usable readings in this range. Check your wearable's Health Connect sync."
                + new Review(value).omissions);
            return;
        }
        showReview(new Review(value));
    }

    private void showReview(Review value) {
        review = value;
        rows(review.workouts, "workouts");
        rows(review.recovery, "recovery days");
        saveWorkout.setVisibility(review.workouts.size() > 0 ? View.VISIBLE : View.GONE);
        saveRecovery.setVisibility(review.recovery.size() > 0 ? View.VISIBLE : View.GONE);
        results.setVisibility(View.VISIBLE);
        status.setText("Ready in memory. No file saved yet.");
        recount();
        ui.scroll.post(() -> ui.scroll.smoothScrollTo(0, results.getTop()));
    }

    private void recount() {
        counts.setText("Selected workouts  ·  " + review.workouts.count() + " of " + review.workouts.size()
            + "\nSelected recovery days  ·  " + review.recovery.count() + " of " + review.recovery.size()
            + review.omissions);
        updateControls();
    }

    private void rows(Review.Table table, String name) {
        if (table.size() == 0) return;
        LinearLayout list = new LinearLayout(this);
        list.setOrientation(LinearLayout.VERTICAL);
        list.setVisibility(View.GONE);
        ui.button(rowList, "Review " + name, false, view -> {
            boolean expand = list.getVisibility() == View.GONE;
            list.setVisibility(expand ? View.VISIBLE : View.GONE);
            ((Button) view).setText((expand ? "Hide " : "Review ") + name);
        });
        rowList.addView(list);
        for (int i = 0; i < table.size(); i++) {
            int index = i;
            CheckBox check = ui.checkbox(list, table.label(i));
            check.setChecked(table.included(i));
            check.setOnCheckedChangeListener((box, enabled) -> {
                table.select(index, enabled);
                recount();
            });
            choices.add(check);
        }
    }

    @Override public void failed(String message) {
        reset(message);
    }

    private void chooseFile(int code) {
        if (review == null || review.empty() || pendingDocument != 0 || writing || transfer != null) return;
        if (!missing().isEmpty()) {
            reset(HealthReader.ACCESS_ERROR);
            return;
        }
        String type = code == SAVE_WORKOUT ? "workouts" : "recovery";
        Intent picker = new Intent(Intent.ACTION_CREATE_DOCUMENT)
            .addCategory(Intent.CATEGORY_OPENABLE)
            .setType(code == SAVE_PROTECTED ? "application/octet-stream" : "text/csv")
            .putExtra(Intent.EXTRA_LOCAL_ONLY, true)
            .putExtra(Intent.EXTRA_TITLE, code == SAVE_PROTECTED
                ? "Aether.aetherhealth" : "aether-" + type + ".csv");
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
        if (pendingDocument == 0 || code != pendingDocument || review == null) return;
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
        Review selected = review;
        writing = true;
        status.setText("Saving to the selected file…");
        updateControls();
        new Thread(() -> writeDocument(destination, code, selected), "aether-save").start();
    }

    private void writeDocument(Uri destination, int code, Review selected) {
        boolean success = false;
        ProtectedExport packet = null;
        byte[] bytes = null;
        try {
            if (code == SAVE_PROTECTED) {
                packet = ProtectedExport.seal(selected);
                bytes = packet.document;
            } else {
                Review.Table table = code == SAVE_WORKOUT ? selected.workouts : selected.recovery;
                bytes = table.csv().getBytes(StandardCharsets.UTF_8);
            }
            try (OutputStream stream = getContentResolver().openOutputStream(destination, "wt")) {
                if (stream == null) throw new IOException();
                stream.write(bytes);
            }
            success = true;
        } catch (IOException | GeneralSecurityException | RuntimeException problem) {
            // Filenames, provider messages and health data are never logged.
        } finally {
            if (bytes != null) Arrays.fill(bytes, (byte) 0);
            if (packet != null && !success) packet.clear();
        }
        ProtectedExport savedPacket = success ? packet : null;
        String message = success ? "File saved. Review it in Aether Full under Insights, then Sources."
            : "Could not finish saving. Check for an incomplete file and try a local folder.";
        runOnUiThread(() -> {
            writing = false;
            if (isDestroyed() || review != selected || !missing().isEmpty()) {
                if (savedPacket != null) savedPacket.clear();
                if (!isDestroyed()) reset("Save interrupted. Check the file and export again.");
                return;
            }
            if (savedPacket != null) {
                transfer = savedPacket;
                results.setVisibility(View.GONE);
                saved.setVisibility(View.VISIBLE);
                ui.scroll.post(() -> ui.scroll.smoothScrollTo(0, saved.getTop()));
            }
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
        } else if (review != null && !missing().isEmpty()) {
            pendingDocument = 0;
            reset(HealthReader.ACCESS_ERROR);
        }
    }

    @Override protected void onPause() {
        foreground = false;
        hideKey();
        if (reader != null) reset("Preview cancelled. Keep Aether Health in the foreground.");
        super.onPause();
    }

    @Override protected void onStop() {
        if (pendingDocument == 0 && review != null) {
            interrupted = writing || transfer != null;
            reset(interrupted ? INTERRUPTED_MESSAGE : "Preview cleared.");
        }
        super.onStop();
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        // A process restart, or rotation during a blocking provider write, loses
        // the in-memory key. Restore only an explanation, never a key or rows.
        if (pendingDocument != 0 || writing || transfer != null || interrupted) {
            state.putBoolean(SAVE_INTERRUPTED, true);
        }
    }

    @Override protected void onDestroy() {
        if (reader != null) reader.cancel();
        reader = null;
        review = null;
        clearKey();
        super.onDestroy();
    }

    /** Survive a rotation in the system picker without putting health data in saved state. */
    private static final class Picker {
        final int code;
        final LocalDate first, last;
        final EnumSet<HealthReader.Kind> types;
        Review review;

        Picker(MainActivity activity) {
            code = activity.pendingDocument;
            first = activity.first;
            last = activity.last;
            types = activity.selected();
            review = activity.review;
        }
    }

    @Override public Object onRetainNonConfigurationInstance() {
        return pendingDocument != 0 && review != null ? new Picker(this) : null;
    }

    private void restorePicker() {
        if (!(getLastNonConfigurationInstance() instanceof Picker state)) return;
        Review previous = state.review;
        state.review = null;
        first = state.first;
        last = state.last;
        datesChanged();
        for (HealthReader.Kind type : state.types) boxes.get(type).setChecked(true);
        if (previous == null || !missing().isEmpty()) {
            reset(HealthReader.ACCESS_ERROR);
            return;
        }
        pendingDocument = state.code;
        showReview(previous);
    }
}
