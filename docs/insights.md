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

For an overnight sleep entry choose the day you woke up. Under **Calculate sleep time**, enter when you fell asleep, when you woke up and any minutes awake in between. A wake time earlier on the clock is treated as the following morning. **Use duration** fills the sleep fields. Adjust them manually if the clocks changed or you crossed time zones. **Save check-in** stores only the duration from the sleep calculator.

One check-in is allowed per date. Select an existing check-in to edit or delete it. The panels show the selected day's readings and a 7-, 14- or 30-day history ending on that date. Dashes and gaps are missing data. Averages include only days with that specific reading. The graphs summarize recorded values without making health judgments. Different devices can calculate HRV differently. Compare readings from the same device and measurement method when possible.

**Recovery trends** compares the selected window with the previous window of the same length. Each average shows how many days contributed. A change appears only when each period has at least two readings for that measure. Sleep averages round to the nearest minute, other measures to one decimal. Energy and stress changes are in points. These comparisons describe your records without assessing medical risk or training readiness.

## Sources

**Apple Health & Health Connect** work through manual CSV transfers. Export a compatible file on the phone, transfer it privately to the computer and choose it under **Insights → Sources**. An arbitrary Apple Health XML archive, smartwatch backup or proprietary tracker export needs conversion to the columns below. Aether does not sign into a wearable account, monitor your device or continuously synchronize records.

1. Choose **Workouts** or **Recovery** and select **Choose CSV**. Each card also lets you copy its header.
2. Review each row. Uncheck entries to leave them out. Cancel to discard the preview.
3. Select **Import** to save the checked rows to the local planner in one batch. The corresponding view opens at the latest imported date. You can edit or remove records in Workouts or Recovery.

Keep the source file private. It may contain sensitive health information and stays on disk after import. The reader processes it locally. These views do not send entries to an AI provider. The planner stores the imported values on this device, protected by the operating system account. Use full-disk encryption and a private folder if you share your computer.

### File format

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

Only completed workouts are imported. The CSV does not supply sets, repetitions, weights or muscle groups. You can add those in Workouts. A completed entry is skipped if its day, name, activity type, minutes and distance match another entry. Matching ignores letter case and extra spaces. Distance is converted to kilometers and rounded to 0.01 km before comparison. Add a start time to each name to distinguish separate but similar workouts. A planned entry stays separate.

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

From a Full edition source checkout, run `python -m tests.insights_smoke` with the desktop dependencies installed. The test drives the real desktop renderer in a temporary profile. It exercises the annual map, leap day, keyboard navigation, unit conversion, check-in changes, CSV review, invalid files and duplicate handling. Optional `--capture PATH` saves test screenshots using synthetic examples.
