// Pure transformations. No HealthKit objects or identifiers enter the CSV layer.
import Foundation

#if canImport(CryptoKit)
  import CryptoKit
#endif

enum ExportError: LocalizedError {
  case dates, missingChoice, unavailable, unreadable, tooManySamples, tooManyWorkouts, noRows,
    invalidFile

  var errorDescription: String? {
    switch self {
    case .dates:
      return "Choose 1 to 31 days within the last 90 days, ending no later than today."
    case .missingChoice:
      return "Select at least one type of data."
    case .unavailable:
      return "Apple Health is unavailable. Use an iPhone with Health enabled."
    case .unreadable:
      return "The read could not finish. Unlock the iPhone, check Health permissions and try again."
    case .tooManySamples:
      return "There are too many samples for this preview. Choose fewer days."
    case .tooManyWorkouts:
      return "A workout file can contain up to 64 sessions. Choose a shorter range."
    case .noRows:
      return "Select a row before exporting."
    case .invalidFile:
      return "The selected data cannot be exported in the desktop format."
    }
  }
}

enum Measure: String, CaseIterable, Hashable {
  case workouts = "Workouts"
  case sleep = "Time asleep"
  case pulse = "Resting heart rate"
  case hrv = "Heart rate variability (SDNN)"
}

struct Options: Equatable {
  var start: Date
  var end: Date
  var types: Set<Measure> = [.workouts]
  var includeDistance = false

  init(now: Date = Date(), calendar: Calendar = DayWindow.localCalendar()) {
    let today = calendar.startOfDay(for: now)
    start = calendar.date(byAdding: .day, value: -6, to: today) ?? today
    end = today
  }
}

/// Dates are Gregorian civil days in a snapshot of the iPhone's time zone.
/// The end instant is exclusive and cannot extend past the preview request.
struct DayWindow {
  let calendar: Calendar
  let start: Date
  let stop: Date
  let days: [Date]

  static func localCalendar() -> Calendar {
    var cal = Calendar(identifier: .gregorian)
    cal.timeZone = .current
    return cal
  }

  static func available(now: Date = Date(), calendar: Calendar = localCalendar()) -> ClosedRange<
    Date
  > {
    let today = calendar.startOfDay(for: now)
    let first = calendar.date(byAdding: .day, value: -89, to: today) ?? today
    return first...today
  }

  init(_ options: Options, now: Date = Date(), calendar: Calendar = localCalendar()) throws {
    let first = calendar.startOfDay(for: options.start)
    let last = calendar.startOfDay(for: options.end)
    let allowed = Self.available(now: now, calendar: calendar)
    guard first <= last, allowed.contains(first), allowed.contains(last),
      let count = calendar.dateComponents([.day], from: first, to: last).day,
      (0..<31).contains(count),
      let following = calendar.date(byAdding: .day, value: 1, to: last)
    else { throw ExportError.dates }
    self.calendar = calendar
    self.start = first
    self.stop = min(following, now)
    self.days = try (0...count).map { offset in
      guard let day = calendar.date(byAdding: .day, value: offset, to: first) else {
        throw ExportError.dates
      }
      return day
    }
  }

  func includes(_ date: Date) -> Bool { start <= date && date < stop }

  func label(_ date: Date) -> String {
    String(
      format: "%04d-%02d-%02d",
      calendar.component(.year, from: date),
      calendar.component(.month, from: date),
      calendar.component(.day, from: date)
    )
  }
}

enum Activity: String, CaseIterable {
  case run = "Run"
  case walk = "Walk"
  case hike = "Hike"
  case ride = "Cycling"
  case swim = "Swim"
  case row = "Rowing"
  case intervals = "Intervals"
  case cardio = "Cardio"
  case strength = "Strength"
  case yoga = "Yoga"
  case pilates = "Pilates"
  case mobility = "Mobility"
  case sport = "Sport"
  case other = "Workout"

  var category: String {
    switch self {
    case .yoga, .pilates, .mobility: return "mobility"
    case .strength: return "strength"
    case .sport: return "sport"
    case .other: return "other"
    default: return "cardio"
    }
  }
}

struct WorkoutReading: Hashable {
  let start: Date
  let end: Date
  let seconds: Double
  let kilometers: Double?
  let activity: Activity
}

struct Reading: Hashable {
  let start: Date
  let value: Double
}

struct SleepReading {
  let start: Date
  let end: Date
  let awake: Bool
}

struct Samples {
  var workouts: [WorkoutReading] = []
  var pulse: [Reading] = []
  var hrv: [Reading] = []
  var sleep: [SleepReading] = []
}

enum TableType: String {
  case workouts = "Workouts"
  case recovery = "Recovery"

  var header: String {
    switch self {
    case .workouts: return "date,name,type,minutes,distance,distance_unit"
    case .recovery: return "date,sleep_minutes,resting_hr_bpm,hrv_ms,energy,stress"
    }
  }
}

struct ExportRow: Hashable {
  let title: String
  let detail: String
  fileprivate let cells: [String]
}

struct ExportTable: Hashable {
  let type: TableType
  let rows: [ExportRow]

