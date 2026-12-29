import Foundation
import SwiftUI
import UniformTypeIdentifiers

@main
struct AetherHealthApp: App {
  var body: some Scene {
    WindowGroup { ExportScreen() }
  }
}

extension UTType {
  fileprivate static let aetherHealth = UTType(
    exportedAs: "org.aetherstudio.health.transfer", conformingTo: .data)
}

private struct HealthDocument: FileDocument {
  static var readableContentTypes: [UTType] { [.commaSeparatedText, .aetherHealth] }
  let data: Data
  let type: UTType

  init(data: Data, type: UTType) {
    self.data = data
    self.type = type
  }
  init(configuration: ReadConfiguration) throws { throw ExportError.invalidFile }

  func fileWrapper(configuration: WriteConfiguration) throws -> FileWrapper {
    guard configuration.contentType == type else { throw ExportError.invalidFile }
    return FileWrapper(regularFileWithContents: data)
  }
}

private struct ExportScreen: View {
  @Environment(\.scenePhase) private var phase
  @State private var options = Options()
  @State private var preview: Preview?
  @State private var pending: Task<Void, Never>?
  @State private var notice = ""
  @State private var document: HealthDocument?
  @State private var exclusions = Exclusions()
  @State private var toSave: ProtectedExport?
  @State private var saved: ProtectedExport?
  @State private var filename = ""
  @State private var exporting = false

  private var canRead: Bool {
    !options.types.isEmpty && (try? DayWindow(options)) != nil
  }

  private var reviewForm: some View {
    Form {
      HStack(spacing: 14) {
        Image(systemName: "waveform.path.ecg")
          .font(.title2.bold())
          .foregroundStyle(.white)
          .frame(width: 52, height: 52)
          .background(
            LinearGradient(
              colors: [.indigo, .teal], startPoint: .topLeading,
              endPoint: .bottomTrailing),
            in: RoundedRectangle(cornerRadius: 15)
          )
          .accessibilityHidden(true)
        VStack(alignment: .leading, spacing: 4) {
          Text("Apple Health").font(.headline)
          Text("Includes authorized sources such as a paired Apple Watch.")
            .font(.subheadline).foregroundStyle(.secondary)
        }
      }
      Section {
        DatePicker(
          "From", selection: $options.start, in: DayWindow.available(), displayedComponents: .date
        )
        DatePicker(
          "Through", selection: $options.end, in: DayWindow.available(),
          displayedComponents: .date)
      } header: {
        Text("Dates")
      } footer: {
        Text("Choose up to 31 days from the last 90. Dates use the iPhone’s current time zone.")
      }
      .disabled(pending != nil)

      Section {
        ForEach(Measure.allCases, id: \.self) { type in
          Toggle(type.rawValue, isOn: included(type))
          if type == .workouts && options.types.contains(.workouts) {
            Toggle("Include recorded distance", isOn: $options.includeDistance)
              .font(.subheadline).padding(.leading, 18)
          }
        }
      } header: {
        Text("Read only")
      } footer: {
        Text(
          "Aether reads these types only when you request a preview. Apple Health can return no records if access is denied or no data is available."
        )
      }
      .disabled(pending != nil)

      Section {
        if pending != nil {
          HStack {
            ProgressView()
            Text("Reading Apple Health…")
          }
          Button("Cancel read", role: .cancel, action: clear)
        } else {
          Button(action: read) {
            Label(
              preview == nil ? "Preview selected data" : "Refresh preview",
              systemImage: "eye"
            )
            .frame(maxWidth: .infinity)
          }
          .buttonStyle(.borderedProminent)
          .disabled(!canRead)
          if !canRead {
            Text(
              options.types.isEmpty
                ? "Choose at least one data type." : "Use a valid date range of 1 to 31 days."
            ).font(.footnote)
          }
        }
      }
      if let preview {
        Section("Review before exporting") {
          Text(
            "\(exclusions.count(preview.workouts)) workouts · \(exclusions.count(preview.recovery)) recovery days selected"
          )
          .font(.headline)
          ForEach(preview.notes, id: \.self) { note in Text(note).font(.subheadline) }
          Text(
            "Only selected rows are saved. Choose On My iPhone to keep files local. Other destinations may sync them to a cloud service."
          )
          .font(.subheadline).foregroundStyle(.secondary)
          Button {
            protect(preview)
          } label: {
            Label("Save protected file", systemImage: "lock.doc")
              .frame(maxWidth: .infinity)
          }
          .buttonStyle(.borderedProminent)
          .disabled(exclusions.count(preview.workouts) + exclusions.count(preview.recovery) == 0)
          Text(
            "One encrypted .aetherhealth file includes all checked rows below. Stay here after saving for your separate key. Individual CSVs are unencrypted."
          )
          .font(.footnote).foregroundStyle(.secondary)
          Button("Clear preview", role: .cancel, action: clear)
        }
        ReportSection(table: preview.workouts, save: export, excluded: $exclusions.workouts)
        ReportSection(table: preview.recovery, save: export, excluded: $exclusions.recovery)
      }
    }
    .navigationTitle("Aether Health")
    .toolbar {
      if preview != nil {
        ToolbarItem(placement: .topBarTrailing) { Button("Clear", action: clear) }
      }
    }
  }

