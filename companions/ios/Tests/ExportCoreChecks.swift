// Standalone checks use synthetic fixtures only. No Apple Health permissions.
import Foundation

#if canImport(CryptoKit)
  import CryptoKit
#endif

@main
struct ExportCoreChecks {
  static func require(_ value: Bool, _ description: String, line: Int = #line) {
    guard value else { fatalError("Check failed at line \(line) — \(description)") }
  }

  static func mustFail(_ expected: ExportError, _ test: () throws -> Void) throws {
    do {
      try test()
      fatalError("Expected \(expected)")
    } catch let e as ExportError where e == expected {}
  }

  static func date(_ text: String) -> Date {
    guard let value = ISO8601DateFormatter().date(from: text) else { fatalError(text) }
    return value
  }

  static func checkSelection(_ preview: Preview, exclusions: Exclusions) throws {
    let bytes = try exclusions.payload(for: preview)
    let fields = try JSONDecoder().decode([String: String].self, from: bytes)
    var expected = ["format": "aether.health/1", "source": "ios"]
    if exclusions.count(preview.workouts) > 0 {
      expected["workouts"] = String(
        decoding: try preview.workouts.csv(excluding: exclusions.workouts), as: UTF8.self)
    }
    if exclusions.count(preview.recovery) > 0 {
      expected["recovery"] = String(
        decoding: try preview.recovery.csv(excluding: exclusions.recovery), as: UTF8.self)
    }
    require(fields == expected && bytes.count <= 65_536, "exact protected table contents")
    #if canImport(CryptoKit)
      let first = try ProtectedExport(preview, excluding: exclusions)
      let second = try ProtectedExport(preview, excluding: exclusions)
      require(first.document.count == bytes.count + 28, "combined sizes")
      require(first.keyText.count == 43 && first.keyText != second.keyText, "fresh keys")
      require(first.document.prefix(12) != second.document.prefix(12), "fresh nonces")
      let encoded = first.keyText.replacingOccurrences(of: "-", with: "+")
        .replacingOccurrences(of: "_", with: "/")
      guard let decoded = Data(base64Encoded: encoded + "="), decoded.count == 32 else {
        fatalError("Invalid export key format")
      }
      let key = SymmetricKey(data: decoded)
      let context = Data("Aether Health 1".utf8)
      let packet = try ChaChaPoly.SealedBox(combined: first.document)
      let opened = try ChaChaPoly.open(packet, using: key, authenticating: context)
      let actual = try JSONDecoder().decode([String: String].self, from: opened)
      require(actual == expected, "protected file round trip")
      var changed = first.document
      changed[changed.count - 1] ^= 1
      let altered = try ChaChaPoly.SealedBox(combined: changed)
      require(
        (try? ChaChaPoly.open(altered, using: key, authenticating: context)) == nil,
        "modified file rejected")
    #endif
  }

