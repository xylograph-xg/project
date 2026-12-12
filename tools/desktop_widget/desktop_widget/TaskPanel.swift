import AppKit
import Combine
import SwiftUI

struct TaskRow: Decodable, Identifiable {
    let id: String, group: String, label: String, title: String, state: String, detail: String, issue: String, icon: String
    let elapsed: Int?
    let progress: Double?
    let resultPath: String?
    let endedAt: String?
    let cliRunning: Int?, cliQueued: Int?, hostParallel: Int?
    let queuedBatches: Int?
    let formulaEnabled: Bool?
    let fetchRunning: Bool?
    let paperID: String?, cardAction: String?
}
struct CommandFile: Decodable, Identifiable {
    let id: String, name: String, path: String, relativePath: String
}
struct PanelFolder: Decodable {
    let group: String, label: String, path: String
}
struct ResearchQuestions: Decodable {
    let inbox: String, results: String

    func submit(_ text: String) throws {
        let question = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !question.isEmpty else { throw CocoaError(.validationMissingMandatoryProperty) }
        let directory = URL(fileURLWithPath: inbox, isDirectory: true)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let id = UUID().uuidString
        let record = ["id": id, "submittedAt": ISO8601DateFormatter().string(from: Date()), "question": question]
        let data = try JSONEncoder().encode(record)
        try data.write(to: directory.appendingPathComponent(id + ".json"), options: .atomic)
    }
}
struct Snapshot: Decodable {
    let researchQuestions: ResearchQuestions?
    let folders: [PanelFolder]?
    let commands: [CommandFile]
    let updated: Double, rows: [TaskRow], warnings: [String]
    let app: AppStatus
    func header(liveWeb: AppStatus?) -> String {
        let newest = [app, liveWeb].compactMap { $0 }.max { ($0.webSampledAt ?? 0) < ($1.webSampledAt ?? 0) } ?? app
        let web = newest.healthyWebCount.map(String.init) ?? "—"
        let host = rows.compactMap(\.hostParallel).first.map(String.init) ?? "—"
        return "网页 \(web)，Host \(host)"
    }
}

struct ProjectFolderSize {
    var total: Int64 = 0
    var folders: [(name: String, bytes: Int64)] = []
    static let threshold: Int64 = 3_000_000

    static func measure(_ root: URL) throws -> Self {
        let manager = FileManager.default
        let keys: Set<URLResourceKey> = [.isDirectoryKey, .isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey]
        func fileBytes(_ values: URLResourceValues) -> Int64 {
            values.isRegularFile == true ? Int64(values.fileSize ?? 0) : 0
        }
        func directoryBytes(_ directory: URL) throws -> Int64 {
            var failure: Error?
            guard let entries = manager.enumerator(at: directory, includingPropertiesForKeys: Array(keys),
                options: [], errorHandler: { _, error in failure = error; return false }) else {
                throw CocoaError(.fileReadUnknown)
            }
            var bytes: Int64 = 0
            for case let entry as URL in entries {
                let item = try entry.resourceValues(forKeys: keys)
                if item.isSymbolicLink != true { bytes += fileBytes(item) }
            }
            if let failure = failure { throw failure }
            return bytes
        }

        var result = Self()
        func measureChildren(of directory: URL, prefix: String) throws {
            for child in try manager.contentsOfDirectory(at: directory, includingPropertiesForKeys: Array(keys)) {
                let values = try child.resourceValues(forKeys: keys)
                guard values.isSymbolicLink != true else { continue }
                guard values.isDirectory == true else {
                    result.total += fileBytes(values)
                    continue
                }
                let name = prefix + child.lastPathComponent
                if name == "tools" {
                    try measureChildren(of: child, prefix: "tools/")
                    continue
                }
                let bytes = try directoryBytes(child)
                result.total += bytes
                if bytes > Self.threshold && child.lastPathComponent != ".git" {
                    result.folders.append((name, bytes))
                }
            }
        }
        try measureChildren(of: root, prefix: "")
        return result
    }

    static func format(_ bytes: Int64) -> String {
        ByteCountFormatter.string(fromByteCount: bytes, countStyle: .decimal)
    }
    var detail: String {
        folders.sorted { $0.bytes == $1.bytes ? $0.name < $1.name : $0.bytes > $1.bytes }
            .map { $0.name + " " + Self.format($0.bytes) }.joined(separator: " · ")
    }
}

class Model: ObservableObject {
    @Published var snapshot: Snapshot?
    @Published private(set) var liveWeb: AppStatus?
    private var webProcess: Process?
    var webPaneShown = false { didSet { updateWebMonitor() } }
    var windowVisible = false { didSet { updateWebMonitor() } }

