# Aether Health for Android

This optional phone companion reads Health Connect data for **Aether Full → Insights → Sources**. You choose when to read, which rows to include and where to save. A single protected file can carry both workouts and recovery readings. Separate CSVs are also available. The app uses the Android 14 platform API directly and needs no server or account.

## Build the app

1. Use an Android 14 or newer phone with an up-to-date Health Connect service. A paired wearable must first sync through its own phone app and allow that app to write the desired measurements to Health Connect.
2. Install Android Studio Ladybug or newer, JDK 17 and the Android 14 SDK Platform (API 34). Install Android SDK Build Tools 34.0.0 through SDK Manager.
3. Open this **companions/android** folder as its own project. The build pins Android Gradle Plugin 8.7.3. Select a trusted local Gradle 8.9 installation in the Gradle settings. No binary wrapper is bundled. If needed, verify the [official Gradle distribution checksum](https://gradle.org/release-checksums/) before installing. The initial build can contact the official Android and Maven repositories for build tools.
4. Choose the unlocked paired phone as the Android Studio run target and run the **app** module. For a command-line development build, use `gradle :app:assembleDebug` from this directory with JDK 17 and the Android SDK configured. Keep the development signing key private.

This is a development project. A production release needs reviewed signing, current SDK targeting, a real-device permissions test and any applicable store health declarations. The app has no third-party runtime dependencies.

## Export a small range

1. Open **Aether Health** and choose a start and end date. Try the last week first.
2. Check the categories you want. **Check access and preview** requests just the selected read permissions that are missing. Deselect a denied category or change access under **Health Connect → App permissions**.
3. Review the counts, merged workouts and omissions. Open **Review workouts** or **Review recovery days** and clear the checkboxes beside rows to exclude. Both formats honor the same selection. Shorten the range if either table would exceed 64 rows.
4. Choose **Save protected file** for one encrypted `.aetherhealth` file with all checked rows. Each table with no checked rows is omitted. To save a single readable table instead, choose **Save workouts CSV** or **Save recovery CSV**. Each CSV requires its own save.
5. Choose a local destination in Android’s document picker. The companion requests local storage and has no internet permission. A file provider, synced folder, backup tool or wearable app may still transfer data. CSVs contain unencrypted health information.

## Open a protected file

1. After saving, keep Aether Health open and tap **Show key**. On a trusted computer open **Aether Full 0.7 or later → Insights → Sources**. Move only the file. Keep the key out of filenames and separate from the file.
2. Type all 43 characters on the computer, including capitals, hyphens and underscores. Choose the order that fits your setup.

   - **Enter key first** if the file is still on the phone. Type the key and check it privately before leaving the phone app. Keep the desktop dialog open, move the file, select **Choose file** and start **Review transfer** within five minutes. If the phone clears a key you need, export again with a fresh file and key.
   - **Choose transfer** if the file is already on the computer. Choose the file, type the key and select **Review transfer**.

3. Review the proposed rows on the computer before adding them. If the phone still displays the key after import, choose **Clear key and finish**. For individual CSVs, use the matching desktop import type and **Clear preview** on the phone. Delete any unneeded files on both devices.

The key exists only in the companion’s memory and changes for every protected export. Leaving the app or rotating the phone after saving can clear it. If it is lost, create a new export. A rotation while the system picker is open normally preserves your selection. If a save is interrupted, check for an incomplete file before trying again. Changing the date or measure choices resets the preview. The app has no analytics, background service or Health Connect writes.

The Android platform encrypts the UTF-8 payload with ChaCha20-Poly1305 and a fresh 256-bit key. The payload includes the format version, an Android source marker and the selected CSV text, up to 64 KiB total. The filename and file size remain visible.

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

In a development checkout, run `python3 verify.py` with Python 3.11+ and a JDK 17+ installation. The checks cover the manifest, same-day workout numbering, duplicate merging, dates, time zones, sleep stages, averages, row exclusions, size limits, protected round trips, key clearing and modified files. To compile every Android Java class as well, add `--android-jar /path/to/Android/Sdk/platforms/android-34/android.jar`. Downloads omit these test files.

For a device check, start with an empty test profile. Deny a category, verify that the preview stops and retry with only permitted types. Use synthetic rows, exclude one in each table and compare both exported formats. Test canceling and rotating in the picker, losing permissions during save, and leaving the app with a key displayed. Verify that a second export has a fresh key. Check date boundaries and desktop import values before relying on the transfer.

[Health Connect setup](https://developer.android.com/health-and-fitness/health-connect/get-started) · [Android read limits](https://developer.android.com/health-and-fitness/health-connect/read-data)