  var body: some View {
    NavigationStack {
      if let saved {
        TransferKeyView(packet: saved, finish: clear)
      } else {
        reviewForm.disabled(exporting)
      }
    }
    .privacySensitive()
    .overlay {
      if phase != .active { Color(uiColor: .systemBackground).ignoresSafeArea() }
    }
    .onChange(of: options) { _, _ in clear() }
    .onChange(of: phase) { _, newPhase in
      if newPhase == .background && !exporting { clear() }
    }
    .onChange(of: exporting) { _, inPicker in
      // The system picker may have covered us before the save or cancellation callback.
      if !inPicker && phase == .background { clear() }
    }
    .fileExporter(
      isPresented: $exporting, document: document,
      contentTypes: [document?.type ?? .commaSeparatedText], defaultFilename: filename,
      onCompletion: finished, onCancellation: cancelled
    )
    .alert(
      "Aether Health",
      isPresented: Binding(
        get: { !notice.isEmpty },
        set: { if !$0 { notice = "" } }
      )
    ) {
      Button("OK", role: .cancel) {}
    } message: {
      Text(notice)
    }
  }

  private func discardFile() {
    document = nil
    toSave = nil
    filename = ""
    exporting = false
  }

  private func cancelled() {
    if phase == .background { clear() } else { discardFile() }
  }

  private func finished(_ result: Result<URL, Error>) {
    guard phase != .background else {
      clear()
      return
    }
    defer { discardFile() }
    guard let document else { return }
    switch result {
    case .success:
      if document.type == .aetherHealth {
        saved = toSave
        preview = nil
        exclusions = Exclusions()
      } else {
        notice = "CSV saved. Review the file in Aether Full under Insights."
      }
    case .failure(let error):
      if (error as? CocoaError)?.code != .userCancelled {
        notice = "Could not save this file. Choose a writable folder and try again."
      }
    }
  }

  private func included(_ type: Measure) -> Binding<Bool> {
    Binding(
      get: { options.types.contains(type) },
      set: { enabled in
        if enabled {
          options.types.insert(type)
        } else {
          options.types.remove(type)
          if type == .workouts { options.includeDistance = false }
        }
      }
    )
  }

  private func clear() {
    pending?.cancel()
    pending = nil
    preview = nil
    exclusions = Exclusions()
    discardFile()
    saved = nil
    notice = ""
  }

  private func read() {
    guard canRead, pending == nil else { return }
    clear()
    let selection = options
    pending = Task { @MainActor in
      do {
        let result = try await HealthReader.preview(selection)
        guard !Task.isCancelled, selection == options else { return }
        preview = result
      } catch {
        guard !Task.isCancelled else { return }
        notice = (error as? ExportError ?? .unreadable).localizedDescription
      }
      pending = nil
    }
  }

  private func export(_ table: ExportTable, excluding: Set<Int>) {
    guard !exporting, phase == .active else { return }
    do {
      let bytes = try table.csv(excluding: excluding)
      document = HealthDocument(data: bytes, type: .commaSeparatedText)
      filename = "Aether-" + table.type.rawValue
      exporting = true
    } catch {
      notice = (error as? ExportError ?? .invalidFile).localizedDescription
    }
  }

  private func protect(_ selection: Preview) {
    guard !exporting, phase == .active else { return }
    do {
      let protectedFile = try ProtectedExport(selection, excluding: exclusions)
      toSave = protectedFile
      document = HealthDocument(data: protectedFile.document, type: .aetherHealth)
      filename = "Aether"
      exporting = true
    } catch {
      discardFile()
      notice = "Could not protect this selection. Review the rows and try again."
    }
  }
}

private struct TransferKeyView: View {
  @Environment(\.scenePhase) private var phase
  @State private var revealed = false
  let packet: ProtectedExport
  let finish: () -> Void

  var body: some View {
    Form {
      Section("Protected file saved") {
        Text(
          "On your computer, open Aether Full 0.7 or later, then Insights and Sources. Select Enter key first and check all 43 characters before switching apps on this phone. Move only the file and start review within five minutes."
        )
        Text(
          "Keep the key separate from the file. Leaving the app or clearing the key loses it. If lost, export again."
        )
        .font(.subheadline).foregroundStyle(.secondary)
        if revealed && phase == .active {
          Text(verbatim: packet.keyText)
            .font(.system(.title3, design: .monospaced)).fixedSize(
              horizontal: false, vertical: true
            )
            .environment(\.layoutDirection, .leftToRight)
        }
        Button(revealed ? "Hide key" : "Show key") { revealed.toggle() }
        Button("Clear key and finish", action: finish)
      }
    }
    .navigationTitle("Transfer key")
    .onChange(of: phase) { _, newPhase in if newPhase != .active { revealed = false } }
  }
}

private struct ReportSection: View {
  let table: ExportTable
  let save: (ExportTable, Set<Int>) -> Void
  @Binding var excluded: Set<Int>

  var body: some View {
    if !table.rows.isEmpty {
      Section {
        ForEach(table.rows.indices, id: \.self) { index in
          let row = table.rows[index]
          Toggle(
            isOn: Binding(
              get: { !excluded.contains(index) },
              set: { enabled in
                if enabled { excluded.remove(index) } else { excluded.insert(index) }
              }
            )
          ) {
            VStack(alignment: .leading, spacing: 4) {
              Text(row.title).font(.subheadline.weight(.semibold))
              Text(row.detail).font(.caption).foregroundStyle(.secondary)
            }
          }
        }
        Button {
          save(table, excluded)
        } label: {
          Label("Save \(table.type.rawValue) CSV", systemImage: "square.and.arrow.down")
        }
        .disabled(excluded.count == table.rows.count)
      } header: {
        Text("\(table.type.rawValue) · \(table.rows.count - excluded.count) selected")
      } footer: {
        Text(
          table.type == .workouts
            ? "Only completed, in-range sessions are shown. Names describe the activity. Times and device identifiers are omitted."
            : "Daily averages use available readings. Sleep stages are merged across sources and split at midnight. Awake intervals are subtracted."
        )
      }
    }
  }
}
