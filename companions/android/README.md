# Aether Health for Android

This optional phone companion reads selected Health Connect data and prepares CSV files for **Aether Full → Insights → Sources**. It uses the Android 14 platform API directly. You choose when to read, what to include and where to save. No server, account or companion connection is required.

## Build the app

1. Use an Android 14 or newer phone with an up-to-date Health Connect service. A paired wearable must first sync through its own phone app and allow that app to write the desired measurements to Health Connect.
2. Install Android Studio Ladybug or newer, JDK 17 and the Android 14 SDK Platform (API 34). Install Android SDK Build Tools 34.0.0 through SDK Manager.
3. Open this **companions/android** folder as its own project. The build pins Android Gradle Plugin 8.7.3. Select a trusted local Gradle 8.9 installation in the Gradle settings. No binary wrapper is bundled. If needed, verify the [official Gradle distribution checksum](https://gradle.org/release-checksums/) before installing. The initial build can contact the official Android and Maven repositories for build tools.
4. Choose the unlocked paired phone as the Android Studio run target and run the **app** module. For a command-line development build, use `gradle :app:assembleDebug` from this directory with JDK 17 and the Android SDK configured. Keep the development signing key private.

This is a development project. A production release needs reviewed signing, current SDK targeting, a real-device permissions test and any applicable store health declarations. The app has no third-party runtime dependencies.

## Export a small range

1. Open **Aether Health** and choose a start and end date. Try the last week first.
2. Check the categories you want. **Check access and preview** requests just the selected read permissions that are missing. Deselect a denied category or change access under **Health Connect → App permissions**.
3. Review the row counts, merged workout readings and any omissions. If there would be more than 64 rows per file, shorten the date range. Aether waits for a shorter range to avoid partial exports.
4. Choose **Save workouts CSV** or **Save recovery CSV**. Select a local folder in Android's document picker. Each file requires its own save action. Use **Clear preview** when finished.
5. Transfer the CSV to a trusted computer, for example over USB. In Aether Full, choose **Insights → Sources**, select the matching import type and review the rows before adding them. Remove unneeded copies from both devices.

The companion passes a local-only preference to the picker. It has no internet permission, but a file provider, cloud-backed folder, backup tool or wearable app can still sync data. CSV files are unencrypted. Protect them like your health records. The phone app keeps its preview in memory, with no analytics, background service or Health Connect writes. Closing or rotating the activity can discard a preview. If a save is interrupted, check for an incomplete file.

## What is included

| Selection | Android read permission suffix | CSV contents |
| --- | --- | --- |
| Workouts | `READ_EXERCISE` | Phone-local start date, generic type and name, elapsed whole minutes |
| Sleep stages | `READ_SLEEP` | Total recorded sleeping minutes grouped by session start date |
| Resting heart rate | `READ_RESTING_HEART_RATE` | Daily mean in whole beats per minute |
| Heart rate variability | `READ_HEART_RATE_VARIABILITY` | Daily mean RMSSD in whole milliseconds |

- Dates use the phone's current time zone. The maximum selection is the most recent 370 days, including today. Health Connect generally limits reads to 30 days before the first permission grant and subsequent records. The app requests no additional history permission.
- Sessions must fit inside the selection and end by the time of preview. Include an overnight session's start and end days. Recorded sleeping stages are merged to avoid double-counting overlapping time for a given start date. Awake intervals, gaps and sessions without sleeping stages do not contribute to sleep time.
- The preview merges workouts only when their precise start, end and Health Connect exercise type match. This happens before the 64-row limit. A device that reports slightly different times can produce another row for the same workout. Review overlapping records before import. Workouts shorter than 30 seconds or longer than 1,440 rounded minutes are omitted.
- Workouts appear in start-time order. Repeated names on one local day get a number, so two 30-minute walks import as `Walk` and `Walk 2`. Numbering starts again each day for each name. If an earlier session arrives later through sync, numbers may change. Check the preview before importing an updated file.
- Heart measurements use a simple mean of available samples from permitted sources.
- Distance access is excluded. Workout exports use `0,km` to represent unrecorded distance. Energy, stress and missing recovery metrics remain blank. The companion never copies source titles, notes, timestamps, routes or device identifiers to CSV.
- Large selections stop at 16,000 records per type or 60,000 sleeping intervals. A rejected selection saves no partial file. These summaries are for personal tracking.

## Verify without health data

Run `python3 verify.py` with Python 3.11+ and a JDK 17+ installation. This checks the manifest and runs synthetic tests for same-day workout numbering, duplicate merging, dates, time zones, sleep stages, averages and CSV limits. To compile every Android Java class as well, add `--android-jar /path/to/Android/Sdk/platforms/android-34/android.jar`.

For a device check, start with an empty test profile. Deny a category, verify that the preview stops and retry with only permitted types. Test canceling the picker and confirm that leaving the app clears the preview. Use synthetic workouts and recovery samples to verify date boundaries and imported values before relying on the transfer.

[Health Connect setup](https://developer.android.com/health-and-fitness/health-connect/get-started) · [Android read limits](https://developer.android.com/health-and-fitness/health-connect/read-data)