    private func updateWebMonitor() {
        guard webPaneShown && windowVisible else {
            let previous = webProcess
            webProcess = nil
            if previous?.isRunning == true { previous?.terminate() }
            if liveWeb != nil { liveWeb = nil }
            return
        }
        guard webProcess == nil else { return }
        let child = Process(), pipe = Pipe()
        child.executableURL = python
        child.currentDirectoryURL = URL(fileURLWithPath: root)
        child.arguments = ["-B", "-m", "desktop_widget.web_watch"]
        child.standardOutput = pipe
        child.standardError = FileHandle.nullDevice
        do { try child.run() } catch { return }
        webProcess = child
        Task { @MainActor in
            defer {
                if self.webProcess === child {
                    self.webProcess = nil
                    self.liveWeb = nil
                }
                if child.isRunning { child.terminate() }
            }
            do {
                for try await line in pipe.fileHandleForReading.bytes.lines {
                    guard self.webProcess === child else { break }
                    self.liveWeb = try JSONDecoder().decode(AppStatus.self, from: Data(line.utf8))
                }
            } catch { return }
        }
    }

    @Published var question = ""
    @Published var questionFeedback = ""

    func submitQuestion() {
        guard let destination = snapshot?.researchQuestions, !question.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
        do {
            try destination.submit(question)
            question = ""
            questionFeedback = "已收到，下次整点汇总时处理。"
        } catch {
            questionFeedback = "提交失败：" + error.localizedDescription
        }
    }

