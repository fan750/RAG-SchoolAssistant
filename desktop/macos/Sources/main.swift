import AppKit
import Foundation
import QuartzCore
import WebKit

// MARK: - Constants & Shared Types

private enum AppConstants {
    static let bundleIdentifier = "cn.edu.tongji.campus-hud"
    static let appDisplayName = "同济校园 HUD"
    static let statusBarTitle = "同济 HUD"
    static let defaultPort = 8765
    static let bridgeHandlerName = "tongjiHud"
    static let workbenchSize = NSSize(width: 1360, height: 860)
    static let workbenchMinSize = NSSize(width: 960, height: 640)
    static let workbenchBackground = NSColor(
        srgbRed: 0.157,
        green: 0.157,
        blue: 0.157,
        alpha: 1.0
    )
    static let allowedRoutePrefixes: [String] = [
        "/workbench",
        "/stats",
        "/portal",
        "/chat",
        "/admin",
        "/organizer",
        "/hud",
    ]
    static let desktopFlagUserScript = "window.__TONGJI_HUD_DESKTOP__ = true;"
}

enum HudSurfaceMode: String, CaseIterable {
    case notch = "notch"
    case edgeLeft = "edge-left"
    case edgeRight = "edge-right"

    var next: HudSurfaceMode {
        switch self {
        case .notch:
            return .edgeLeft
        case .edgeLeft:
            return .edgeRight
        case .edgeRight:
            return .notch
        }
    }

    var displayLabel: String {
        switch self {
        case .notch:
            return "顶部刘海岛"
        case .edgeLeft:
            return "左侧圆环"
        case .edgeRight:
            return "右侧圆环"
        }
    }

    static func parse(_ raw: String?) -> HudSurfaceMode {
        guard let raw, let parsed = HudSurfaceMode(rawValue: raw) else {
            return .notch
        }
        return parsed
    }
}

// MARK: - NotchGeometry

struct NotchGeometry {
    static let notchCompactSize = NSSize(width: 280, height: 38)
    static let notchExpandedSize = NSSize(width: 448, height: 520)
    static let notchMinSize = NSSize(width: 220, height: 32)
    static let notchMaxSize = NSSize(width: 448, height: 520)

    static let edgeCompactSize = NSSize(width: 76, height: 360)
    static let edgeMinSize = NSSize(width: 64, height: 180)
    static let edgeMaxSize = NSSize(width: 460, height: 440)

    static let edgeLift: CGFloat = 3.0

    static func notchSize(expanded: Bool) -> NSSize {
        expanded ? notchExpandedSize : notchCompactSize
    }

    static func defaultSize(for mode: HudSurfaceMode) -> NSSize {
        switch mode {
        case .notch:
            return notchCompactSize
        case .edgeLeft, .edgeRight:
            return edgeCompactSize
        }
    }

    static func clampSize(
        _ requested: NSSize,
        for mode: HudSurfaceMode,
        within screenFrame: NSRect
    ) -> NSSize {
        let minSize: NSSize
        let maxSize: NSSize
        switch mode {
        case .notch:
            minSize = notchMinSize
            maxSize = notchMaxSize
        case .edgeLeft, .edgeRight:
            minSize = edgeMinSize
            maxSize = edgeMaxSize
        }

        let maxAllowedWidth = max(minSize.width, min(maxSize.width, screenFrame.width - 16))
        let maxAllowedHeight = max(minSize.height, min(maxSize.height, screenFrame.height - 16))

        let clampedWidth = min(max(requested.width, minSize.width), maxAllowedWidth)
        let clampedHeight = min(max(requested.height, minSize.height), maxAllowedHeight)
        return NSSize(width: round(clampedWidth), height: round(clampedHeight))
    }

    static func topSafeInset(for screen: NSScreen) -> CGFloat {
        let menuBarHeight = max(0, screen.frame.maxY - screen.visibleFrame.maxY)
        return max(screen.safeAreaInsets.top, menuBarHeight)
    }

    static func frame(
        for mode: HudSurfaceMode,
        requestedSize: NSSize,
        screenFrame: NSRect,
        visibleFrame: NSRect,
        topSafeInset: CGFloat
    ) -> NSRect {
        let clamped = clampSize(requestedSize, for: mode, within: screenFrame)
        switch mode {
        case .notch:
            let x = round(screenFrame.midX - clamped.width / 2.0)
            let notchFloor = min(max(0, topSafeInset), notchCompactSize.height)
            let effectiveHeight = max(clamped.height, notchFloor)
            let topAnchorY = screenFrame.maxY
            let y = round(topAnchorY - effectiveHeight)
            return NSRect(x: x, y: y, width: clamped.width, height: effectiveHeight)

        case .edgeLeft:
            let x = round(visibleFrame.minX + edgeLift)
            let centeredY = round(visibleFrame.midY - clamped.height / 2.0)
            let minY = visibleFrame.minY + edgeLift
            let maxY = max(minY, visibleFrame.maxY - clamped.height - edgeLift)
            let y = round(min(max(centeredY, minY), maxY))
            return NSRect(x: x, y: y, width: clamped.width, height: clamped.height)

        case .edgeRight:
            let x = round(visibleFrame.maxX - clamped.width - edgeLift)
            let centeredY = round(visibleFrame.midY - clamped.height / 2.0)
            let minY = visibleFrame.minY + edgeLift
            let maxY = max(minY, visibleFrame.maxY - clamped.height - edgeLift)
            let y = round(min(max(centeredY, minY), maxY))
            return NSRect(x: x, y: y, width: clamped.width, height: clamped.height)
        }
    }