  // All six cells come from fixed labels, local dates or numeric fields.
  // Reject unsafe values if new fields are added in a later version.
  func csv(excluding indices: Set<Int> = []) throws -> Data {
    let included = rows.indices.filter { !indices.contains($0) }
    guard !included.isEmpty else { throw ExportError.noRows }
    guard included.count <= 64 else { throw ExportError.invalidFile }
    var output = type.header + "\n"
    for index in included {
      let cells = rows[index].cells
      guard cells.count == 6, cells.allSatisfy(Self.safeField) else {
        throw ExportError.invalidFile
      }
      output.append(cells.joined(separator: ",") + "\n")
    }
    let data = Data(output.utf8)
    guard data.count <= 128 * 1024 else { throw ExportError.invalidFile }
    return data
  }

  private static func safeField(_ field: String) -> Bool {
    func alphanumeric(_ byte: UInt8) -> Bool {
      (48...57).contains(byte) || (65...90).contains(byte) || (97...122).contains(byte)
    }
    guard let first = field.utf8.first else { return true }
    return field.utf8.count <= 180 && alphanumeric(first)
      && field.utf8.allSatisfy {
        alphanumeric($0) || $0 == 32 || $0 == 45 || $0 == 46
      }
  }
}

/// Keep one set of row switches for protected and individual CSV saves.
struct Exclusions {
  var workouts = Set<Int>()
  var recovery = Set<Int>()

  func count(_ table: ExportTable) -> Int {
    let excluding = table.type == .workouts ? workouts : recovery
    return table.rows.indices.filter { !excluding.contains($0) }.count
  }

  func payload(for preview: Preview) throws -> Data {
    var fields = ["format": "aether.health/1", "source": "ios"]
    if count(preview.workouts) > 0 {
      fields["workouts"] = String(
        decoding: try preview.workouts.csv(excluding: workouts), as: UTF8.self)
    }
    if count(preview.recovery) > 0 {
      fields["recovery"] = String(
        decoding: try preview.recovery.csv(excluding: recovery), as: UTF8.self)
    }
    guard fields["workouts"] != nil || fields["recovery"] != nil else { throw ExportError.noRows }
    let encoder = JSONEncoder()
    encoder.outputFormatting = .withoutEscapingSlashes
    let bytes = try encoder.encode(fields)
    guard bytes.count <= 65_536 else { throw ExportError.invalidFile }
    return bytes
  }
}

#if canImport(CryptoKit)
  /// Only document is passed to Files. A new key and nonce are generated for every save.
  struct ProtectedExport {
    let document: Data
    private let key: SymmetricKey

    init(_ preview: Preview, excluding: Exclusions) throws {
      let bytes = try excluding.payload(for: preview)
      let fresh = SymmetricKey(size: .bits256)
      document = try ChaChaPoly.seal(
        bytes, using: fresh, authenticating: Data("Aether Health 1".utf8)
      ).combined
      key = fresh
    }

    var keyText: String {
      key.withUnsafeBytes { Data($0).base64EncodedString() }
        .replacingOccurrences(of: "+", with: "-")
        .replacingOccurrences(of: "/", with: "_")
        .replacingOccurrences(of: "=", with: "")
    }
  }
#endif

struct Preview {
  let workouts: ExportTable
  let recovery: ExportTable
  let notes: [String]