    @Published var error = ""
    @Published var pinned = false
    @Published var selected = ""
    @Published var controlling = false
    @Published var controlMessage = ""
    @Published var projectSize: ProjectFolderSize?
    @Published var sizeUnavailable = false
    private var measuringSize = false
    @Published var pushingProject = false
    @Published var projectPushMessage = ""
    private var busy = false
    private var timer: Timer?
    let root: String
    var python: URL {
        let path = Bundle.main.object(forInfoDictionaryKey: "TaskPython") as? String
        return URL(fileURLWithPath: path ?? root + "/infrastructure/environments/web/bin/python")
    }
    init(root: String) { self.root = root }
    func start() {
        refresh()
        timer = Timer.scheduledTimer(withTimeInterval: 20, repeats: true) { [weak self] _ in self?.refresh() }
    }
    func card(_ id: String, action: String) {
        guard !controlling else { return }
        controlling = true
        DispatchQueue.global(qos: .userInitiated).async {
            let process = Process(), pipe = Pipe()
            process.currentDirectoryURL = URL(fileURLWithPath: self.root)
            process.executableURL = self.python
            process.arguments = ["-B", "-m", "manual_cards", action, id]
            process.standardOutput = pipe
            process.standardError = pipe
            do {
                try process.run()
                let output = String(decoding: pipe.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
                process.waitUntilExit()
                DispatchQueue.main.async {
                    self.controlling = false
                    if action == "plan" && process.terminationStatus == 0 {
                        let alert = NSAlert()
                        alert.messageText = "将这篇手选文献加入制卡队列？"
                        alert.informativeText = output
                        alert.addButton(withTitle: "加入队列")
                        alert.addButton(withTitle: "取消")
                        if alert.runModal() == .alertFirstButtonReturn { self.card(id, action: "enqueue") }
                    } else if process.terminationStatus != 0 {
                        let alert = NSAlert()
                        alert.messageText = "手选制卡操作未完成"
                        alert.informativeText = output
                        alert.runModal()
                    }
                    self.refresh()
                }
            } catch {
                DispatchQueue.main.async { self.controlling = false; self.controlMessage = error.localizedDescription }
            }
        }
    }
    func pushProject() {
        guard !pushingProject else { return }
        pushingProject = true
        projectPushMessage = "正在准备推送…"
        let workspace = URL(fileURLWithPath: root)
        DispatchQueue.global(qos: .userInitiated).async {
            let process = Process()
            process.currentDirectoryURL = workspace
            process.executableURL = self.python
            process.arguments = ["../tools/public_export/publish_project.py", "--push"]
            var environment = ProcessInfo.processInfo.environment
            environment["PATH"] = "/opt/homebrew/bin:/usr/local/bin:" + (environment["PATH"] ?? "/usr/bin:/bin")
            environment["GIT_TERMINAL_PROMPT"] = "0"
            environment["GH_PROMPT_DISABLED"] = "1"
            process.environment = environment
            process.standardInput = FileHandle.nullDevice
            let pipe = Pipe()
            process.standardOutput = pipe
            process.standardError = pipe
            let message: String
            do {
                try process.run()
                let data = pipe.fileHandleForReading.readDataToEndOfFile()
                process.waitUntilExit()
                let output = String(decoding: data, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
                message = (process.terminationStatus == 0 ? "推送完成" : "推送未完成") +
                    (output.isEmpty ? "" : " · " + String(output.split(separator: "\n").last?.suffix(320) ?? ""))
            } catch {
                message = "启动推送失败 · " + error.localizedDescription
            }
            DispatchQueue.main.async {
                self.pushingProject = false
                self.projectPushMessage = message
            }
        }
    }
    func runCommand(_ command: CommandFile) {
        let url = URL(fileURLWithPath: command.path).standardizedFileURL
        guard snapshot?.commands.contains(where: { $0.id == command.id && $0.path == url.path }) == true, url.pathExtension == "command",
              FileManager.default.fileExists(atPath: url.path) else {
            error = "运行入口无效，请刷新任务面板"; return
        }
        NSWorkspace.shared.open([url], withApplicationAt: URL(fileURLWithPath: "/System/Applications/Utilities/Terminal.app"), configuration: NSWorkspace.OpenConfiguration()) { _, failure in
            if let failure = failure { DispatchQueue.main.async { self.error = "打开运行入口失败：" + failure.localizedDescription } }
        }
    }
    enum Service { case fetch, formula }
    func control(_ service: Service, stop: Bool) {
        if stop {
            let alert = NSAlert()
            alert.messageText = "确认暂停" + (service == .formula ? "公式整理" : "拉取") + "？"
            alert.informativeText = service == .formula ? "停止派发新批次。已发批次继续运行，全部回执收取后暂停。" : "已有结果与任务记录将保留。"
            alert.alertStyle = .warning
            alert.addButton(withTitle: "停止")
            alert.addButton(withTitle: "取消")
            guard alert.runModal() == .alertFirstButtonReturn else { return }
        }
        guard !controlling else { return }
        controlling = true
        controlMessage = stop ? "正在停止…" : "正在启动…"
        DispatchQueue.global(qos: .userInitiated).async {
            let process = Process(), pipe = Pipe()
            process.executableURL = self.python
            process.currentDirectoryURL = URL(fileURLWithPath: self.root)
            let action = stop ? "pause" : "start"
            switch service {
            case .formula: process.arguments = ["-m", "oled_formulas", action]
            case .fetch: process.arguments = ["-m", "desktop_widget.control", action]
            }
            process.standardOutput = pipe; process.standardError = pipe
            do {
                try process.run()
                let data = pipe.fileHandleForReading.readDataToEndOfFile()
                process.waitUntilExit()
                let ok = process.terminationStatus == 0
                DispatchQueue.main.async {
                    self.controlling = false
                    self.controlMessage = ok ? (stop ? "暂停请求已提交" : "启动请求已提交") : "操作失败：" + String(decoding: data.suffix(400), as: UTF8.self)
                    self.refresh()
                }
            } catch {
                DispatchQueue.main.async { self.controlling = false; self.controlMessage = error.localizedDescription }
            }
        }
    }
    private func refreshProjectSize() {
        guard !measuringSize else { return }
        measuringSize = true
        let folder = URL(fileURLWithPath: root).deletingLastPathComponent()
        DispatchQueue.global(qos: .utility).async {
            let measurement = try? ProjectFolderSize.measure(folder)
            DispatchQueue.main.async {
                self.projectSize = measurement
                self.sizeUnavailable = measurement == nil
                self.measuringSize = false
            }
        }
    }
    func refresh() {
        updateWebMonitor()
        refreshProjectSize()
        guard !busy else { return }; busy = true
        DispatchQueue.global(qos: .utility).async {
            let process = Process(), pipe = Pipe()
            process.executableURL = self.python
            process.currentDirectoryURL = URL(fileURLWithPath: self.root)
            process.arguments = ["-m", "desktop_widget.snapshot", "--panel"]
            process.standardOutput = pipe
            process.standardError = FileHandle.nullDevice
            do {
                try process.run()
                let data = pipe.fileHandleForReading.readDataToEndOfFile()
                process.waitUntilExit()
                guard process.terminationStatus == 0 else { throw NSError(domain: "读取状态失败", code: 1) }
                let value = try JSONDecoder().decode(Snapshot.self, from: data)
                DispatchQueue.main.async { self.snapshot = value; self.error = ""; self.busy = false }
            } catch {
                DispatchQueue.main.async { self.snapshot = nil; self.error = "状态读取失败，将自动重试"; self.busy = false }
            }
        }
    }
}

private final class SleepModel: ObservableObject {
    struct Reading: Decodable { let enabled: Bool; let detail: String; let failed: Bool? }
    @Published var reading: Reading?
    @Published var busy = false
    @Published var switching = false
    @Published var failure = ""

    func read(_ root: String, _ action: String = "status") {
        guard !busy else { return }
        busy = true
        switching = action != "status"
        let script = URL(fileURLWithPath: root).deletingLastPathComponent().appendingPathComponent("host/sleep_mode.py")
        DispatchQueue.global(qos: .userInitiated).async {
            let process = Process(), pipe = Pipe()
            process.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
            process.arguments = [script.path, action]
            process.currentDirectoryURL = script.deletingLastPathComponent()
            process.standardOutput = pipe
            process.standardError = FileHandle.nullDevice
            do {
                try process.run()
                let data = pipe.fileHandleForReading.readDataToEndOfFile()
                process.waitUntilExit()
                let value = try JSONDecoder().decode(Reading.self, from: data)
                DispatchQueue.main.async { [self] in
                    reading = value
                    if action != "status" { failure = value.failed == true ? value.detail : "" }
                    busy = false
                    switching = false
                }
            } catch {
                DispatchQueue.main.async { [self] in
                    reading = nil
                    busy = false
                    switching = false
                }
            }
        }
    }
}

private struct HostSleepView: View {
    let root: String
    @StateObject private var status = SleepModel()
    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: "moon.fill").foregroundStyle(Color.indigo).font(.title3)
            VStack(alignment: .leading, spacing: 4) {
                Text("睡眠").font(.headline)
                Text("风扇上限 2000 转/分 · 90°C 起逐路减载").font(.subheadline)
                Text(status.switching ? "正在重新载入 Stats 并核对转速…" : (status.reading?.detail ?? (status.busy ? "正在读取…" : "无法读取 Host 风扇状态")))
                    .font(.footnote.monospacedDigit()).foregroundStyle(PanelPalette.detail)
                if !status.failure.isEmpty { Text(status.failure).font(.footnote).foregroundStyle(.red) }
            }
            Spacer()
            Toggle("睡眠", isOn: Binding(get: { status.reading?.enabled == true }, set: { status.read(root, $0 ? "on" : "off") }))
                .labelsHidden().toggleStyle(.switch).disabled(status.busy || status.reading == nil)
                .help("切换时会短暂重启 Stats，关闭后恢复原风扇设置。系统保护优先。")
        }.padding(12).background(Color.white, in: RoundedRectangle(cornerRadius: 10))
            .onAppear { status.read(root) }
            .onReceive(Timer.publish(every: 5, on: .main, in: .common).autoconnect()) { _ in status.read(root) }
    }
}

