import Foundation
import HealthKit

/// Construct a fresh store only in response to the user's Preview button.
/// Never request write access, background delivery, routes, or individual heart beats.
enum HealthReader {
  static func preview(_ options: Options) async throws -> Preview {
    guard !options.types.isEmpty else { throw ExportError.missingChoice }
    let window = try DayWindow(options)
    guard HKHealthStore.isHealthDataAvailable() else { throw ExportError.unavailable }
    let store = HKHealthStore()
    var requested = Set<HKObjectType>()
    var queries = [(Measure, HKSampleType)]()
    for choice in Measure.allCases where options.types.contains(choice) {
      let type: HKSampleType?
      switch choice {
      case .workouts: type = HKObjectType.workoutType()
      case .sleep: type = HKObjectType.categoryType(forIdentifier: .sleepAnalysis)
      case .pulse: type = HKObjectType.quantityType(forIdentifier: .restingHeartRate)
      case .hrv: type = HKObjectType.quantityType(forIdentifier: .heartRateVariabilitySDNN)
      }
      guard let type else { throw ExportError.unavailable }
      requested.insert(type)
      queries.append((choice, type))
    }

    // Completion means the permission sheet was handled. It does not establish
    // that read access was granted for any individual data type.
    try Task.checkCancellation()
    do {
      try await store.requestAuthorization(toShare: [], read: requested)
    } catch {
      throw ExportError.unreadable
    }
    var samples = Samples()
    for (choice, type) in queries {
      try Task.checkCancellation()
      let predicate = HKQuery.predicateForSamples(
        withStart: window.start, end: window.stop,
        options: choice == .sleep ? [] : .strictStartDate
      )
      let rows = try await fetch(
        store, type: type, predicate: predicate, cap: choice == .workouts ? 256 : 10000
      )
      try Task.checkCancellation()
      switch choice {
      case .workouts:
        for case let item as HKWorkout in rows {
          let km =
            options.includeDistance
            ? item.totalDistance?.doubleValue(for: HKUnit.meterUnit(with: .kilo)) : nil
          samples.workouts.append(
            WorkoutReading(
              start: item.startDate, end: item.endDate, seconds: item.duration,
              kilometers: km, activity: activity(item.workoutActivityType)
            ))
        }
      case .pulse, .hrv:
        let unit =
          choice == .pulse
          ? HKUnit.count().unitDivided(by: HKUnit.minute())
          : HKUnit.secondUnit(with: .milli)
        for case let item as HKQuantitySample in rows {
          let reading = Reading(start: item.startDate, value: item.quantity.doubleValue(for: unit))
          if choice == .pulse { samples.pulse.append(reading) } else { samples.hrv.append(reading) }
        }
      case .sleep:
        for case let item as HKCategorySample in rows {
          guard let value = HKCategoryValueSleepAnalysis(rawValue: item.value) else { continue }
          let awake: Bool
          switch value {
          case .asleepUnspecified, .asleepCore, .asleepDeep, .asleepREM: awake = false
          case .awake: awake = true
          default: continue  // Time in bed is not evidence of sleep.
          }
          samples.sleep.append(SleepReading(start: item.startDate, end: item.endDate, awake: awake))
        }
      }
    }
    try Task.checkCancellation()
    return try Preview(options, window: window, samples: samples)
  }

  private static func fetch(
    _ store: HKHealthStore, type: HKSampleType, predicate: NSPredicate, cap: Int
  ) async throws -> [HKSample] {
    try await withCheckedThrowingContinuation { continuation in
      let query = HKSampleQuery(
        sampleType: type, predicate: predicate, limit: cap + 1, sortDescriptors: nil
      ) { _, results, error in
        guard error == nil, let results else {
          continuation.resume(throwing: ExportError.unreadable)
          return
        }
        if results.count > cap {
          continuation.resume(throwing: ExportError.tooManySamples)
        } else {
          continuation.resume(returning: results)
        }
      }
      store.execute(query)
    }
  }

  private static func activity(_ type: HKWorkoutActivityType) -> Activity {
    switch type {
    case .running: return .run
    case .walking: return .walk
    case .hiking: return .hike
    case .cycling: return .ride
    case .swimming: return .swim
    case .rowing: return .row
    case .functionalStrengthTraining, .traditionalStrengthTraining, .coreTraining: return .strength
    case .yoga: return .yoga
    case .pilates: return .pilates
    case .flexibility, .mindAndBody: return .mobility
    case .highIntensityIntervalTraining: return .intervals
    case .elliptical, .stairClimbing, .jumpRope, .mixedCardio: return .cardio
    case .basketball, .soccer, .tennis, .baseball, .golf, .volleyball, .badminton, .hockey,
      .pickleball:
      return .sport
    default: return .other
    }
  }
}