  init(_ options: Options, window: DayWindow, samples: Samples) throws {
    guard !options.types.isEmpty else { throw ExportError.missingChoice }
    var notes = [String]()
    var dropped = false
    var sessions = [ExportRow]()
    var daily = [ExportRow]()

    if options.types.contains(.workouts) {
      var candidates = [WorkoutReading]()
      for item in samples.workouts where window.includes(item.start) {
        guard item.end >= item.start, item.end <= window.stop,
          item.seconds.isFinite, (0...86400).contains(item.seconds)
        else {
          dropped = true
          continue
        }
        var distance: Double?
        if options.includeDistance, let km = item.kilometers {
          if km.isFinite, (0...10000).contains(km) {
            distance = km == 0 ? 0 : km
          } else {
            dropped = true
          }
        }
        candidates.append(
          WorkoutReading(
            start: item.start, end: item.end, seconds: item.seconds,
            kilometers: distance, activity: item.activity))
      }
      let unique = Set(candidates)
      if unique.count < candidates.count {
        notes.append("Identical workout readings were merged.")
      }
      var names = [String: Int]()
      for sample in unique.sorted(by: Self.before) {
        let day = window.label(sample.start)
        let base = sample.activity.rawValue
        let key = day + "/" + base
        names[key, default: 0] += 1
        let ordinal = names[key, default: 1]
        let name = ordinal > 1 ? "\(base) \(ordinal)" : base
        let minutes = String(Int((sample.seconds / 60).rounded()))
        let distance =
          sample.kilometers.map { km in
            String(format: "%.3f", locale: Locale(identifier: "en_US_POSIX"), km)
          } ?? ""
        let category = sample.activity.category
        let suffix = distance.isEmpty ? "" : " · \(distance) km"
        sessions.append(
          ExportRow(
            title: "\(day) · \(name)",
            detail: "\(category.capitalized) · \(minutes) min" + suffix,
            cells: [day, name, category, minutes, distance, distance.isEmpty ? "" : "km"]
          ))
      }
      guard sessions.count <= 64 else { throw ExportError.tooManyWorkouts }
      if sessions.isEmpty { notes.append("No readable workouts.") }
    }

    let pulse =
      options.types.contains(.pulse)
      ? Self.averages(samples.pulse, limit: 300, window: window, dropped: &dropped) : [:]
    let hrv =
      options.types.contains(.hrv)
      ? Self.averages(samples.hrv, limit: 2000, window: window, dropped: &dropped) : [:]
    let spans = options.types.contains(.sleep) ? samples.sleep : []
    let asleep = Self.merge(spans, awake: false)
    let awake = Self.merge(spans, awake: true)
    var anySleep = false
    for (index, day) in window.days.enumerated() {
      let stop = index + 1 < window.days.count ? window.days[index + 1] : window.stop
      let seconds = Self.sleepSeconds(asleep: asleep, awake: awake, start: day, stop: stop)
      let minutes = Int((seconds / 60).rounded())
      var sleep = ""
      if minutes > 1440 {
        dropped = true
      } else if minutes > 0 {
        sleep = String(minutes)
        anySleep = true
      }
      let hr = pulse[day].map(String.init) ?? ""
      let variability = hrv[day].map(String.init) ?? ""
      var parts = [String]()
      if !sleep.isEmpty { parts.append("Sleep \(sleep) min") }
      if !hr.isEmpty { parts.append("Resting HR \(hr) bpm") }
      if !variability.isEmpty { parts.append("HRV \(variability) ms") }
      guard !parts.isEmpty else { continue }
      let label = window.label(day)
      daily.append(
        ExportRow(
          title: label, detail: parts.joined(separator: " · "),
          cells: [label, sleep, hr, variability, "", ""]
        ))
    }
    if options.types.contains(.sleep) && !anySleep { notes.append("No readable sleep minutes.") }
    if options.types.contains(.pulse) && pulse.isEmpty {
      notes.append("No readable resting heart rate.")
    }
    if options.types.contains(.hrv) && hrv.isEmpty { notes.append("No readable HRV measurements.") }
    if dropped { notes.append("Incomplete workouts and out-of-range readings were left out.") }
    self.workouts = ExportTable(type: .workouts, rows: sessions)
    self.recovery = ExportTable(type: .recovery, rows: daily)
    self.notes = notes
  }

  private static func before(_ a: WorkoutReading, _ b: WorkoutReading) -> Bool {
    if a.start != b.start { return a.start < b.start }
    if a.end != b.end { return a.end < b.end }
    if a.activity != b.activity { return a.activity.rawValue < b.activity.rawValue }
    if a.seconds != b.seconds { return a.seconds < b.seconds }
    return (a.kilometers ?? -1) < (b.kilometers ?? -1)
  }

  private static func averages(
    _ values: [Reading], limit: Double, window: DayWindow, dropped: inout Bool
  ) -> [Date: Int] {
    var totals = [Date: (sum: Double, count: Int)]()
    for reading in Set(values) where window.includes(reading.start) {
      guard reading.value.isFinite, (1...limit).contains(reading.value) else {
        dropped = true
        continue
      }
      let day = window.calendar.startOfDay(for: reading.start)
      totals[day, default: (0, 0)].sum += reading.value
      totals[day, default: (0, 0)].count += 1
    }
    return totals.mapValues { Int(($0.sum / Double($0.count)).rounded()) }
  }

  // Merge overlapping stage intervals from all authorized sources. Use elapsed
  // time and real calendar midnights, including on 23- and 25-hour days.
  private static func merge(_ rows: [SleepReading], awake: Bool) -> [Range<Date>] {
    var result = [Range<Date>]()
    let ordered = rows.filter { $0.awake == awake && $0.end > $0.start }.sorted {
      $0.start < $1.start
    }
    for row in ordered {
      if let previous = result.last, row.start <= previous.upperBound {
        result[result.count - 1] = previous.lowerBound..<max(previous.upperBound, row.end)
      } else {
        result.append(row.start..<row.end)
      }
    }
    return result
  }

  private static func sleepSeconds(
    asleep: [Range<Date>], awake: [Range<Date>], start: Date, stop: Date
  ) -> Double {
    var seconds = 0.0
    var next = 0
    for span in asleep where span.lowerBound < stop && span.upperBound > start {
      let left = max(start, span.lowerBound)
      let right = min(stop, span.upperBound)
      seconds += right.timeIntervalSince(left)
      // An explicit awake sample wins if devices disagree.
      while next < awake.count && awake[next].upperBound <= left { next += 1 }
      var index = next
      while index < awake.count && awake[index].lowerBound < right {
        let overlap = min(right, awake[index].upperBound).timeIntervalSince(
          max(left, awake[index].lowerBound))
        seconds -= max(0, overlap)
        index += 1
      }
    }
    return max(0, seconds)
  }
}