  static func main() throws {
    var utc = Calendar(identifier: .gregorian)
    utc.timeZone = TimeZone(secondsFromGMT: 0)!
    let first = date("2026-02-18T00:00:00Z")
    let now = date("2026-02-19T12:00:00Z")
    var options = Options(now: now, calendar: utc)
    options.start = first
    options.types = Set(Measure.allCases)
    options.includeDistance = true
    let window = try DayWindow(options, now: now, calendar: utc)
    let at: (Double) -> Date = { first.addingTimeInterval(3600 * $0) }
    require(window.days.count == 2 && window.stop == now, "today stops at the preview time")

    let run = WorkoutReading(
      start: at(8), end: at(9), seconds: 1890, kilometers: 5.2222, activity: .run)
    var inputs = Samples()
    inputs.workouts = [
      WorkoutReading(start: at(17), end: at(18), seconds: 1200, kilometers: nil, activity: .run),
      run, run,
      WorkoutReading(start: at(35), end: at(38), seconds: 990, kilometers: nil, activity: .walk),
      WorkoutReading(start: at(40), end: at(41), seconds: 1000, kilometers: nil, activity: .run),
    ]
    inputs.pulse = [
      Reading(start: at(10), value: 60), Reading(start: at(10), value: 60),
      Reading(start: at(11), value: 64), Reading(start: at(25), value: 101),
    ]
    inputs.hrv = [
      Reading(start: at(15), value: 40.6), Reading(start: at(28), value: .infinity),
      Reading(start: at(31), value: 2001), Reading(start: at(-10), value: 123),
    ]
    inputs.sleep = [
      SleepReading(start: at(23), end: at(29), awake: false),
      SleepReading(start: at(23), end: at(29), awake: false),
      SleepReading(start: at(28), end: at(30), awake: false),
      SleepReading(start: at(23.5), end: at(24.5), awake: true),
      SleepReading(start: at(24), end: at(24.25), awake: true),
    ]
    let full = try Preview(options, window: window, samples: inputs)
    let sessions = String(decoding: try full.workouts.csv(), as: UTF8.self)
    let readings = String(decoding: try full.recovery.csv(), as: UTF8.self)
    require(
      sessions == """
        date,name,type,minutes,distance,distance_unit
        2026-02-18,Run,cardio,32,5.222,km
        2026-02-18,Run 2,cardio,20,,

        """, "exact workout columns, duplicate collapse, ordinal and rounding")
    require(
      readings == """
        date,sleep_minutes,resting_hr_bpm,hrv_ms,energy,stress
        2026-02-18,30,62,41,,
        2026-02-19,330,101,,,

        """, "overlap, awake subtraction, midnight split and missing values")
    require(full.notes.count == 2, "duplicate and invalid-sample warnings")
    let filtered = String(decoding: try full.workouts.csv(excluding: [0]), as: UTF8.self)
    require(!filtered.contains("5.222") && filtered.contains("Run 2"), "row deselection")
    try mustFail(.noRows) { _ = try full.workouts.csv(excluding: [0, 1]) }
    try checkSelection(full, exclusions: Exclusions(workouts: [0], recovery: [1]))
    try checkSelection(full, exclusions: Exclusions(workouts: [0, 1]))
    try checkSelection(full, exclusions: Exclusions(recovery: [0, 1]))
    try mustFail(.noRows) {
      _ = try Exclusions(workouts: [0, 1], recovery: [0, 1]).payload(for: full)
    }

    options.types = [.workouts]
    options.includeDistance = false
    let basic = try Preview(options, window: window, samples: inputs)
    try checkSelection(basic, exclusions: Exclusions())
    let basicData = String(decoding: try basic.workouts.csv(), as: UTF8.self)
    require(
      !basicData.contains("5.222") && basic.recovery.rows.isEmpty,
      "distance and recovery are opt-in")
    options.types = [.pulse]
    let pulse = try Preview(options, window: window, samples: inputs)
    try checkSelection(pulse, exclusions: Exclusions())
    require(pulse.workouts.rows.isEmpty, "workout opt-out")
    let pulseData = String(decoding: try pulse.recovery.csv(), as: UTF8.self)
    require(pulseData.contains("2026-02-18,,62,,,"), "only chosen measures")
    let empty = try Preview(options, window: window, samples: Samples())
    try mustFail(.noRows) { _ = try Exclusions().payload(for: empty) }
    require(empty.recovery.rows.isEmpty && !empty.notes.isEmpty, "no readable samples")
    options.types = []
    try mustFail(.missingChoice) { _ = try Preview(options, window: window, samples: inputs) }

    options.types = [.workouts]
    inputs.workouts = (0..<65).map { index in
      let start = first.addingTimeInterval(Double(index) * 120)
      return WorkoutReading(
        start: start, end: start.addingTimeInterval(60), seconds: 60,
        kilometers: nil, activity: .strength)
    }
    try mustFail(.tooManyWorkouts) { _ = try Preview(options, window: window, samples: inputs) }
    inputs.workouts.removeLast()
    let maximum = try Preview(options, window: window, samples: inputs)
    require(maximum.workouts.rows.count == 64, "64 workouts accepted")
    try checkSelection(maximum, exclusions: Exclusions())
    let bytes = try maximum.workouts.csv()
    require(bytes.count <= 128 * 1024 && bytes.filter { $0 == 10 }.count == 65, "file limits")

    options.types = [.sleep]
    // One selected day in New York spans a 23-hour daylight saving transition.
    var east = utc
    east.timeZone = TimeZone(identifier: "America/New_York")!
    options.start = date("2026-03-08T12:00:00Z")
    options.end = options.start
    let spring = try DayWindow(options, now: date("2026-03-09T12:00:00Z"), calendar: east)
    require(spring.stop.timeIntervalSince(spring.start) == 23 * 3600, "local midnight boundaries")
    let night = Samples(sleep: [
      SleepReading(
        start: date("2026-03-07T23:00:00Z"), end: date("2026-03-08T09:00:00Z"), awake: false)
    ])
    let crossed = try Preview(options, window: spring, samples: night)
    let result = String(decoding: try crossed.recovery.csv(), as: UTF8.self)
    require(result.contains("2026-03-08,240,,,,"), "clips previous evening, counts elapsed sleep")

    options.end = now
    options.start = now.addingTimeInterval(-30 * 86400)
    let month = try DayWindow(options, now: now, calendar: utc)
    require(month.days.count == 31, "31 inclusive days")
    options.start = now.addingTimeInterval(-31 * 86400)
    try mustFail(.dates) { _ = try DayWindow(options, now: now, calendar: utc) }
    options.start = now.addingTimeInterval(-90 * 86400)
    options.end = options.start
    try mustFail(.dates) { _ = try DayWindow(options, now: now, calendar: utc) }
    options.start = first
    options.end = now.addingTimeInterval(86400)
    try mustFail(.dates) { _ = try DayWindow(options, now: now, calendar: utc) }
    options.start = now
    options.end = first
    try mustFail(.dates) { _ = try DayWindow(options, now: now, calendar: utc) }
    print("Synthetic export checks passed.")
  }
}