private enum PanelPalette {
    static let canvas = Color(red: 1.00, green: 0.985, blue: 0.953)
    static let orange = Color(red: 0.92, green: 0.64, blue: 0.39)
    static let skyWash = LinearGradient(
        colors: [Color(red: 0.94, green: 0.97, blue: 0.99),
                 Color(red: 0.88, green: 0.94, blue: 0.98),
                 Color(red: 0.81, green: 0.90, blue: 0.96)],
        startPoint: .leading, endPoint: .trailing
    )
    static let ink = Color(red: 0.19, green: 0.28, blue: 0.39)
    static let detail = Color(red: 0.31, green: 0.39, blue: 0.48)
    static let blue = Color(red: 0.26, green: 0.46, blue: 0.68)
    static let sky = Color(red: 0.44, green: 0.65, blue: 0.80)
    static let deepBlue = Color(red: 0.25, green: 0.38, blue: 0.56)
}

struct PanelView: View {
    @ObservedObject var model: Model
    var setPinned: (Bool) -> Void
    private let app = "Codex Web GPT"
    private let manual = "手动导入与标记"

    func category(_ row: TaskRow) -> String {
        row.group == "paper · 公式整理" ? app : row.group
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 10) {
                Image(systemName: "waveform.path")
                    .font(.system(size: 22, weight: .semibold))
                    .foregroundStyle(PanelPalette.ink)
                    .frame(width: 38, height: 38)
                    .background(PanelPalette.orange.opacity(0.48), in: RoundedRectangle(cornerRadius: 12))
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 3) {
                    HStack(spacing: 12) {
                        Text("共享任务状态").font(.system(size: 22, weight: .semibold))
                        Text(model.snapshot?.header(liveWeb: model.liveWeb) ?? "网页 —，Host —")
                            .font(.headline.monospacedDigit()).help("监控正常的活动网页数和 Host 本地在途推理数")
                    }
                    Text("总览每 20 秒更新").font(.system(size: 13)).foregroundStyle(PanelPalette.detail)
                }
                Spacer()
                Button { model.pinned.toggle(); setPinned(model.pinned) } label: { Image(systemName: model.pinned ? "pin.fill" : "pin") }
                    .buttonStyle(.borderless).help("置顶 / 普通窗口")
                Button { model.refresh() } label: { Image(systemName: "arrow.clockwise") }.buttonStyle(.borderless).help("立即刷新")
            }.padding(.horizontal, 20).padding(.vertical, 16).background(PanelPalette.skyWash)
            VStack(alignment: .leading, spacing: 4) {
                HStack {
                    TextField("你想了解什么？", text: $model.question, onCommit: model.submitQuestion)
                        .textFieldStyle(.roundedBorder)
                        .accessibilityLabel("研究提问")
                    Button("提交问题", action: model.submitQuestion)
                        .disabled(model.snapshot?.researchQuestions == nil ||
                                  model.question.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    if let destination = model.snapshot?.researchQuestions {
                        Button("查看结果") {
                            if !NSWorkspace.shared.open(URL(fileURLWithPath: destination.results)) {
                                model.questionFeedback = "暂时无法打开结果清单。"
                            }
                        }
                    }
                }
                if !model.questionFeedback.isEmpty {
                    Text(model.questionFeedback).font(.caption).foregroundStyle(PanelPalette.detail)
                }
            }.padding(.horizontal, 20).padding(.top, 8)
            HStack(alignment: .firstTextBaseline, spacing: 10) {
                Button(model.pushingProject ? "推送中…" : "推送整个 project") { model.pushProject() }
                    .disabled(model.pushingProject)
                    .help("将 7 个项目目录已提交的公开源码发布到 xylograph-xg/project 的 main 分支")
                Text(model.projectSize.map { ProjectFolderSize.format($0.total) } ??
                     (model.sizeUnavailable ? "大小暂不可用" : "正在统计大小…"))
                    .monospacedDigit().fixedSize()
                if let size = model.projectSize, !size.detail.isEmpty {
                    Text(size.detail).foregroundStyle(PanelPalette.detail)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 0)
            }.font(.system(size: 13)).padding(.horizontal, 20).padding(.vertical, 8)
            Divider()
            if let s = model.snapshot {
                let web = [s.app, model.liveWeb].compactMap { $0 }.max { ($0.webSampledAt ?? 0) < ($1.webSampledAt ?? 0) } ?? s.app
                let available = Set(s.rows.map(category) + (s.folders ?? []).map { $0.group })
                let primary = [app] + (available.contains("Host") ? ["Host"] : []) + ["paper · 拉取", manual]
                let categories = primary + available.subtracting(primary).sorted() + ["运行入口"]
                let current = categories.contains(model.selected) ? model.selected : (categories.first ?? "")
                HStack(alignment: .top, spacing: 0) {
                    ScrollView {
                        VStack(spacing: 8) {
                            if !model.controlMessage.isEmpty { Text(model.controlMessage).font(.system(size: 13)).foregroundStyle(PanelPalette.detail) }
                            ForEach(categories, id: \.self) { name in
                                let running = s.rows.contains { category($0) == name && ($0.state == "运行中" || ($0.hostParallel ?? 0) > 0 || $0.state == "审核中") }
                                VStack(alignment: .leading, spacing: 2) {
                                HStack(spacing: 4) {
                                Button { model.selected = name } label: {
                                    HStack {
                                        Circle().fill(running ? PanelPalette.blue : PanelPalette.detail.opacity(0.45)).frame(width: 9, height: 9)
                                        Text(name).font(.system(size: 15, weight: .medium)).multilineTextAlignment(.leading)
                                        Spacer()
                                        Image(systemName: "chevron.right").font(.system(size: 12))
                                    }
                                    .padding(12)
                                    .background(current == name ? PanelPalette.orange.opacity(0.14) : Color.clear, in: RoundedRectangle(cornerRadius: 10))
                                    .overlay(alignment: .leading) {
                                        if current == name {
                                            Capsule().fill(PanelPalette.orange).frame(width: 3, height: 20)
                                        }
                                    }
                                }.buttonStyle(.plain)
                                if name == "paper · 拉取", let active = s.rows.first(where: { $0.fetchRunning != nil })?.fetchRunning {
                                    Button(active ? "暂停" : "启动") { model.control(.fetch, stop: active) }
                                        .buttonStyle(.bordered).disabled(model.controlling)
                                        .help(active ? "确认后停止此任务" : "启动此任务")
                                }
                                }
                                if let entry = s.rows.first(where: { category($0) == name && $0.formulaEnabled != nil }) {
                                    VStack(alignment: .leading, spacing: 4) {
                                        Toggle("公式整理", isOn: Binding(
                                            get: { entry.formulaEnabled == true },
                                            set: { model.control(.formula, stop: !$0) }
                                        )).toggleStyle(.switch).disabled(model.controlling)
                                        if entry.state != "运行中" && entry.state != "已暂停" {
                                            Text(entry.state).font(.system(size: 13)).foregroundStyle(PanelPalette.detail)
                                        }
                                    }.padding(.horizontal, 12)
                                }
                                }
                            }
                        }.padding(10)
                    }.frame(width: 225)
                    Divider()
                    ScrollView {
                        VStack(alignment: .leading, spacing: 12) {
                            if current != app { Text(current).font(.system(size: 17, weight: .semibold)) }
                            if current == "Host", let host = s.rows.first(where: { $0.group == current }),
                               URL(fileURLWithPath: host.id).resolvingSymlinksInPath() == FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("process/host/live/queue.sqlite").resolvingSymlinksInPath() {
                                HostSleepView(root: model.root)
                            }
                            if current == "运行入口" {
                                Text("点击运行会在终端执行原 command 文件；任务面板不会自动启动它们。").font(.system(size: 13)).foregroundStyle(PanelPalette.detail)
                                ForEach(s.commands) { command in
                                    HStack {
                                        VStack(alignment: .leading, spacing: 4) {
                                            Text(command.name).font(.system(size: 15))
                                            Text(command.relativePath).font(.system(size: 12)).foregroundStyle(PanelPalette.detail)
                                        }
                                        Spacer()
                                        Button("运行") { model.runCommand(command) }
                                    }.padding(12).background(Color.white, in: RoundedRectangle(cornerRadius: 8))
                                }
                            } else if current == app {
                                CodexWebWindows(status: web, newCount: s.app.formulaNewCount,
                                                queued: s.rows.first { category($0) == app }?.queuedBatches)
                                    .onAppear { model.webPaneShown = true }
                                    .onDisappear { model.webPaneShown = false }
                            } else {
                            HStack {
                                ForEach((s.folders ?? []).filter { $0.group == current }, id: \.label) { folder in
                                    Button {
                                        if !NSWorkspace.shared.open(URL(fileURLWithPath: folder.path, isDirectory: true)) {
                                            model.controlMessage = "无法打开" + folder.label
                                        }
                                    } label: { Label(folder.label, systemImage: "folder") }
                                }
                            }
                            Text(current == manual ? "登记状态" : "当前任务").font(.system(size: 15)).foregroundStyle(PanelPalette.detail)
                            ForEach(s.rows.filter { category($0) == current }) { row in
                                TaskCard(row: row)
                                if let id = row.paperID, let action = row.cardAction {
                                    Button(action == "recheck" ? "重新检查 Pro 额度" : "准备制卡") { model.card(id, action: action) }
                                }
                            }
                            if !s.rows.contains(where: { category($0) == current }) { Text(current == manual ? "暂无导入或标记记录" : "当前没有运行任务").foregroundStyle(PanelPalette.detail) }

                            }
                            ForEach(s.warnings, id: \.self) { Label($0, systemImage: "info.circle").font(.system(size: 13)).foregroundStyle(PanelPalette.detail) }
                        }.padding(18).frame(maxWidth: .infinity, alignment: .leading)
                    }.frame(maxWidth: .infinity, maxHeight: .infinity)
                }
                Divider()
                HStack {
                    Text(Date(timeIntervalSince1970: s.updated), style: .time).font(.system(size: 12)).foregroundStyle(PanelPalette.detail)
                    Spacer()
                    Button("打开工作台") { NSWorkspace.shared.open(URL(string: "http://127.0.0.1:8767")!) }.buttonStyle(.borderless).font(.system(size: 13))
                }.padding(12)
            } else {
                ProgressView("正在读取任务…").frame(maxWidth: .infinity, maxHeight: .infinity)
            }
            if !model.projectPushMessage.isEmpty {
                Text(model.projectPushMessage).font(.system(size: 13)).textSelection(.enabled).padding(12)
            }
            if !model.error.isEmpty { Label(model.error, systemImage: "exclamationmark.circle").font(.system(size: 13)).foregroundStyle(PanelPalette.ink).padding(12) }
        }.frame(minWidth: 720, minHeight: 420)
            .background(PanelPalette.canvas)
            .foregroundStyle(PanelPalette.ink)
            .font(.system(size: 15))
            .tint(PanelPalette.blue)

    }
}

