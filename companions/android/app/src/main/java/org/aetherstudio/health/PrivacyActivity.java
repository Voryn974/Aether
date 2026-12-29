package org.aetherstudio.health;

import android.app.Activity;
import android.os.Bundle;
import android.widget.LinearLayout;

/** Also reachable from Health Connect's protected permission-usage action. */
public final class PrivacyActivity extends Activity {
    @Override protected void onCreate(Bundle saved) {
        Layout.prepare(this);
        super.onCreate(saved);
        Layout ui = new Layout(this, "Privacy & access");
        ui.description(ui.page, "Aether Health prepares a file you can import into Aether Full.");
        LinearLayout read = ui.card("What we read");
        ui.description(read, "Only the types you select are requested. Workouts use the activity type and "
            + "session length. Sleep counts recorded sleeping stages. Resting heart rate and heart rate "
            + "variability are averaged by day.");
        ui.description(read, "Both formats exclude routes, custom exercise titles, notes, precise timestamps, "
            + "record identifiers and device details. This app cannot write to Health Connect.");
        LinearLayout storage = ui.card("Where your data goes");
        ui.description(storage, "The app holds a preview in memory and saves only when you select a file. "
            + "It has no internet permission, accounts, advertising or analytics.");
        ui.description(storage, "Save a protected file to encrypt the selected rows. The separate key "
            + "is shown on this phone after saving. Clearing it or leaving the app loses that key.");
        ui.description(storage, "Separate CSVs are unencrypted. Choose local device storage. A file provider or "
            + "backup service may sync files. Delete copies you no longer need on both devices.");
        LinearLayout permission = ui.card("Your controls");
        ui.description(permission, "To revoke read access, open Health Connect in Android settings, "
            + "choose App permissions and select Aether Health. Revocation cannot delete files already saved.");
        ui.button(ui.page, "Back", true, view -> finish());
    }
}
