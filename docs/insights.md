# Activity, recovery and tracker imports

In Aether Full, open **Insights** from the left rail. Each view uses the same local calendar date as Workouts and Today. The charts use your saved entries. All three views work with external access off.

## Activity

Use the year arrows to change years. Only completed workout entries count. Each completed entry counts as one session, even if several exercises belong to the same trip to the gym. Active days count each calendar date once. Training time sums the minutes you logged. Distance adds reported kilometers and miles, using 1 mile = 1.609344 km. The small unit control beside Distance switches the summary and list between km and mi for this session. A dash means no distance was recorded.

- Hover over or focus a calendar square for its date, completed sessions and total time. The calendar starts on Monday. The colors distinguish no sessions, under 30 minutes, 30–59 minutes, 60–119 minutes and at least two hours.
- Use the arrow keys to move one day vertically or one week horizontally. Home and End jump to the first and last days. Press Enter or click to open that date in Workouts.
- Highlights show the day with the most minutes, the longest timed session and the longest run of consecutive active days within the selected year. Select a highlight to open that date.
- Select a month in **Hours by month** to filter the activity breakdown and workout list. Select it again or choose **All months** to restore the year. The top totals and calendar continue to cover the year.

## Recovery

Choose a date, then **Add check-in**. Record only what you know. Sleep is time asleep in hours and minutes. Resting heart rate uses beats per minute. Heart rate variability (HRV) uses milliseconds. Rate energy and stress independently from 1 (very low) to 5 (very high). Select a rating again to remove it. You can also add a note.

For a manual overnight sleep entry choose the day you woke up. If you also import sleep, check the previous day first. The Android companion assigns a session to the date it started. The iPhone companion splits sleep at local midnight. Under **Calculate sleep time**, enter when you fell asleep, when you woke up and any minutes awake in between. A wake time earlier on the clock is treated as the following morning. **Use duration** fills the sleep fields. Adjust them manually if the clocks changed or you crossed time zones. **Save check-in** stores only the duration from the sleep calculator.

One check-in is allowed per date. Select an existing check-in to edit or delete it. The panels show the selected day's readings and a 7-, 14- or 30-day history ending on that date. Dashes and gaps are missing data. Averages include only days with that specific reading. The graphs summarize recorded values without making health judgments. Different devices can calculate HRV differently. Compare readings from the same device and measurement method when possible.

**Recovery trends** compares the selected window with the previous window of the same length. Each average shows how many days contributed. A change appears only when each period has at least two readings for that measure. Sleep averages round to the nearest minute, other measures to one decimal. Energy and stress changes are in points. These comparisons describe your records without assessing medical risk or training readiness.

## Sources

Wearables can contribute data through Apple Health or Health Connect on your phone. Use the optional [iPhone](../companions/ios/README.md) or [Android](../companions/android/README.md) companion project to select records and save a file. Each phone app requires its own build. Aether has no direct watch pairing, account sign-in or continuous sync.

These imports run locally without an AI provider. Before importing, open the profile where you want to keep the records. Choose a [protected profile](profiles.md) for encrypted planner storage and backups. Standard saves planner data unencrypted on this computer. Use a private folder and avoid cloud-backed destinations. Importing leaves the source file on disk.

### Encrypted phone transfer

Use **Aether Full 0.7 or later**. Leaving the phone app clears its key. Do not put the key in a filename or send it with the file.

1. Check the selected rows on the phone and choose **Save protected file**. Use a local folder or a trusted removable drive. Keep Aether Health open and tap **Show key**. On the computer open **Insights → Sources**.
2. Choose the order that fits your transfer. Type all 43 characters exactly, including capitals, hyphens and underscores. Then select **Review transfer**. Aether clears the key field and opens a local preview. Nothing has been imported yet.

   - **Enter key first** if you need to switch apps on the phone. Type the key on the computer and use **Show key** to compare it privately before leaving the phone app. Keep the desktop dialog open. Move only the `.aetherhealth` file, choose **Choose file** and start review within five minutes of opening the dialog. If the key is lost or incorrect, export again and use the new file and key.
   - **Choose transfer** if you have already moved the file while keeping the phone app open, for example using a removable drive. Choose that file and type the key on the computer.

3. All rows start on **Skip**. Choose **Select new** to include unambiguous new rows. Use **Review matches** to compare phone values with numbered local records. **Clear choices** resets all selections.
4. Choose **Review selected**. Check the additions and updates, use **Back** for changes, then choose **Import** with the displayed count. Aether saves the selected rows together. If a match changed, reopen the file to compare again. You can edit saved entries in Workouts or Recovery.

