# Aether Health for iPhone

This optional source project lets you move Apple Health summaries from an iPhone to **Aether Full → Insights**. A paired Apple Watch can supply workouts, sleep and heart measurements through Apple Health. Other permitted devices, apps and manual entries can also contribute. The companion has no direct watch connection or automatic sync.

## Build and run

Use a Mac with Xcode 16 or newer, the iOS SDK, and an iPhone running iOS 17 or newer.

1. Open `AetherHealth.xcodeproj`. Select the **AetherHealth** app target, then **Signing & Capabilities**.
2. Choose your own development team and a unique bundle identifier. Automatic signing must provide an app ID and profile that support HealthKit. The target requests only the HealthKit entitlement. Leave clinical records and background delivery off.
3. Select your paired iPhone in the run destination menu. Follow Apple's device trust and Developer Mode instructions if prompted, then choose **Product → Run**.
4. Confirm that the readings you want appear in Apple Health. Watch data may take time to sync to the phone.

The Xcode project uses Apple's frameworks and bundled artwork. It has no package dependencies or build scripts. A simulator build can check compilation on a Mac without device signing.

```sh
xcodebuild -project AetherHealth.xcodeproj -scheme AetherHealth -configuration Debug -destination 'generic/platform=iOS Simulator' CODE_SIGNING_ALLOWED=NO build
```

## Review and transfer

1. Pick **From** and **Through**. Choose 1–31 inclusive days within the last 90. Select only the types you want. Recorded workout distance is optional. The app reads no health samples at launch.
2. Tap **Preview selected data**. Respond to Apple's read-permission sheet. Empty results can mean no data or no read permission. HealthKit does not distinguish those cases. Review or revoke access in Health under your profile's app permissions.
3. Review the counts, workout types and daily values. Turn off any rows you want to exclude. Save **Workouts** and **Recovery** separately using their CSV buttons.
4. Choose **On My iPhone** in Files for local storage. The CSV files contain readable personal data. Cloud-backed destinations may upload them. The companion has no networking code, analytics, account or storage of its own.
5. Move each file to your computer using a method you trust, such as an encrypted removable drive compatible with your devices. In Aether Full, open **Insights → Sources**. Choose the matching **Workouts** or **Recovery** file, review the proposed rows and confirm the import.
6. Use **Clear preview** after use. Aether Health also clears its preview when you change your selection or the app enters the background. Files already saved remain wherever you chose to put them. Keep them out of Git and delete unneeded copies according to your privacy needs.

The desktop skips matching completed workouts and existing recovery days. Re-exporting a day with additional recovery fields does not fill in the existing entry. Review it manually before combining data.

## File contents

Both exports are UTF-8 CSV with at most 64 data rows. Narrow the date range if there are too many sessions. HealthKit reads are bounded to 256 workouts and 10,000 samples per other type. The app reports excess data and requests a shorter range.

**Workouts** use the following header.

```text
date,name,type,minutes,distance,distance_unit
```

Only completed sessions wholly inside the chosen interval are included. Duration uses workout time rounded to the nearest minute. Available distance is optional and rounded to 0.001 km. Activity labels are generic. Additional same-day sessions of a type receive a number such as `Run 2`. Exact matching readings collapse to one. Review possible duplicates from multiple trackers. The file omits start times, custom titles, device and account identifiers, routes and notes.

**Recovery** uses the following header.

```text
date,sleep_minutes,resting_hr_bpm,hrv_ms,energy,stress
```

Days use the phone's current time zone. Sleep minutes are split at local midnight, including daylight saving transitions. The exporter unions overlapping sleep stages across authorized sources and subtracts explicit awake intervals once. It ignores time in bed without a sleep stage. This can differ from Health's overnight display. Resting heart rate and HRV (SDNN in milliseconds) are simple daily means of distinct timestamp and value pairs, rounded to whole numbers. Missing values stay blank. Energy and stress are self-reported fields in Aether Full and stay blank here.

Use the results as personal records. Aether does not diagnose conditions or recommend treatments.

## Tests and limits

From this folder, run the synthetic checks with Swift 6. They require only Foundation.

```sh
swiftc AetherHealth/ExportCore.swift Tests/ExportCoreChecks.swift -o /tmp/aether-export-checks
/tmp/aether-export-checks
```

The portable code was compiled and tested with Swift 6.1.3 on Linux. The tests cover file formats, measurement opt-outs, date and size limits, row selection, repeated workouts, duplicate and conflicting sleep intervals, and a daylight saving transition. The desktop importer accepted synthetic workout and recovery files generated by this Swift code, and their stored values were checked. The project and property lists were parsed and the Swift source was syntax-checked. The app still needs an Xcode build and a device test for HealthKit authorization, Apple Watch data availability and the Files picker. No real health records were used.
