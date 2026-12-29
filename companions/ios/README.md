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
3. Review the counts, workout types and daily values. Turn off any rows you want to exclude. **Save protected file** combines the checked rows into one encrypted `.aetherhealth` file and omits any table with no selected rows. Alternatively, save **Workouts** and **Recovery** separately with their CSV buttons. Both formats honor the same row switches.
4. Choose **On My iPhone** in Files for local storage or a trusted removable drive for direct transfer. Connect the drive before saving. Cloud-backed destinations may sync files. CSVs contain unencrypted personal data. The companion has no networking code, analytics, account or app-managed data storage.
5. For a protected file, **stay in Aether Health and tap Show key**. On the computer open **Aether Full 0.7 or later → Insights → Sources**. Type all 43 characters exactly, including capitals, hyphens and underscores. Keep the key separate from the file and out of filenames.

   - Saved to **On My iPhone**? Choose **Enter key first** on the computer. Type and privately check the key before opening Files on the phone. Leaving Aether Health clears the phone key. Keep the desktop dialog open, transfer only the file, select **Choose file** and start **Review transfer** within five minutes. If the key was lost or mistyped, create a new export and use the new file and key.
   - Saved directly to a trusted drive? Connect it to the computer while Aether Health stays open. Select **Choose transfer**, choose the file, type the key and select **Review transfer**.

6. For a CSV, choose the matching **Workouts** or **Recovery** type. Review the proposed rows on the computer before adding them. If Aether Health is still open after import, use **Clear key and finish** or **Clear preview**. Files already saved remain wherever you chose to put them. Delete unneeded copies on both devices.

The key stays in memory and changes for every protected export. Changing date or measure selections resets the preview. The system picker can hold a pending export while you choose a location. Leaving the app after a save clears the key. If the key is lost, create a new export.

In Aether Full, a protected transfer lets you compare workouts and resolve existing recovery days. Choose **Fill missing readings** to keep your current values, or **Use phone readings** to update only the readings supplied by the phone. Notes stay in place. The separate CSV importer skips existing recovery days. Both flows skip matching completed workouts.

## File contents

Each selected table is UTF-8 CSV with at most 64 data rows. In a protected file, CryptoKit encrypts the selected CSV text, a format version and an iOS source marker with ChaCha20-Poly1305 and a fresh 256-bit key. The total plaintext limit is 64 KiB. The filename and file size remain visible.

Narrow the date range if there are too many sessions. HealthKit reads are bounded to 256 workouts and 10,000 samples per other type. The app reports excess data and requests a shorter range.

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

From this folder in a development checkout, run the synthetic checks with Swift 6. Downloads omit the tests. The portable checks require Foundation. On Apple platforms they also exercise CryptoKit.

```sh
swiftc AetherHealth/ExportCore.swift Tests/ExportCoreChecks.swift -o /tmp/aether-export-checks
/tmp/aether-export-checks
```

The portable checks ran with Swift 6.1.3 on Linux. They cover the protected payload, exact CSV text, selected rows, measurement opt-outs, date and size limits, repeated workouts, conflicting sleep intervals and a daylight saving transition. The CryptoKit tests check key freshness, authenticated round trips and modified files on Apple platforms.

Before relying on the transfer, build with Xcode, run the CryptoKit checks and test with synthetic records on an iPhone. Verify authorization and watch data availability. Exclude rows from each table, cancel the Files picker, retry and compare protected and CSV results on the desktop. Check that leaving the app after saving clears the key and that a fresh export has a new key.