The review lasts ten minutes. Closing it, leaving the page, clearing the session or locking the profile discards pending selections. Aether does not save the key. Anyone with both the key and file can reopen that export. If the phone still displays the key after import, tap **Clear key and finish**. Remove unneeded copies from both devices.

#### How to resolve matches

- **Workouts** compare the local date, activity type and name, ignoring case and extra spaces. A completed workout with matching minutes and distance rounded to 0.01 km is skipped. Choose **Complete plan** or **Update local** for the matching number, or **Add separately** for a distinct session. Updating marks the workout completed and replaces only positive minutes and distance from the phone. Notes, sets, reps and weights stay in place. If the sessions look identical, check Workouts before choosing. A completed session with the same date, minutes and distance but a different name or activity type is also shown for review, in case you edited it after an earlier transfer. If you changed both its name and activity type, it appears as new, so check Workouts before adding it. More than 12 matching sessions require manual review there.
- **Recovery** allows one check-in per date. Choose **Fill missing readings** to keep existing values, or **Use phone readings** to replace values supplied by the phone. A blank or zero leaves a local value unchanged. Your notes stay in place. Check adjacent dates for the same night before combining phone data with manual sleep records. Only choices that would change a reading are available.
- The reader skips repeated rows. Choose at most one incoming record for each local session or recovery day. A transfer can include 1–64 workouts and 1–64 recovery rows, or either section alone. The desktop reader accepts up to 64 KiB of contents (65,564 encrypted bytes) across at most 370 calendar days. Your phone may have a shorter export window.

### CSV transfer

Use separate unencrypted CSV files for compatible exports from other tools or the phone companions. Raw Apple Health XML, watch backups and proprietary tracker files need conversion to the columns below.

1. Choose **Workouts** or **Recovery** and select **Choose CSV**. Each card also lets you copy its header.
2. Review each row. Uncheck entries to leave them out. Cancel to discard the preview.
3. Select **Import** to save the checked rows to the local planner in one batch. The corresponding view opens at the latest imported date. You can edit or remove records in Workouts or Recovery.

### CSV file format

Use UTF-8, a comma separator, the exact six-column header in the stated order and one row per line. LF and CRLF line endings and an optional UTF-8 byte order mark are supported. Use double quotes around fields containing commas. Write a literal quotation mark as two quotation marks inside a quoted field. No embedded line breaks, extra columns or blank data rows. Include 1–64 data rows per file, up to 128 KiB total and 2,048 characters per line. Use today's local date or an earlier date in YYYY-MM-DD format. A file can span at most 370 calendar days. Split larger exports into several files.

#### Completed workouts

```csv
date,name,type,minutes,distance,distance_unit
```

| Column | Accepted values |
| --- | --- |
| date | Local workout date |
| name | 1–180 plain-text characters. Avoid angle brackets, control characters and names starting with =, +, - or @. |
| type | strength, cardio, mobility, sport or other |
| minutes | Whole minutes from 0 to 1440 |
| distance | Blank or a number from 0 to 10000, with a decimal point if needed |
| distance_unit | km or mi. Leave both distance fields blank when unavailable. |

Only completed workouts are imported. The CSV does not supply sets, repetitions, weights or muscle groups. You can add those in Workouts. A completed entry is skipped if its day, name, activity type, minutes and distance match another entry. Matching ignores letter case and extra spaces. Distance is converted to kilometers and rounded to 0.01 km before comparison. Add a start time to each name to distinguish separate but similar workouts. A completed entry that differs only in its name or activity type is listed as a possible match and starts unselected. If both changed, the row is treated as new. A planned entry stays separate.

#### Recovery check-ins

```csv
date,sleep_minutes,resting_hr_bpm,hrv_ms,energy,stress
```

| Column | Accepted values |
| --- | --- |
| date | Local check-in date |
| sleep_minutes | Whole minutes asleep, 1–1440 |
| resting_hr_bpm | Whole beats per minute, 1–300 |
| hrv_ms | Whole milliseconds, 1–2000 |
| energy | 1–5 |
| stress | 1–5 |

Leave missing values blank or set them to 0. At least one value must be present. These limits validate a file's format and carry no clinical meaning. For a date with multiple rows, the first one takes priority. An existing check-in always takes priority over a file. Review your existing check-in and edit it directly if needed.

### Project verification

In a Git checkout with desktop dependencies installed, run `python -m unittest tests.test_health_transfer`, `python -m tests.health_transfer_smoke` and `python -m tests.insights_smoke`. They use synthetic data and temporary profiles to check both import paths, duplicate handling, review expiry, record updates and activity navigation. Release downloads omit the test suite.