struct AppStatus: Decodable {
    let formulaAppOnline: Bool
    let formulaAppTurns: Int?
    let readingTurns: Int?
    let formulaTurns: Int?
    let formulaAppWindows: AppWindowObservation?
    let formulaNewCount: Int?
    let webSampledAt: Double?
    var healthyWebCount: Int? {
        guard let active = formulaAppTurns, let tabs = formulaAppWindows?.tabs,
              tabs.allSatisfy({ $0.healthy != nil }) else { return nil }
        return min(active, tabs.filter { $0.healthy == true }.count)
    }
}

struct AppTaskTab: Decodable {
    let state: String
    let terminal: Bool
    let healthy: Bool?

    var badge: (label: String, tint: Color) {
        switch state {
        case "打开任务页", "准备任务页", "准备临时聊天", "准备提示", "设置模型强度":
            return ("准备中", PanelPalette.blue)
        case "上传附件中", "上传附件": return ("上传中", PanelPalette.blue)
        case "发送中": return (state, PanelPalette.blue)
        case "已观测到生成": return ("生成中", PanelPalette.blue)
        case "执行工具": return (state, PanelPalette.blue)
        case "回答已出现，读取中": return ("提取结果", PanelPalette.deepBlue)
        case "已提取最终回答": return ("结果已提取", PanelPalette.deepBlue)
        case "任务已完成": return ("已完成", PanelPalette.deepBlue)
        case "等待登录", "任务失败 · 登录受阻": return (state, .orange)
        case "待观测", "任务已中止": return (state, PanelPalette.detail)
        default:
            if state.contains("等待") { return ("等待中", PanelPalette.sky) }
            return (state, .red)
        }
    }
}
struct AppWindowObservation: Decodable {
    let registered: Int?
    let idle: Int?
    let tabs: [AppTaskTab]?
}