    static func frame(
        for mode: HudSurfaceMode,
        requestedSize: NSSize,
        on screen: NSScreen?
    ) -> NSRect {
        if let targetScreen = screen ?? NSScreen.screens.first ?? NSScreen.main {
            return frame(
                for: mode,
                requestedSize: requestedSize,
                screenFrame: targetScreen.frame,
                visibleFrame: targetScreen.visibleFrame,
                topSafeInset: topSafeInset(for: targetScreen)
            )
        }
        let fallbackScreen = NSRect(x: 0, y: 0, width: 1440, height: 900)
        let fallbackVisible = NSRect(x: 0, y: 64, width: 1440, height: 798)
        return frame(
            for: mode,
            requestedSize: requestedSize,
            screenFrame: fallbackScreen,
            visibleFrame: fallbackVisible,
            topSafeInset: 38
        )
    }

    static func verifySelf() -> Bool {
        let mbpScreen = NSRect(x: 0, y: 0, width: 1512, height: 982)
        let mbpVisible = NSRect(x: 0, y: 64, width: 1512, height: 880)

        let notchCompact = frame(
            for: .notch,
            requestedSize: notchCompactSize,
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        guard notchCompact.width == 280,
            notchCompact.height == 38,
            notchCompact.midX == mbpScreen.midX,
            notchCompact.maxY == mbpScreen.maxY
        else {
            return false
        }

        let notchExpanded = frame(
            for: .notch,
            requestedSize: notchSize(expanded: true),
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        guard notchExpanded.width == 448,
            notchExpanded.height == 520,
            notchExpanded.midX == mbpScreen.midX,
            notchExpanded.maxY == mbpScreen.maxY
        else {
            return false
        }

        let notchClamped = frame(
            for: .notch,
            requestedSize: NSSize(width: 900, height: 900),
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        guard notchClamped.width == 448,
            notchClamped.height == 520,
            notchClamped.midX == mbpScreen.midX,
            notchClamped.maxY == mbpScreen.maxY
        else {
            return false
        }

        let notchFloor = frame(
            for: .notch,
            requestedSize: NSSize(width: 280, height: 32),
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        guard notchFloor.width == 280,
            notchFloor.height == 38,
            notchFloor.midX == mbpScreen.midX,
            notchFloor.maxY == mbpScreen.maxY
        else {
            return false
        }

        let edgeLeftCollapsed = frame(
            for: .edgeLeft,
            requestedSize: edgeCompactSize,
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        guard edgeLeftCollapsed.minX == edgeLift,
            edgeLeftCollapsed.width == 76,
            edgeLeftCollapsed.height == 360,
            edgeLeftCollapsed.midY == mbpVisible.midY
        else {
            return false
        }

        let edgeLeftExpanded = frame(
            for: .edgeLeft,
            requestedSize: edgeMaxSize,
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        guard edgeLeftExpanded.minX == edgeLift,
            edgeLeftExpanded.width == 460,
            edgeLeftExpanded.height == 440
        else {
            return false
        }

        let edgeRightCollapsed = frame(
            for: .edgeRight,
            requestedSize: edgeCompactSize,
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        guard edgeRightCollapsed.maxX == mbpVisible.maxX - edgeLift,
            edgeRightCollapsed.width == 76,
            edgeRightCollapsed.height == 360,
            edgeRightCollapsed.midY == mbpVisible.midY
        else {
            return false
        }

        let edgeRightExpanded = frame(
            for: .edgeRight,
            requestedSize: NSSize(width: 800, height: 800),
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        guard edgeRightExpanded.maxX == mbpVisible.maxX - edgeLift,
            edgeRightExpanded.width == 460,
            edgeRightExpanded.height == 440
        else {
            return false
        }

        let secondaryScreen = NSRect(x: 1512, y: 0, width: 1920, height: 1080)
        let secondaryVisible = NSRect(x: 1512, y: 40, width: 1920, height: 1015)
        let secondaryNotch = frame(
            for: .notch,
            requestedSize: notchCompactSize,
            screenFrame: secondaryScreen,
            visibleFrame: secondaryVisible,
            topSafeInset: 25
        )
        guard secondaryNotch.midX == secondaryScreen.midX,
            secondaryNotch.maxY == secondaryScreen.maxY
        else {
            return false
        }

        return true
    }
}

// MARK: - TongjiOverlayPanel

final class TongjiOverlayPanel: NSPanel {
    var allowsKeyboardInput: Bool = false

    override var canBecomeKey: Bool {
        allowsKeyboardInput
    }

    override var canBecomeMain: Bool {
        false
    }

    init(contentRect: NSRect) {
        super.init(
            contentRect: contentRect,
            styleMask: [.borderless, .nonactivatingPanel],
            backing: .buffered,
            defer: false
        )
        level = NSWindow.Level(rawValue: Int(CGWindowLevelForKey(.statusWindow)) + 1)
        collectionBehavior = [
            .canJoinAllSpaces,
            .stationary,
            .fullScreenAuxiliary,
            .ignoresCycle,
        ]
        isOpaque = false
        backgroundColor = .clear
        hasShadow = false
        hidesOnDeactivate = false
        isMovableByWindowBackground = false
        isReleasedWhenClosed = false
        animationBehavior = .none
    }

    func applyLayout(mode: HudSurfaceMode, size: NSSize, animated: Bool) {
        let targetFrame = NotchGeometry.frame(
            for: mode,
            requestedSize: size,
            on: NSScreen.screens.first ?? NSScreen.main
        )
        guard !frame.equalTo(targetFrame) else {
            return
        }
        if animated {
            NSAnimationContext.runAnimationGroup { context in
                context.duration = 0.22
                context.timingFunction = CAMediaTimingFunction(
                    controlPoints: 0.2,
                    0.8,
                    0.2,
                    1.0
                )
                self.animator().setFrame(targetFrame, display: true)
            }
        } else {
            setFrame(targetFrame, display: true, animate: false)
        }
    }

    func setKeyboardFocus(enabled: Bool) {
        allowsKeyboardInput = enabled
        if enabled {
            makeKey()
        } else if isKeyWindow {
            resignKey()
        }
    }
}

// MARK: - LocalEngineManager

private final class SendableBox<Value>: @unchecked Sendable {
    var value: Value
    init(_ value: Value) {
        self.value = value
    }
}

final class LocalEngineManager: @unchecked Sendable {
    let port: Int
    let repoRoot: URL?
    let databasePath: String

    private let lock = NSLock()
    private var serverProcess: Process?
    private let workerQueue = DispatchQueue(
        label: "cn.edu.tongji.campus-hud.local-engine",
        qos: .userInitiated
    )
    private let baseEnvironment: [String: String]

    init(environment: [String: String] = ProcessInfo.processInfo.environment) {
        self.baseEnvironment = environment
        if let rawPort = environment["TONGJI_HUD_PORT"],
            let parsedPort = Int(rawPort),
            (1024...65535).contains(parsedPort)
        {
            self.port = parsedPort
        } else {
            self.port = AppConstants.defaultPort
        }

        if let rawDb = environment["TONGJI_HUD_DB"], !rawDb.isEmpty {
            let expanded = (rawDb as NSString).expandingTildeInPath
            self.databasePath = URL(fileURLWithPath: expanded).standardizedFileURL.path
        } else {
            let homeDir = FileManager.default.homeDirectoryForCurrentUser.path
            self.databasePath =
                "\(homeDir)/Library/Application Support/TongjiHUD/campus_hud.db"
        }

        self.repoRoot = LocalEngineManager.discoverRepoRoot(environment: environment)
    }

    var baseURL: URL {
        URL(string: "http://127.0.0.1:\(port)")!
    }

    var healthURL: URL {
        URL(string: "http://127.0.0.1:\(port)/api/v1/health")!
    }

    func url(forRoute path: String) -> URL {
        let normalized = path.hasPrefix("/") ? path : "/\(path)"
        return URL(string: "http://127.0.0.1:\(port)\(normalized)") ?? baseURL
    }

    static func discoverRepoRoot(environment: [String: String]) -> URL? {
        let fileManager = FileManager.default
        if let configured = environment["TONGJI_HUD_REPO"], !configured.isEmpty {
            let expanded = (configured as NSString).expandingTildeInPath
            let candidate = URL(fileURLWithPath: expanded, isDirectory: true)
            if hasBackendMarker(at: candidate, fileManager: fileManager) {
                return candidate
            }
        }

        let searchAnchors: [URL] = [
            Bundle.main.bundleURL,
            URL(fileURLWithPath: fileManager.currentDirectoryPath, isDirectory: true),
        ]
        for anchor in searchAnchors {
            var cursor = anchor.standardizedFileURL
            for _ in 0..<8 {
                if hasBackendMarker(at: cursor, fileManager: fileManager) {
                    return cursor
                }
                let parent = cursor.deletingLastPathComponent()
                if parent.path == cursor.path {
                    break
                }
                cursor = parent
            }
        }
        return nil
    }

    private static func hasBackendMarker(at directory: URL, fileManager: FileManager) -> Bool {
        let mainPy = directory
            .appendingPathComponent("backend", isDirectory: true)
            .appendingPathComponent("app", isDirectory: true)
            .appendingPathComponent("main.py", isDirectory: false)
        return fileManager.fileExists(atPath: mainPy.path)
    }

    private static func resolveUvExecutable(environment: [String: String]) -> String? {
        let fileManager = FileManager.default
        var candidates: [String] = []
        if let pathValue = environment["PATH"] {
            for dir in pathValue.split(separator: ":") {
                candidates.append("\(dir)/uv")
            }
        }
        let homeDir = fileManager.homeDirectoryForCurrentUser.path
        candidates.append(contentsOf: [
            "\(homeDir)/.local/bin/uv",
            "/opt/homebrew/bin/uv",
            "/usr/local/bin/uv",
            "/usr/bin/uv",
        ])
        for candidate in candidates {
            if fileManager.isExecutableFile(atPath: candidate) {
                return candidate
            }
        }
        return nil
    }

    private func buildChildEnvironment() -> [String: String] {
        var env = baseEnvironment
        let homeDir = FileManager.default.homeDirectoryForCurrentUser.path
        let extraPaths = [
            "\(homeDir)/.local/bin",
            "/opt/homebrew/bin",
            "/usr/local/bin",
            "/usr/bin",
            "/bin",
        ]
        let existingPath = env["PATH"] ?? ""
        let existingParts = Set(existingPath.split(separator: ":").map(String.init))
        let missingParts = extraPaths.filter { !existingParts.contains($0) }
        if existingPath.isEmpty {
            env["PATH"] = extraPaths.joined(separator: ":")
        } else if !missingParts.isEmpty {
            env["PATH"] = ([existingPath] + missingParts).joined(separator: ":")
        }
        if env["DATABASE_URL"] == nil || env["DATABASE_URL"]?.isEmpty == true {
            env["DATABASE_URL"] = "sqlite+pysqlite:///\(databasePath)"
        }
        return env
    }

    func isHealthy(timeout: TimeInterval = 1.0) -> Bool {
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = timeout
        config.timeoutIntervalForResource = timeout
        let session = URLSession(configuration: config)
        defer { session.invalidateAndCancel() }

        let semaphore = DispatchSemaphore(value: 0)
        let okBox = SendableBox(false)

        var request = URLRequest(url: healthURL)
        request.httpMethod = "GET"
        request.cachePolicy = .reloadIgnoringLocalAndRemoteCacheData

        let task = session.dataTask(with: request) { _, response, error in
            if error == nil, let http = response as? HTTPURLResponse, http.statusCode == 200 {
                okBox.value = true
            }
            semaphore.signal()
        }
        task.resume()
        _ = semaphore.wait(timeout: .now() + timeout + 0.25)
        return okBox.value
    }

    private func runOneShotCommand(
        executablePath: String,
        arguments: [String],
        environment: [String: String],
        logHandle: FileHandle?
    ) -> Int32 {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: executablePath)
        process.arguments = arguments
        process.environment = environment
        process.standardOutput = logHandle ?? FileHandle.nullDevice
        process.standardError = logHandle ?? FileHandle.nullDevice
        do {
            try process.run()
            process.waitUntilExit()
            return process.terminationStatus
        } catch {
            return -1
        }
    }

    private func openEngineLogHandle() -> FileHandle? {
        let fileManager = FileManager.default
        let logsDir = fileManager.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Logs/TongjiHUD", isDirectory: true)
        do {
            try fileManager.createDirectory(at: logsDir, withIntermediateDirectories: true)
            let logURL = logsDir.appendingPathComponent("engine.log", isDirectory: false)
            if !fileManager.fileExists(atPath: logURL.path) {
                fileManager.createFile(atPath: logURL.path, contents: nil)
            }
            let handle = try FileHandle(forWritingTo: logURL)
            try handle.seekToEnd()
            return handle
        } catch {
            return nil
        }
    }

    func ensureRunning(
        timeoutSeconds: TimeInterval = 15.0,
        completion: @escaping @MainActor @Sendable (Bool) -> Void
    ) {
        let deliver: @Sendable (Bool) -> Void = { healthy in
            DispatchQueue.main.async {
                MainActor.assumeIsolated {
                    completion(healthy)
                }
            }
        }

        workerQueue.async { [weak self] in
            guard let self else {
                deliver(false)
                return
            }

            if self.isHealthy(timeout: 0.8) {
                deliver(true)
                return
            }

            guard let repoRoot = self.repoRoot,
                let uvPath = LocalEngineManager.resolveUvExecutable(environment: self.baseEnvironment)
            else {
                deliver(false)
                return
            }

            let fileManager = FileManager.default
            let dbURL = URL(fileURLWithPath: self.databasePath)
            let dbParent = dbURL.deletingLastPathComponent()
            try? fileManager.createDirectory(at: dbParent, withIntermediateDirectories: true)

            let childEnv = self.buildChildEnvironment()
            let backendDir = repoRoot.appendingPathComponent("backend", isDirectory: true).path
            let logHandle = self.openEngineLogHandle()

            if !fileManager.fileExists(atPath: self.databasePath) {
                _ = self.runOneShotCommand(
                    executablePath: uvPath,
                    arguments: ["--directory", backendDir, "run", "alembic", "upgrade", "head"],
                    environment: childEnv,
                    logHandle: logHandle
                )
                _ = self.runOneShotCommand(
                    executablePath: uvPath,
                    arguments: [
                        "--directory",
                        backendDir,
                        "run",
                        "python",
                        "-m",
                        "app.cli",
                        "seed",
                        "--with-demo-data",
                    ],
                    environment: childEnv,
                    logHandle: logHandle
                )
            }

            let uvicorn = Process()
            uvicorn.executableURL = URL(fileURLWithPath: uvPath)
            uvicorn.arguments = [
                "--directory",
                backendDir,
                "run",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "\(self.port)",
            ]
            uvicorn.environment = childEnv
            uvicorn.standardOutput = logHandle ?? FileHandle.nullDevice
            uvicorn.standardError = logHandle ?? FileHandle.nullDevice

            do {
                try uvicorn.run()
            } catch {
                deliver(false)
                return
            }

            self.lock.lock()
            self.serverProcess = uvicorn
            self.lock.unlock()

            let deadline = Date().addingTimeInterval(timeoutSeconds)
            var healthy = false
            while Date() < deadline {
                if !uvicorn.isRunning {
                    break
                }
                if self.isHealthy(timeout: 0.7) {
                    healthy = true
                    break
                }
                Thread.sleep(forTimeInterval: 0.25)
            }

            deliver(healthy)
        }
    }

    func stop() {
        lock.lock()
        let runningProcess = serverProcess
        serverProcess = nil
        lock.unlock()

        guard let process = runningProcess, process.isRunning else {
            return
        }
        process.terminate()
        let deadline = Date().addingTimeInterval(1.5)
        while process.isRunning && Date() < deadline {
            Thread.sleep(forTimeInterval: 0.05)
        }
        if process.isRunning {
            kill(process.processIdentifier, SIGKILL)
        }
    }
}

// MARK: - WKWebView JS Bridge

protocol HudBridgeDelegate: AnyObject {
    func handleResize(width: CGFloat, height: CGFloat, mode: HudSurfaceMode?)
    func handleHudHoverChanged(expanded: Bool)
    func handleSetKeyboardFocus(enabled: Bool)
    func handleOpenRoute(path: String)
    func handleOpenExternal(urlString: String)
    func handleOpenTongjiAuth()
    func handleToggleHud()
    func handleSetMode(mode: HudSurfaceMode)
    func handleOpenQuickAsk(question: String, contextLabel: String)
}

final class HudScriptBridge: NSObject, WKScriptMessageHandler {
    weak var delegate: HudBridgeDelegate?

    init(delegate: HudBridgeDelegate) {
        self.delegate = delegate
        super.init()
    }

    func userContentController(
        _ userContentController: WKUserContentController,
        didReceive message: WKScriptMessage
    ) {
        guard message.name == AppConstants.bridgeHandlerName,
            let payload = message.body as? [String: Any],
            let action = payload["action"] as? String
        else {
            return
        }

        switch action {
        case "resize":
            let width = (payload["width"] as? NSNumber)?.doubleValue
            let height = (payload["height"] as? NSNumber)?.doubleValue
            let mode = (payload["mode"] as? String).flatMap(HudSurfaceMode.init(rawValue:))
            if let width, let height {
                delegate?.handleResize(
                    width: CGFloat(width),
                    height: CGFloat(height),
                    mode: mode
                )
            }

        case "hudHoverChanged":
            if let expanded = payload["expanded"] as? Bool {
                delegate?.handleHudHoverChanged(expanded: expanded)
            }

        case "setKeyboardFocus":
            if let enabled = payload["enabled"] as? Bool {
                delegate?.handleSetKeyboardFocus(enabled: enabled)
            }

        case "openRoute":
            if let path = payload["path"] as? String {
                delegate?.handleOpenRoute(path: path)
            }

        case "openExternal":
            if let urlString = payload["url"] as? String {
                delegate?.handleOpenExternal(urlString: urlString)
            }

        case "openTongjiAuth":
            delegate?.handleOpenTongjiAuth()

        case "toggleHud":
            delegate?.handleToggleHud()

        case "setMode":
            if let rawMode = payload["mode"] as? String,
                let mode = HudSurfaceMode(rawValue: rawMode)
            {
                delegate?.handleSetMode(mode: mode)
            }

        case "openQuickAsk":
            if let question = payload["question"] as? String {
                let contextLabel = (payload["contextLabel"] as? String) ?? ""
                delegate?.handleOpenQuickAsk(question: question, contextLabel: contextLabel)
            }

        default:
            break
        }
    }
}

// MARK: - StatusBarMenu & Application Delegate

final class TongjiAppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate,
    WKNavigationDelegate, HudBridgeDelegate
{
    private let engine = LocalEngineManager()
    private var hudMode: HudSurfaceMode = .notch
    private var hudSize: NSSize = NotchGeometry.notchCompactSize
    private var isHudExpanded = false
    private var isHudVisible = true
    private var engineReady = false
    private var workbenchLoaded = false
    private var pendingAuthDispatch = false
    private var pendingQuickAsk: (question: String, contextLabel: String)?

    private var bridge: HudScriptBridge?
    private var overlayPanel: TongjiOverlayPanel?
    private var hudWebView: WKWebView?
    private var workbenchWindow: NSWindow?
    private var workbenchWebView: WKWebView?
    private var statusItem: NSStatusItem?
    private var hudModeMenuItem: NSMenuItem?

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        setupMainMenu()

        let scriptBridge = HudScriptBridge(delegate: self)
        self.bridge = scriptBridge

        setupWorkbenchWindow(bridge: scriptBridge)
        setupOverlayPanel(bridge: scriptBridge)
        setupStatusBarMenu()

        NotificationCenter.default.addObserver(
            self,
            selector: #selector(handleScreenParametersDidChange(_:)),
            name: NSApplication.didChangeScreenParametersNotification,
            object: nil
        )

        workbenchWindow?.makeKeyAndOrderFront(nil)
        overlayPanel?.orderFrontRegardless()
        NSApp.activate(ignoringOtherApps: true)

        loadBootPlaceholder()
        engine.ensureRunning { [weak self] healthy in
            guard let self else { return }
            self.engineReady = healthy
            if healthy {
                self.loadPrimarySurfaces()
            } else {
                self.loadUnavailablePlaceholder()
            }
        }
    }

    func applicationShouldHandleReopen(
        _ sender: NSApplication,
        hasVisibleWindows flag: Bool
    ) -> Bool {
        if !flag {
            showWorkbenchWindow()
        }
        return true
    }

    func applicationWillTerminate(_ notification: Notification) {
        hudWebView?.configuration.userContentController.removeScriptMessageHandler(
            forName: AppConstants.bridgeHandlerName
        )
        workbenchWebView?.configuration.userContentController.removeScriptMessageHandler(
            forName: AppConstants.bridgeHandlerName
        )
        engine.stop()
    }

    // MARK: Window & Menu Construction

    private func makeWebViewConfiguration(bridge: HudScriptBridge) -> WKWebViewConfiguration {
        let controller = WKUserContentController()
        let flagScript = WKUserScript(
            source: AppConstants.desktopFlagUserScript,
            injectionTime: .atDocumentStart,
            forMainFrameOnly: true
        )
        controller.addUserScript(flagScript)
        controller.add(bridge, name: AppConstants.bridgeHandlerName)

        let config = WKWebViewConfiguration()
        config.userContentController = controller
        return config
    }

    private func setupWorkbenchWindow(bridge: HudScriptBridge) {
        let frame = NSRect(origin: .zero, size: AppConstants.workbenchSize)
        let window = NSWindow(
            contentRect: frame,
            styleMask: [
                .titled,
                .closable,
                .miniaturizable,
                .resizable,
                .fullSizeContentView,
            ],
            backing: .buffered,
            defer: false
        )
        window.title = AppConstants.appDisplayName
        window.appearance = NSAppearance(named: .darkAqua)
        window.titlebarAppearsTransparent = true
        window.titleVisibility = .hidden
        window.backgroundColor = AppConstants.workbenchBackground
        window.minSize = AppConstants.workbenchMinSize
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.center()

        let webView = WKWebView(
            frame: window.contentView?.bounds ?? frame,
            configuration: makeWebViewConfiguration(bridge: bridge)
        )
        webView.autoresizingMask = [.width, .height]
        webView.navigationDelegate = self
        webView.setValue(false, forKey: "drawsBackground")

        window.contentView = webView
        self.workbenchWindow = window
        self.workbenchWebView = webView
    }

    private func setupOverlayPanel(bridge: HudScriptBridge) {
        let initialFrame = NotchGeometry.frame(
            for: hudMode,
            requestedSize: hudSize,
            on: NSScreen.screens.first ?? NSScreen.main
        )
        let panel = TongjiOverlayPanel(contentRect: initialFrame)

        let webView = WKWebView(
            frame: NSRect(origin: .zero, size: initialFrame.size),
            configuration: makeWebViewConfiguration(bridge: bridge)
        )
        webView.autoresizingMask = [.width, .height]
        webView.navigationDelegate = self
        webView.setValue(false, forKey: "drawsBackground")
        webView.wantsLayer = true
        webView.layer?.backgroundColor = NSColor.clear.cgColor

        panel.contentView = webView
        self.overlayPanel = panel
        self.hudWebView = webView
    }

    private func setupStatusBarMenu() {
        let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let button = item.button {
            button.title = AppConstants.statusBarTitle
            if let symbol = NSImage(
                systemSymbolName: "graduationcap.fill",
                accessibilityDescription: AppConstants.appDisplayName
            ) {
                symbol.isTemplate = true
                button.image = symbol
                button.imagePosition = .imageLeading
            }
        }

        let menu = NSMenu(title: AppConstants.appDisplayName)

        let openWorkbenchItem = NSMenuItem(
            title: "打开同济工作台",
            action: #selector(menuOpenWorkbench(_:)),
            keyEquivalent: "1"
        )
        openWorkbenchItem.keyEquivalentModifierMask = [.command]
        openWorkbenchItem.target = self
        menu.addItem(openWorkbenchItem)

        let openStatsItem = NSMenuItem(
            title: "学业与校园统计",
            action: #selector(menuOpenStats(_:)),
            keyEquivalent: "2"
        )
        openStatsItem.keyEquivalentModifierMask = [.command]
        openStatsItem.target = self
        menu.addItem(openStatsItem)

        menu.addItem(.separator())

        let toggleHudItem = NSMenuItem(
            title: "显示 / 隐藏刘海悬浮 HUD",
            action: #selector(menuToggleHud(_:)),
            keyEquivalent: "h"
        )
        toggleHudItem.keyEquivalentModifierMask = [.command, .shift]
        toggleHudItem.target = self
        menu.addItem(toggleHudItem)

        let switchModeItem = NSMenuItem(
            title: "切换 HUD 形态：顶部刘海岛 / 左侧圆环 / 右侧圆环",
            action: #selector(menuCycleHudMode(_:)),
            keyEquivalent: ""
        )
        switchModeItem.target = self
        switchModeItem.toolTip = "当前形态：\(hudMode.displayLabel)"
        menu.addItem(switchModeItem)
        self.hudModeMenuItem = switchModeItem

        menu.addItem(.separator())

        let tongjiAuthItem = NSMenuItem(
            title: "同济统一身份认证登录",
            action: #selector(menuOpenTongjiAuth(_:)),
            keyEquivalent: ""
        )
        tongjiAuthItem.target = self
        menu.addItem(tongjiAuthItem)

        let openBrowserItem = NSMenuItem(
            title: "在浏览器中打开本地服务",
            action: #selector(menuOpenInBrowser(_:)),
            keyEquivalent: ""
        )
        openBrowserItem.target = self
        menu.addItem(openBrowserItem)

        menu.addItem(.separator())

        let quitItem = NSMenuItem(
            title: "退出同济校园 HUD",
            action: #selector(menuQuitApp(_:)),
            keyEquivalent: "q"
        )
        quitItem.keyEquivalentModifierMask = [.command]
        quitItem.target = self
        menu.addItem(quitItem)

        item.menu = menu
        self.statusItem = item
    }

    private func setupMainMenu() {
        let mainMenu = NSMenu()

        let appMenuItem = NSMenuItem()
        let appMenu = NSMenu()
        let hideItem = NSMenuItem(
            title: "隐藏同济校园 HUD",
            action: #selector(NSApplication.hide(_:)),
            keyEquivalent: "h"
        )
        appMenu.addItem(hideItem)
        appMenu.addItem(.separator())
        let quitItem = NSMenuItem(
            title: "退出同济校园 HUD",
            action: #selector(NSApplication.terminate(_:)),
            keyEquivalent: "q"
        )
        appMenu.addItem(quitItem)
        appMenuItem.submenu = appMenu
        mainMenu.addItem(appMenuItem)

        let editMenuItem = NSMenuItem()
        let editMenu = NSMenu(title: "编辑")
        editMenu.addItem(
            NSMenuItem(title: "撤销", action: Selector(("undo:")), keyEquivalent: "z")
        )
        editMenu.addItem(
            NSMenuItem(title: "重做", action: Selector(("redo:")), keyEquivalent: "Z")
        )
        editMenu.addItem(.separator())
        editMenu.addItem(
            NSMenuItem(title: "剪切", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        )
        editMenu.addItem(
            NSMenuItem(title: "拷贝", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        )
        editMenu.addItem(
            NSMenuItem(title: "粘贴", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        )
        editMenu.addItem(
            NSMenuItem(
                title: "全选",
                action: #selector(NSText.selectAll(_:)),
                keyEquivalent: "a"
            )
        )
        editMenuItem.submenu = editMenu
        mainMenu.addItem(editMenuItem)

        NSApp.mainMenu = mainMenu
    }

    // MARK: Surface Loading

    private func loadBootPlaceholder() {
        let html = """
        <!doctype html>
        <html lang="zh-CN">
        <head>
        <meta charset="utf-8" />
        <style>
          html, body {
            margin: 0; padding: 0; width: 100%; height: 100%;
            background: #282828; color: #f5f5f7;
            font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", sans-serif;
            display: flex; align-items: center; justify-content: center;
          }
          .card {
            background: rgba(255,255,255,0.05);
            border: 1px solid rgba(255,255,255,0.12);
            border-radius: 16px;
            padding: 24px 28px;
            max-width: 420px;
            text-align: center;
          }
          .title { font-size: 16px; font-weight: 600; margin-bottom: 8px; }
          .sub { font-size: 13px; color: #98989d; line-height: 1.5; }
        </style>
        </head>
        <body>
          <div class="card">
            <div class="title">同济校园 HUD 启动中</div>
            <div class="sub">正在连接本机服务 127.0.0.1:\(engine.port)...</div>
          </div>
        </body>
        </html>
        """
        workbenchWebView?.loadHTMLString(html, baseURL: nil)
    }

    private func loadUnavailablePlaceholder() {
        let html = """
        <!doctype html>
        <html lang="zh-CN">
        <head>
        <meta charset="utf-8" />
        <style>
          html, body {
            margin: 0; padding: 0; width: 100%; height: 100%;
            background: #282828; color: #f5f5f7;
            font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", sans-serif;
            display: flex; align-items: center; justify-content: center;
          }
          .card {
            background: rgba(255,255,255,0.05);
            border: 1px solid rgba(255,255,255,0.12);
            border-radius: 16px;
            padding: 24px 28px;
            max-width: 480px;
          }
          .title { font-size: 16px; font-weight: 600; margin-bottom: 8px; color: #ffd23f; }
          .sub { font-size: 13px; color: #98989d; line-height: 1.6; }
          code {
            display: block; margin-top: 12px; padding: 10px 12px;
            background: rgba(0,0,0,0.35); border-radius: 8px;
            font-family: ui-monospace, SFMono-Regular, monospace; font-size: 12px; color: #f5f5f7;
          }
        </style>
        </head>
        <body>
          <div class="card">
            <div class="title">本机后端尚未就绪</div>
            <div class="sub">
              未能检测到 127.0.0.1:\(engine.port) 健康状态。请确认 uv 与仓库目录配置正确，或通过启动脚本运行：
            </div>
            <code>bash scripts/run_tongji_hud_app.sh</code>
          </div>
        </body>
        </html>
        """
        workbenchWebView?.loadHTMLString(html, baseURL: nil)
    }

    private func loadPrimarySurfaces() {
        workbenchWebView?.load(URLRequest(url: engine.url(forRoute: "/workbench")))
        hudWebView?.load(URLRequest(url: engine.url(forRoute: "/hud")))
    }

    private func showWorkbenchWindow() {
        NSApp.activate(ignoringOtherApps: true)
        workbenchWindow?.makeKeyAndOrderFront(nil)
    }

    private func isAllowedInternalRoute(_ path: String) -> Bool {
        guard path.hasPrefix("/"), !path.hasPrefix("//") else {
            return false
        }
        let basePath = path.split(separator: "?", maxSplits: 1).first.map(String.init) ?? path
        return AppConstants.allowedRoutePrefixes.contains { prefix in
            basePath == prefix || basePath.hasPrefix("\(prefix)/")
        }
    }

    private func navigateWorkbench(to path: String) {
        let safePath = isAllowedInternalRoute(path) ? path : "/workbench"
        showWorkbenchWindow()
        guard engineReady else { return }
        workbenchWebView?.load(URLRequest(url: engine.url(forRoute: safePath)))
    }

    private func dispatchAuthModalEvent() {
        let script = "window.dispatchEvent(new CustomEvent('tongji-hud:open-auth'));"
        workbenchWebView?.evaluateJavaScript(script, completionHandler: nil)
    }

    private func dispatchQuickAskEvent(question: String, contextLabel: String) {
        let detail: [String: String] = [
            "question": question,
            "contextLabel": contextLabel,
        ]
        guard let jsonData = try? JSONSerialization.data(withJSONObject: detail),
            let jsonLiteral = String(data: jsonData, encoding: .utf8)
        else {
            return
        }
        let script = "window.dispatchEvent(new CustomEvent('tongji-hud:open-quick-ask', { detail: \(jsonLiteral) }));"
        workbenchWebView?.evaluateJavaScript(script, completionHandler: nil)
    }

    private func dispatchHudModeEvent(_ mode: HudSurfaceMode) {
        let detail: [String: String] = ["mode": mode.rawValue]
        guard let jsonData = try? JSONSerialization.data(withJSONObject: detail),
            let jsonLiteral = String(data: jsonData, encoding: .utf8)
        else {
            return
        }
        let script = "window.dispatchEvent(new CustomEvent('tongji-hud:mode-change', { detail: \(jsonLiteral) }));"
        hudWebView?.evaluateJavaScript(script, completionHandler: nil)
    }

    // MARK: HudBridgeDelegate

    func handleResize(width: CGFloat, height: CGFloat, mode: HudSurfaceMode?) {
        if let mode {
            hudMode = mode
            hudModeMenuItem?.toolTip = "当前形态：\(mode.displayLabel)"
        }
        if hudMode == .notch {
            isHudExpanded = width > NotchGeometry.notchCompactSize.width
                || height > NotchGeometry.notchCompactSize.height
        }
        hudSize = NSSize(width: width, height: height)
        overlayPanel?.applyLayout(mode: hudMode, size: hudSize, animated: true)
    }

    func handleHudHoverChanged(expanded: Bool) {
        isHudExpanded = expanded
        guard hudMode == .notch else {
            return
        }
        hudSize = NotchGeometry.notchSize(expanded: expanded)
        overlayPanel?.applyLayout(mode: .notch, size: hudSize, animated: true)
    }

    func handleSetKeyboardFocus(enabled: Bool) {
        overlayPanel?.setKeyboardFocus(enabled: enabled)
    }

    func handleOpenRoute(path: String) {
        navigateWorkbench(to: path)
    }

    func handleOpenExternal(urlString: String) {
        guard let url = URL(string: urlString),
            let scheme = url.scheme?.lowercased(),
            scheme == "https" || scheme == "http"
        else {
            return
        }
        NSWorkspace.shared.open(url)
    }

    func handleOpenTongjiAuth() {
        showWorkbenchWindow()
        if workbenchLoaded {
            dispatchAuthModalEvent()
        } else {
            pendingAuthDispatch = true
            if engineReady {
                workbenchWebView?.load(URLRequest(url: engine.url(forRoute: "/workbench")))
            }
        }
    }

    func handleToggleHud() {
        isHudVisible.toggle()
        if isHudVisible {
            overlayPanel?.applyLayout(mode: hudMode, size: hudSize, animated: false)
            overlayPanel?.orderFrontRegardless()
        } else {
            overlayPanel?.setKeyboardFocus(enabled: false)
            overlayPanel?.orderOut(nil)
        }
    }

    func handleSetMode(mode: HudSurfaceMode) {
        hudMode = mode
        isHudExpanded = false
        hudSize = NotchGeometry.defaultSize(for: mode)
        hudModeMenuItem?.toolTip = "当前形态：\(mode.displayLabel)"
        overlayPanel?.applyLayout(mode: hudMode, size: hudSize, animated: true)
        dispatchHudModeEvent(mode)
    }

    func handleOpenQuickAsk(question: String, contextLabel: String) {
        showWorkbenchWindow()
        if workbenchLoaded {
            dispatchQuickAskEvent(question: question, contextLabel: contextLabel)
        } else {
            pendingQuickAsk = (question: question, contextLabel: contextLabel)
            if engineReady {
                workbenchWebView?.load(URLRequest(url: engine.url(forRoute: "/workbench")))
            }
        }
    }

    // MARK: WKNavigationDelegate

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard webView === workbenchWebView else { return }
        if webView.url?.host == "127.0.0.1" || webView.url?.host == "localhost" {
            workbenchLoaded = true
            if pendingAuthDispatch {
                pendingAuthDispatch = false
                dispatchAuthModalEvent()
            }
            if let quickAsk = pendingQuickAsk {
                pendingQuickAsk = nil
                dispatchQuickAskEvent(
                    question: quickAsk.question,
                    contextLabel: quickAsk.contextLabel
                )
            }
        }
    }

    func webView(
        _ webView: WKWebView,
        decidePolicyFor navigationAction: WKNavigationAction,
        decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
    ) {
        guard let url = navigationAction.request.url else {
            decisionHandler(.allow)
            return
        }
        let scheme = url.scheme?.lowercased() ?? ""
        if scheme == "about" {
            decisionHandler(.allow)
            return
        }
        guard scheme == "http" || scheme == "https" else {
            decisionHandler(.cancel)
            return
        }
        if url.host == "127.0.0.1" || url.host == "localhost" {
            decisionHandler(.allow)
            return
        }
        if navigationAction.navigationType == .linkActivated {
            NSWorkspace.shared.open(url)
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
    }

    // MARK: Menu & Screen Actions

    @objc private func handleScreenParametersDidChange(_ notification: Notification) {
        overlayPanel?.applyLayout(mode: hudMode, size: hudSize, animated: false)
    }

    @objc private func menuOpenWorkbench(_ sender: Any?) {
        navigateWorkbench(to: "/workbench")
    }

    @objc private func menuOpenStats(_ sender: Any?) {
        navigateWorkbench(to: "/stats")
    }

    @objc private func menuToggleHud(_ sender: Any?) {
        handleToggleHud()
    }

    @objc private func menuCycleHudMode(_ sender: Any?) {
        handleSetMode(mode: hudMode.next)
    }

    @objc private func menuOpenTongjiAuth(_ sender: Any?) {
        handleOpenTongjiAuth()
    }

    @objc private func menuOpenInBrowser(_ sender: Any?) {
        NSWorkspace.shared.open(engine.url(forRoute: "/workbench"))
    }

    @objc private func menuQuitApp(_ sender: Any?) {
        NSApp.terminate(nil)
    }
}

// MARK: - Headless Build Verification & Entrypoint

private struct VerifyBuildPayload: Encodable {
    let status: String
    let bundleId: String
    let components: [String]
    let defaultPort: Int

    enum CodingKeys: String, CodingKey {
        case status
        case bundleId = "bundle_id"
        case components
        case defaultPort = "default_port"
    }
}

private func runVerifyBuild() -> Never {
    guard NotchGeometry.verifySelf() else {
        fputs("NotchGeometry self-verification failed\n", stderr)
        exit(1)
    }

    let probeEngine = LocalEngineManager(environment: [:])
    guard probeEngine.port == AppConstants.defaultPort,
        probeEngine.healthURL.absoluteString == "http://127.0.0.1:\(AppConstants.defaultPort)/api/v1/health"
    else {
        fputs("LocalEngineManager default configuration verification failed\n", stderr)
        exit(1)
    }

    let payload = VerifyBuildPayload(
        status: "ok",
        bundleId: AppConstants.bundleIdentifier,
        components: [
            "TongjiOverlayPanel",
            "NotchGeometry",
            "LocalEngineManager",
            "StatusBarMenu",
        ],
        defaultPort: AppConstants.defaultPort
    )

    let encoder = JSONEncoder()
    encoder.outputFormatting = [.sortedKeys]
    guard let jsonData = try? encoder.encode(payload),
        let jsonString = String(data: jsonData, encoding: .utf8)
    else {
        fputs("Failed to serialize verify-build JSON\n", stderr)
        exit(1)
    }

    print(jsonString)
    exit(0)
}

if CommandLine.arguments.contains("--verify-build") {
    runVerifyBuild()
}

let app = NSApplication.shared
let appDelegate = TongjiAppDelegate()
app.delegate = appDelegate
app.run()
