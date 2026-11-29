import AppKit
import SwiftUI

struct TaskRow: Decodable, Identifiable {
    let id: String, group: String, label: String, title: String, state: String, detail: String, issue: String, icon: String
    let elapsed: Int?
    let progress: Double?
    let resultPath: String?
    let endedAt: String?
    let formulaEnabled: Bool?
    let fetchRunning: Bool?
    let paperID: String?, cardAction: String?
}
struct CommandFile: Decodable, Identifiable {
    let id: String, name: String, path: String, relativePath: String
}
struct Snapshot: Decodable {
    let commands: [CommandFile]
    let updated: Double, rows: [TaskRow], warnings: [String]
    let ended: [TaskRow]
    let app: AppStatus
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
                    Text("共享任务状态").font(.system(size: 22, weight: .semibold))
                    Text("每 20 秒更新").font(.system(size: 13)).foregroundStyle(PanelPalette.detail)
                }
                Spacer()
                Button { model.pinned.toggle(); setPinned(model.pinned) } label: { Image(systemName: model.pinned ? "pin.fill" : "pin") }
                    .buttonStyle(.borderless).help("置顶 / 普通窗口")
                Button { model.refresh() } label: { Image(systemName: "arrow.clockwise") }.buttonStyle(.borderless).help("立即刷新")
            }.padding(.horizontal, 20).padding(.vertical, 16).background(PanelPalette.skyWash)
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
                HStack {
                    Button { model.selected = app } label: {
                        Label(app + (s.app.formulaAppOnline ? " · 已连接" : " · 未就绪"), systemImage: "macwindow")
                    }.buttonStyle(.borderless)
                    Text("App 运行任务 " + (s.app.formulaAppTurns.map(String.init) ?? "待观测"))
                    Spacer()
                }.font(.system(size: 13)).padding(.horizontal, 20).padding(.vertical, 12)
                let available = Set((s.rows + s.ended).map(category))
                let primary = [app, "paper · 拉取", manual]
                let categories = primary + available.subtracting(primary).sorted() + ["运行入口"]
                let current = categories.contains(model.selected) ? model.selected : (categories.first ?? "")
                HStack(alignment: .top, spacing: 0) {
                    ScrollView {
                        VStack(spacing: 8) {
                            if !model.controlMessage.isEmpty { Text(model.controlMessage).font(.system(size: 13)).foregroundStyle(PanelPalette.detail) }
                            ForEach(categories, id: \.self) { name in
                                let running = s.rows.contains { category($0) == name && $0.state == "运行中" }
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
                                        Text(entry.state).font(.system(size: 13)).foregroundStyle(PanelPalette.detail)
                                    }.padding(.horizontal, 12)
                                }
                                }
                            }
                        }.padding(10)
                    }.frame(width: 225)
                    Divider()
                    ScrollView {
                        VStack(alignment: .leading, spacing: 12) {
                            Text(current).font(.system(size: 17, weight: .semibold))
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
                            } else {
                            if current == app {
                                CodexWebWindows(online: s.app.formulaAppOnline, turns: s.app.formulaAppTurns, observation: s.app.formulaAppWindows)
                            }
                            Text(current == manual ? "登记状态" : "当前任务").font(.system(size: 15)).foregroundStyle(PanelPalette.detail)
                            ForEach(s.rows.filter { category($0) == current }) { row in
                                TaskCard(row: row)
                                if let id = row.paperID, let action = row.cardAction {
                                    Button(action == "recheck" ? "重新检查 Pro 额度" : "准备制卡") { model.card(id, action: action) }
                                }
                            }
                            if !s.rows.contains(where: { category($0) == current }) { Text(current == manual ? "暂无导入或标记记录" : "当前没有运行任务").foregroundStyle(PanelPalette.detail) }
                            Divider()
                            Text("最近结束的任务").font(.system(size: 15))
                            ForEach(s.ended.filter { category($0) == current }) { row in TaskCard(row: row) }
                            if !s.ended.contains(where: { category($0) == current }) { Text("暂无结束结果").font(.system(size: 13)).foregroundStyle(PanelPalette.detail) }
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
    let formulaAppWindows: AppWindowObservation?
}

struct AppTaskTab: Decodable, Identifiable {
    let id: String, state: String, checked: String

    var tint: Color {
        switch state {
        case "等待登录", "任务失败 · 登录受阻": return .orange
        case "页面无响应", "任务失败 · 页面无响应", "页面进程已退出", "任务失败 · 页面进程已退出", "任务心跳超时", "任务失败 · 任务心跳超时": return .red
        case "任务已完成": return PanelPalette.deepBlue
        case "等待执行工具", "等待回答", "等待工具批准", "已发送，等待回答", "等待回答（曾连续 60 秒无变化）": return PanelPalette.sky
        case "待观测", "任务已中止", "任务失败", "页面导航失败", "任务失败 · 页面导航失败": return PanelPalette.detail
        default: return PanelPalette.blue
        }
    }
}
struct AppWindowObservation: Decodable {
    let registered: Int?
    let idle: Int?
    let tabs: [AppTaskTab]?
}

struct CodexWebWindows: View {
    let online: Bool
    let turns: Int?
    let observation: AppWindowObservation?
    let bundle = "dev.codexwebgpt.launcher"
    var body: some View {
        let apps = NSRunningApplication.runningApplications(withBundleIdentifier: bundle)
        let pids = Set(apps.map { Int($0.processIdentifier) })
        let windows = (CGWindowListCopyWindowInfo(.optionAll, kCGNullWindowID) as? [[String: Any]] ?? [])
            .compactMap { window -> (Int, Bool)? in
                // The 6.2 launcher sets its main window minimum to 720 × 600.
                // Electron also registers menu strips and a small helper surface at layer zero.
                guard pids.contains(window[kCGWindowOwnerPID as String] as? Int ?? -1),
                      (window[kCGWindowLayer as String] as? Int) == 0,
                      let bounds = window[kCGWindowBounds as String] as? [String: Any],
                      (bounds["Width"] as? Double ?? 0) >= 720, (bounds["Height"] as? Double ?? 0) >= 600,
                      let number = window[kCGWindowNumber as String] as? Int else { return nil }
                return (number, window[kCGWindowIsOnscreen as String] as? Bool ?? false)
            }.sorted { $0.0 < $1.0 }
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text("Codex Web GPT 窗口").font(.system(size: 17, weight: .semibold))
                Spacer()
                Button("查看 App") {
                    if let app = apps.first { app.unhide(); app.activate(options: []) }
                }.disabled(apps.isEmpty)
            }
            Text((online ? "已连接" : "App 未就绪") + " · App 当前网页任务 " + (turns.map(String.init) ?? "待观测"))
            if let count = observation?.registered, let tabs = observation?.tabs {
                ForEach(tabs) { tab in
                    HStack {
                        Text("任务页 " + String(tab.id.prefix(8))).font(.system(size: 13, design: .monospaced))
                            .help(tab.id)
                        StatusBadge(text: tab.state, tint: tab.tint)
                        Spacer()
                        Text(tab.checked).monospacedDigit().foregroundStyle(PanelPalette.detail)
                    }.font(.system(size: 13))
                }
                let idle = observation?.idle ?? 0
                if idle > 0 { Text("空闲任务页 " + String(idle)).font(.system(size: 13)) }
                if count > tabs.count + idle {
                    StatusBadge(text: "另有 " + String(count - tabs.count - idle) + " 个任务页待观测", tint: PanelPalette.detail)
                }
                if count == 0 { Text("当前没有已登记的任务页").font(.system(size: 13)) }
            } else {
                StatusBadge(text: "任务页状态待观测", tint: PanelPalette.detail)
            }
            Text(windows.isEmpty ? "当前未观测到窗口" : windows.map { "窗口 #" + String($0.0) + ($0.1 ? " · 屏幕可见" : " · 当前屏幕未显示") }.joined(separator: "、"))
                .font(.system(size: 13)).foregroundStyle(PanelPalette.detail)
        }.padding(12).background(Color.white, in: RoundedRectangle(cornerRadius: 8))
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
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        item.button?.image = NSImage(systemSymbolName: "waveform.path", accessibilityDescription: "任务状态")
        let menu = NSMenu()
        let show = menu.addItem(withTitle: "显示任务面板", action: #selector(showPanel), keyEquivalent: ""); show.target = self
        menu.addItem(NSMenuItem.separator())
        let quit = menu.addItem(withTitle: "退出任务面板", action: #selector(quitApp), keyEquivalent: "q"); quit.target = self
        item.menu = menu
        window.orderFrontRegardless()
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
    func windowShouldClose(_ sender: NSWindow) -> Bool { sender.orderOut(nil); return false }
    @objc func showPanel() { window.orderFrontRegardless() }
    @objc func quitApp() { NSApplication.shared.terminate(nil) }
}
let application = NSApplication.shared
application.setActivationPolicy(.accessory)
let delegate = AppDelegate()
application.delegate = delegate
application.run()