struct CodexWebWindows: View {
    let status: AppStatus
    let newCount: Int?
    let queued: Int?

    var body: some View {
        let tabs = status.formulaAppWindows?.tabs ?? []
        let groups = Dictionary(grouping: tabs.filter { !$0.terminal }, by: { $0.badge.label })
        VStack(alignment: .leading, spacing: 10) {
            Text("正常网页 " + (status.healthyWebCount.map(String.init) ?? "待观测"))
                .font(.system(size: 22, weight: .semibold)).monospacedDigit()
            Text("精读 " + (status.readingTurns.map(String.init) ?? "待观测") +
                 "　公式 " + (status.formulaTurns.map(String.init) ?? "待观测"))
                .monospacedDigit()
            Divider()
            Text("新增公式 " + (newCount.map { String($0) + " 条" } ?? "暂不可用"))
                .font(.system(size: 22, weight: .semibold)).monospacedDigit()
            Text("较最近图谱快照，按式形去重").font(.system(size: 13)).foregroundStyle(PanelPalette.detail)
            Divider()
            Text([status.formulaAppOnline ? "已连接" : "未就绪",
                  "公式待办 " + (queued.map { String($0) + " 批" } ?? "待观测")].joined(separator: " · "))
            if !groups.isEmpty {
                ViewThatFits(in: .horizontal) {
                    HStack { stages(groups) }
                    VStack(alignment: .leading) { stages(groups) }
                }
            }
        }.padding(12).background(Color.white, in: RoundedRectangle(cornerRadius: 8))
    }

    @ViewBuilder private func stages(_ groups: [String: [AppTaskTab]]) -> some View {
        ForEach(groups.keys.sorted(), id: \.self) { name in
            if let tabs = groups[name], let first = tabs.first {
                StatusBadge(text: name + " " + String(tabs.count), tint: first.badge.tint)
            }
        }
    }
}

struct StatusBadge: View {
    let text: String
    let tint: Color

    var body: some View {
        HStack(spacing: 5) {
            RoundedRectangle(cornerRadius: 2).fill(tint)
                .frame(width: 8, height: 8).accessibilityHidden(true)
            Text(text).font(.system(size: 13, weight: .medium)).foregroundStyle(PanelPalette.ink)
        }
        .padding(.horizontal, 7).padding(.vertical, 3)
        .background {
            let shape = RoundedRectangle(cornerRadius: 6)
            if tint == PanelPalette.sky || tint == PanelPalette.blue {
                shape.fill(PanelPalette.skyWash)
            } else {
                shape.fill(tint.opacity(0.14))
            }
        }
    }
}

struct TaskCard: View {
    let row: TaskRow

    private var stateTint: Color {
        if row.state.contains("登录") { return .orange }
        if row.state.contains("无响应") || row.state.contains("卡死") { return .red }
        if row.state.contains("停滞") || row.state.contains("等待") || row.state.contains("阻塞") { return PanelPalette.sky }
        if row.state.contains("完成") || row.state.contains("通过") { return PanelPalette.deepBlue }
        if ["已暂停", "已停止"].contains(row.state) { return PanelPalette.detail }
        return PanelPalette.blue
    }

    var body: some View {
        VStack(alignment:.leading,spacing:8) {
            HStack {
                Label(row.label,systemImage:row.icon).font(.system(size: 13, weight: .medium)).foregroundStyle(PanelPalette.detail)
                Spacer()
                StatusBadge(text: row.state, tint: stateTint)
            }
            Text(row.title).font(.system(size: 16, weight: .medium)).lineLimit(2).textSelection(.enabled)
            if let fraction=row.progress { ProgressView(value:fraction).tint(PanelPalette.blue) }
            if !row.detail.isEmpty { Text(row.detail).font(.system(size: 13)).foregroundStyle(PanelPalette.detail).lineLimit(3).textSelection(.enabled) }
            HStack {
                if !row.issue.isEmpty { Label(row.issue, systemImage: "info.circle").foregroundStyle(PanelPalette.detail) }
                Spacer()
                if let elapsed=row.elapsed { Text(elapsed < 60 ? "\(elapsed)秒" : "\(elapsed / 60)分\(elapsed % 60)秒").foregroundStyle(PanelPalette.detail) }
                if let path=row.resultPath {
                    Button("查看结果") { NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath:path)]) }.buttonStyle(.borderless)
                }
            }.font(.system(size: 12))
        }.padding(14).background(Color.white, in: RoundedRectangle(cornerRadius: 13))
    }
}

class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate {
    var window: NSWindow!
    var item: NSStatusItem!
    private var statusCounts: AnyCancellable?
    var model: Model!
    func applicationDidFinishLaunching(_ notification: Notification) {
        let root = Bundle.main.object(forInfoDictionaryKey: "TaskProjectRoot") as? String ?? FileManager.default.currentDirectoryPath
        let inheritedPath = ProcessInfo.processInfo.environment["PYTHONPATH"]
        let importPath = ([root + "/infrastructure/bootstrap", root] + [inheritedPath].compactMap { $0 }).joined(separator: ":")
        setenv("PYTHONPATH", importPath, 1)
        setenv("PAPER_WORKSPACE_ROOT", root, 1)
        model = Model(root: root)
        let view = PanelView(model: model) { [weak self] pinned in self?.window.level = pinned ? .floating : .normal }
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 820, height: 620), styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.appearance = NSAppearance(named: .aqua)
        window.titlebarAppearsTransparent = true
        window.backgroundColor = NSColor(PanelPalette.canvas)
        window.title = "任务状态"
        window.delegate = self
        window.isReleasedWhenClosed = false
        window.setFrameAutosaveName("TaskStatusPanel")
        window.contentView = NSHostingView(rootView: view)
        window.minSize = NSSize(width: 720, height: 420)
        window.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        if let screen = NSScreen.main, !window.setFrameUsingName("TaskStatusPanel") {
            let frame = screen.visibleFrame
            window.setFrameOrigin(NSPoint(x: frame.maxX - 840, y: frame.maxY - 640))
        }
        if window.frame.width < 720 { window.setContentSize(NSSize(width: 820, height: 620)) }
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        item.button?.toolTip = "监控正常的活动网页数和 Host 本地在途推理数"
        statusCounts = model.$snapshot.combineLatest(model.$liveWeb).sink { [weak self] snapshot, web in
            self?.item.button?.title = snapshot?.header(liveWeb: web) ?? "网页 —，Host —"
        }
        let menu = NSMenu()
        let show = menu.addItem(withTitle: "显示任务面板", action: #selector(showPanel), keyEquivalent: ""); show.target = self
        menu.addItem(NSMenuItem.separator())
        let quit = menu.addItem(withTitle: "退出任务面板", action: #selector(quitApp), keyEquivalent: "q"); quit.target = self
        item.menu = menu
        window.orderFrontRegardless()
        model.windowVisible = window.occlusionState.contains(.visible)
        model.start()
        if let position = CommandLine.arguments.firstIndex(of: "--preview"), CommandLine.arguments.count > position + 1 {
            let destination = CommandLine.arguments[position + 1]
            DispatchQueue.main.asyncAfter(deadline: .now() + 4) {
                if let view = self.window.contentView, let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds) {
                    view.cacheDisplay(in: view.bounds, to: bitmap)
                    try? bitmap.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: destination))
                }
                NSApplication.shared.terminate(nil)
            }
        }
    }
    func windowDidChangeOcclusionState(_ notification: Notification) {
        guard let window = notification.object as? NSWindow else { return }
        model.windowVisible = window.occlusionState.contains(.visible)
    }
    func windowShouldClose(_ sender: NSWindow) -> Bool { sender.orderOut(nil); return false }
    @objc func showPanel() { window.orderFrontRegardless() }
    @objc func quitApp() { NSApplication.shared.terminate(nil) }
}
let application = NSApplication.shared
application.setActivationPolicy(.accessory)
let delegate = AppDelegate()
application.delegate = delegate
application.run()
