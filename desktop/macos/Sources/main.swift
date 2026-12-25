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
        "/settings",
        "/stats",
        "/portal",
        "/chat",
        "/admin",
        "/organizer",
        "/hud",
    ]
    static let desktopFlagUserScript = "window.__TONGJI_HUD_DESKTOP__ = true;"
    static let hudEdgeSideDefaultsKey = "hudEdgeSide"
    static let edgeVerticalRatioDefaultsKey = "edgeVerticalRatio"
    static let overlayDragThreshold: CGFloat = 4.0
    static let overlaySnapDuration: TimeInterval = 0.16
    static let overlayShrinkDelay: TimeInterval = 0.15
}

enum HudSurfaceMode: String, CaseIterable {
    case notch = "notch"
    case edgeLeft = "edge-left"
    case edgeRight = "edge-right"

    /// Normalize runtime mode so the edge-only floating widget is always used.
    var effectiveEdgeMode: HudSurfaceMode {
        switch self {
        case .edgeLeft:
            return .edgeLeft
        case .edgeRight, .notch:
            return .edgeRight
        }
    }

    var next: HudSurfaceMode {
        switch effectiveEdgeMode {
        case .edgeLeft:
            return .edgeRight
        case .edgeRight, .notch:
            return .edgeLeft
        }
    }

    var displayLabel: String {
        switch effectiveEdgeMode {
        case .edgeLeft:
            return "左侧"
        case .edgeRight, .notch:
            return "右侧"
        }
    }

    static func parse(_ raw: String?) -> HudSurfaceMode {
        guard let raw, let parsed = HudSurfaceMode(rawValue: raw) else {
            return .edgeRight
        }
        return parsed.effectiveEdgeMode
    }
}

// MARK: - NotchGeometry

struct NotchGeometry {
    static let edgeCompactSize = NSSize(width: 192, height: 56)
    static let edgeExpandedSize = NSSize(width: 528, height: 464)
    static let edgeMinSize = NSSize(width: 140, height: 44)
    static let edgeMaxSize = NSSize(width: 540, height: 480)

    static let edgeLift: CGFloat = 4.0
    static let defaultVerticalRatio: CGFloat = 0.70
    static let minVerticalRatio: CGFloat = 0.10
    static let maxVerticalRatio: CGFloat = 0.90

    static func edgeSize(expanded: Bool) -> NSSize {
        expanded ? edgeExpandedSize : edgeCompactSize
    }

    static func defaultSize(for mode: HudSurfaceMode) -> NSSize {
        switch mode.effectiveEdgeMode {
        case .edgeLeft, .edgeRight, .notch:
            return edgeCompactSize
        }
    }

    static func clampVerticalRatio(_ ratio: CGFloat) -> CGFloat {
        guard ratio.isFinite else {
            return defaultVerticalRatio
        }
        return min(max(ratio, minVerticalRatio), maxVerticalRatio)
    }

    static func verticalRatio(for frame: NSRect, in visibleFrame: NSRect) -> CGFloat {
        guard visibleFrame.height > 0 else {
            return defaultVerticalRatio
        }
        let rawRatio = (frame.midY - visibleFrame.minY) / visibleFrame.height
        return clampVerticalRatio(rawRatio)
    }

    static func clampSize(
        _ requested: NSSize,
        for mode: HudSurfaceMode,
        within screenFrame: NSRect
    ) -> NSSize {
        _ = mode.effectiveEdgeMode
        let minSize = edgeMinSize
        let maxSize = edgeMaxSize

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
        verticalRatio: CGFloat = defaultVerticalRatio,
        screenFrame: NSRect,
        visibleFrame: NSRect,
        topSafeInset: CGFloat
    ) -> NSRect {
        _ = topSafeInset
        let resolvedMode = mode.effectiveEdgeMode
        let clamped = clampSize(requestedSize, for: resolvedMode, within: screenFrame)
        let ratio = clampVerticalRatio(verticalRatio)

        let centerY = visibleFrame.minY + visibleFrame.height * ratio
        let minY = visibleFrame.minY + edgeLift
        let maxY = max(minY, visibleFrame.maxY - clamped.height - edgeLift)
        let y = round(min(max(centerY - clamped.height / 2.0, minY), maxY))

        switch resolvedMode {
        case .edgeLeft:
            let x = round(visibleFrame.minX + edgeLift)
            return NSRect(x: x, y: y, width: clamped.width, height: clamped.height)

        case .edgeRight, .notch:
            let x = round(visibleFrame.maxX - clamped.width - edgeLift)
            return NSRect(x: x, y: y, width: clamped.width, height: clamped.height)
        }
    }

    static func frame(
        for mode: HudSurfaceMode,
        requestedSize: NSSize,
        verticalRatio: CGFloat = defaultVerticalRatio,
        on screen: NSScreen?
    ) -> NSRect {
        if let targetScreen = screen ?? NSScreen.screens.first ?? NSScreen.main {
            return frame(
                for: mode,
                requestedSize: requestedSize,
                verticalRatio: verticalRatio,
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
            verticalRatio: verticalRatio,
            screenFrame: fallbackScreen,
            visibleFrame: fallbackVisible,
            topSafeInset: 38
        )
    }

    static func verifySelf() -> Bool {
        guard HudSurfaceMode.parse(nil) == .edgeRight,
            HudSurfaceMode.parse("notch") == .edgeRight,
            HudSurfaceMode.parse("edge-left") == .edgeLeft,
            HudSurfaceMode.parse("edge-right") == .edgeRight,
            HudSurfaceMode.edgeRight.next == .edgeLeft,
            HudSurfaceMode.edgeLeft.next == .edgeRight
        else {
            return false
        }

        guard clampVerticalRatio(-0.5) == minVerticalRatio,
            clampVerticalRatio(0.05) == minVerticalRatio,
            clampVerticalRatio(0.70) == defaultVerticalRatio,
            clampVerticalRatio(0.99) == maxVerticalRatio,
            clampVerticalRatio(.nan) == defaultVerticalRatio
        else {
            return false
        }

        let mbpScreen = NSRect(x: 0, y: 0, width: 1512, height: 982)
        let mbpVisible = NSRect(x: 0, y: 64, width: 1512, height: 880)

        let edgeRightCompact = frame(
            for: .edgeRight,
            requestedSize: edgeCompactSize,
            verticalRatio: defaultVerticalRatio,
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        let expectedDefaultCenterY = mbpVisible.minY + mbpVisible.height * defaultVerticalRatio
        guard edgeRightCompact.width == 192,
            edgeRightCompact.height == 56,
            edgeRightCompact.maxX == mbpVisible.maxX - edgeLift,
            edgeRightCompact.midY == expectedDefaultCenterY
        else {
            return false
        }

        let roundTripRatio = verticalRatio(for: edgeRightCompact, in: mbpVisible)
        guard abs(roundTripRatio - defaultVerticalRatio) < 0.001 else {
            return false
        }

        // Runtime legacy `.notch` requests must gracefully map to `.edgeRight`.
        let legacyNotchMapped = frame(
            for: .notch,
            requestedSize: edgeCompactSize,
            verticalRatio: defaultVerticalRatio,
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        guard legacyNotchMapped.equalTo(edgeRightCompact) else {
            return false
        }

        let edgeRightExpanded = frame(
            for: .edgeRight,
            requestedSize: edgeExpandedSize,
            verticalRatio: defaultVerticalRatio,
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        guard edgeRightExpanded.width == 528,
            edgeRightExpanded.height == 464,
            edgeRightExpanded.maxX == mbpVisible.maxX - edgeLift,
            edgeRightExpanded.midY == expectedDefaultCenterY,
            edgeRightCompact.minY >= edgeRightExpanded.minY,
            edgeRightCompact.maxY <= edgeRightExpanded.maxY
        else {
            return false
        }

        let edgeLeftCompact = frame(
            for: .edgeLeft,
            requestedSize: edgeCompactSize,
            verticalRatio: 0.30,
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        let expectedLowerCenterY = mbpVisible.minY + mbpVisible.height * 0.30
        guard edgeLeftCompact.minX == mbpVisible.minX + edgeLift,
            edgeLeftCompact.width == 192,
            edgeLeftCompact.height == 56,
            edgeLeftCompact.midY == expectedLowerCenterY
        else {
            return false
        }

        let edgeLeftExpanded = frame(
            for: .edgeLeft,
            requestedSize: edgeExpandedSize,
            verticalRatio: 0.30,
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        guard edgeLeftExpanded.minX == mbpVisible.minX + edgeLift,
            edgeLeftExpanded.width == 528,
            edgeLeftExpanded.height == 464,
            edgeLeftExpanded.midY == expectedLowerCenterY
        else {
            return false
        }

        let bottomClampedExpanded = frame(
            for: .edgeRight,
            requestedSize: edgeExpandedSize,
            verticalRatio: 0.0,
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        guard bottomClampedExpanded.minY == mbpVisible.minY + edgeLift,
            bottomClampedExpanded.maxY <= mbpVisible.maxY - edgeLift
        else {
            return false
        }

        let topClampedExpanded = frame(
            for: .edgeRight,
            requestedSize: edgeExpandedSize,
            verticalRatio: 1.0,
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        guard topClampedExpanded.maxY == mbpVisible.maxY - edgeLift,
            topClampedExpanded.minY >= mbpVisible.minY + edgeLift
        else {
            return false
        }

        let oversized = frame(
            for: .edgeRight,
            requestedSize: NSSize(width: 900, height: 900),
            verticalRatio: defaultVerticalRatio,
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        guard oversized.width == edgeMaxSize.width,
            oversized.height == edgeMaxSize.height
        else {
            return false
        }

        let undersized = frame(
            for: .edgeLeft,
            requestedSize: NSSize(width: 40, height: 20),
            verticalRatio: defaultVerticalRatio,
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        guard undersized.width == edgeMinSize.width,
            undersized.height == edgeMinSize.height
        else {
            return false
        }

        let secondaryScreen = NSRect(x: 1512, y: 0, width: 1920, height: 1080)
        let secondaryVisible = NSRect(x: 1512, y: 40, width: 1920, height: 1015)
        let secondaryLeft = frame(
            for: .edgeLeft,
            requestedSize: edgeCompactSize,
            verticalRatio: defaultVerticalRatio,
            screenFrame: secondaryScreen,
            visibleFrame: secondaryVisible,
            topSafeInset: 25
        )
        let secondaryRight = frame(
            for: .edgeRight,
            requestedSize: edgeCompactSize,
            verticalRatio: defaultVerticalRatio,
            screenFrame: secondaryScreen,
            visibleFrame: secondaryVisible,
            topSafeInset: 25
        )
        guard secondaryLeft.minX == secondaryVisible.minX + edgeLift,
            secondaryRight.maxX == secondaryVisible.maxX - edgeLift
        else {
            return false
        }

        return true
    }
}

// MARK: - TongjiWorkbenchWindow

final class TongjiWorkbenchWindow: NSWindow {
    init(contentRect: NSRect) {
        super.init(
            contentRect: contentRect,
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
        title = AppConstants.appDisplayName
        appearance = NSAppearance(named: .darkAqua)
        titlebarAppearsTransparent = true
        titleVisibility = .hidden
        backgroundColor = AppConstants.workbenchBackground
        minSize = AppConstants.workbenchMinSize
        isReleasedWhenClosed = false
        isMovableByWindowBackground = false
        center()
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

    func applyLayout(
        mode: HudSurfaceMode,
        size: NSSize,
        verticalRatio: CGFloat = NotchGeometry.defaultVerticalRatio,
        on screen: NSScreen? = nil,
        animated: Bool,
        duration: TimeInterval = AppConstants.overlaySnapDuration
    ) {
        let targetScreen = screen ?? self.screen ?? NSScreen.screens.first ?? NSScreen.main
        let targetFrame = NotchGeometry.frame(
            for: mode,
            requestedSize: size,
            verticalRatio: verticalRatio,
            on: targetScreen
        )
        guard !frame.equalTo(targetFrame) else {
            return
        }
        if animated {
            NSAnimationContext.runAnimationGroup { context in
                context.duration = duration
                context.timingFunction = CAMediaTimingFunction(
                    controlPoints: 0.16,
                    1.0,
                    0.3,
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
    func handleStartWindowDrag()
    func handleToggleWindowZoom()
    func handleStartOverlayDrag()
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
            let mode = (payload["mode"] as? String)
                .flatMap(HudSurfaceMode.init(rawValue:))?
                .effectiveEdgeMode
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
                let mode = HudSurfaceMode(rawValue: rawMode)?.effectiveEdgeMode
            {
                delegate?.handleSetMode(mode: mode)
            }

        case "openQuickAsk":
            if let question = payload["question"] as? String {
                let contextLabel = (payload["contextLabel"] as? String) ?? ""
                delegate?.handleOpenQuickAsk(question: question, contextLabel: contextLabel)
            }

        case "startWindowDrag":
            delegate?.handleStartWindowDrag()

        case "toggleWindowZoom":
            delegate?.handleToggleWindowZoom()

        case "startOverlayDrag":
            delegate?.handleStartOverlayDrag()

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
    private var hudMode: HudSurfaceMode = .edgeRight
    private var edgeVerticalRatio: CGFloat = NotchGeometry.defaultVerticalRatio
    private var hudSize: NSSize = NotchGeometry.edgeCompactSize
    private var isHudExpanded = false
    private var isHudVisible = true
    private var engineReady = false
    private var workbenchLoaded = false
    private var pendingAuthDispatch = false
    private var pendingQuickAsk: (question: String, contextLabel: String)?

    private var bridge: HudScriptBridge?
    private var overlayPanel: TongjiOverlayPanel?
    private var hudWebView: WKWebView?
    private var workbenchWindow: TongjiWorkbenchWindow?
    private var workbenchWebView: WKWebView?
    private var statusItem: NSStatusItem?
    private var hudModeMenuItem: NSMenuItem?

    private var mouseDownMonitor: Any?
    private var keyDownMonitor: Any?
    private var overlayDragMonitor: Any?
    private var lastWorkbenchMouseDown: NSEvent?
    private var lastOverlayMouseDown: NSEvent?
    private var lastOverlayMouseDownScreenLocation: NSPoint?
    private var overlayDragging = false
    private var pendingShrinkWorkItem: DispatchWorkItem?

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        loadPersistedHudPreferences()
        setupMainMenu()

        let scriptBridge = HudScriptBridge(delegate: self)
        self.bridge = scriptBridge

        setupWorkbenchWindow(bridge: scriptBridge)
        setupOverlayPanel(bridge: scriptBridge)
        setupStatusBarMenu()
        installLocalEventMonitors()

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
        pendingShrinkWorkItem?.cancel()
        pendingShrinkWorkItem = nil
        stopOverlayDragMonitor()
        if let monitor = mouseDownMonitor {
            NSEvent.removeMonitor(monitor)
            mouseDownMonitor = nil
        }
        if let monitor = keyDownMonitor {
            NSEvent.removeMonitor(monitor)
            keyDownMonitor = nil
        }
        hudWebView?.configuration.userContentController.removeScriptMessageHandler(
            forName: AppConstants.bridgeHandlerName
        )
        workbenchWebView?.configuration.userContentController.removeScriptMessageHandler(
            forName: AppConstants.bridgeHandlerName
        )
        engine.stop()
    }

    // MARK: Persistence & Local Event Monitors

    private func loadPersistedHudPreferences() {
        let defaults = UserDefaults.standard
        hudMode = HudSurfaceMode.parse(
            defaults.string(forKey: AppConstants.hudEdgeSideDefaultsKey)
        )
        if let storedRatio = defaults.object(
            forKey: AppConstants.edgeVerticalRatioDefaultsKey
        ) as? NSNumber {
            edgeVerticalRatio = NotchGeometry.clampVerticalRatio(
                CGFloat(storedRatio.doubleValue)
            )
        } else {
            edgeVerticalRatio = NotchGeometry.defaultVerticalRatio
        }
        hudSize = NotchGeometry.edgeCompactSize
    }

    private func persistHudPreferences() {
        let defaults = UserDefaults.standard
        defaults.set(
            hudMode.effectiveEdgeMode.rawValue,
            forKey: AppConstants.hudEdgeSideDefaultsKey
        )
        defaults.set(
            Double(NotchGeometry.clampVerticalRatio(edgeVerticalRatio)),
            forKey: AppConstants.edgeVerticalRatioDefaultsKey
        )
    }

    private func updateHudModeMenuItem() {
        hudModeMenuItem?.toolTip = "当前停靠：\(hudMode.displayLabel)"
    }

    private func targetScreenForOverlay(for point: NSPoint? = nil) -> NSScreen? {
        if let point, let hit = NSScreen.screens.first(where: { $0.frame.contains(point) }) {
            return hit
        }
        if let panelScreen = overlayPanel?.screen {
            return panelScreen
        }
        return NSScreen.screens.first ?? NSScreen.main
    }

    private func installLocalEventMonitors() {
        mouseDownMonitor = NSEvent.addLocalMonitorForEvents(
            matching: [.leftMouseDown]
        ) { [weak self] event in
            guard let self else { return event }
            if let window = event.window {
                if window === self.workbenchWindow {
                    self.lastWorkbenchMouseDown = event
                } else if window === self.overlayPanel {
                    self.lastOverlayMouseDown = event
                    self.lastOverlayMouseDownScreenLocation = NSEvent.mouseLocation
                }
            }
            return event
        }

        keyDownMonitor = NSEvent.addLocalMonitorForEvents(
            matching: [.keyDown]
        ) { [weak self] event in
            guard let self else { return event }
            let modifiers = event.modifierFlags
                .intersection(.deviceIndependentFlagsMask)
                .subtracting([.capsLock, .numericPad, .function])
            if event.keyCode == 49 && modifiers == .option {
                self.handleOpenQuickAsk(question: "", contextLabel: "快捷键 ⌥Space")
                return nil
            }
            return event
        }
    }

    private func stopOverlayDragMonitor() {
        if let monitor = overlayDragMonitor {
            NSEvent.removeMonitor(monitor)
            overlayDragMonitor = nil
        }
    }

    private func finishOverlayDrag(panel: TongjiOverlayPanel) {
        stopOverlayDragMonitor()
        let wasDragging = overlayDragging
        overlayDragging = false
        guard wasDragging else {
            return
        }

        let centerPoint = NSPoint(x: panel.frame.midX, y: panel.frame.midY)
        let targetScreen = targetScreenForOverlay(for: centerPoint)
        let screenFrame = targetScreen?.frame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let visibleFrame =
            targetScreen?.visibleFrame ?? NSRect(x: 0, y: 64, width: 1440, height: 798)

        let snappedMode: HudSurfaceMode =
            (panel.frame.midX < screenFrame.midX) ? .edgeLeft : .edgeRight
        let newRatio = NotchGeometry.verticalRatio(for: panel.frame, in: visibleFrame)

        hudMode = snappedMode
        edgeVerticalRatio = newRatio
        isHudExpanded = false
        hudSize = NotchGeometry.edgeCompactSize
        persistHudPreferences()
        updateHudModeMenuItem()

        panel.applyLayout(
            mode: snappedMode,
            size: hudSize,
            verticalRatio: edgeVerticalRatio,
            on: targetScreen,
            animated: true,
            duration: AppConstants.overlaySnapDuration
        )
        dispatchHudModeEvent(snappedMode)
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
        let window = TongjiWorkbenchWindow(contentRect: frame)
        window.delegate = self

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
            verticalRatio: edgeVerticalRatio,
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
            title: "打开同济 HUD",
            action: #selector(menuOpenWorkbench(_:)),
            keyEquivalent: "1"
        )
        openWorkbenchItem.keyEquivalentModifierMask = [.command]
        openWorkbenchItem.target = self
        menu.addItem(openWorkbenchItem)

        let quickAskItem = NSMenuItem(
            title: "快速提问",
            action: #selector(menuOpenQuickAsk(_:)),
            keyEquivalent: " "
        )
        quickAskItem.keyEquivalentModifierMask = [.option]
        quickAskItem.target = self
        menu.addItem(quickAskItem)

        let openSettingsItem = NSMenuItem(
            title: "设置与宿舍水电",
            action: #selector(menuOpenSettings(_:)),
            keyEquivalent: ","
        )
        openSettingsItem.keyEquivalentModifierMask = [.command]
        openSettingsItem.target = self
        menu.addItem(openSettingsItem)

        menu.addItem(.separator())

        let toggleHudItem = NSMenuItem(
            title: "显示 / 隐藏边栏悬浮窗",
            action: #selector(menuToggleHud(_:)),
            keyEquivalent: "h"
        )
        toggleHudItem.keyEquivalentModifierMask = [.command, .shift]
        toggleHudItem.target = self
        menu.addItem(toggleHudItem)

        let switchModeItem = NSMenuItem(
            title: "切换停靠边：左侧 / 右侧",
            action: #selector(menuCycleHudMode(_:)),
            keyEquivalent: ""
        )
        switchModeItem.target = self
        menu.addItem(switchModeItem)
        self.hudModeMenuItem = switchModeItem
        updateHudModeMenuItem()

        menu.addItem(.separator())

        let tongjiAuthItem = NSMenuItem(
            title: "一键同济统一身份认证",
            action: #selector(menuOpenTongjiAuth(_:)),
            keyEquivalent: ""
        )
        tongjiAuthItem.target = self
        menu.addItem(tongjiAuthItem)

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
        let openHudItem = NSMenuItem(
            title: "打开同济 HUD",
            action: #selector(menuOpenWorkbench(_:)),
            keyEquivalent: "1"
        )
        openHudItem.keyEquivalentModifierMask = [.command]
        openHudItem.target = self
        appMenu.addItem(openHudItem)

        let settingsItem = NSMenuItem(
            title: "设置与宿舍水电",
            action: #selector(menuOpenSettings(_:)),
            keyEquivalent: ","
        )
        settingsItem.keyEquivalentModifierMask = [.command]
        settingsItem.target = self
        appMenu.addItem(settingsItem)

        appMenu.addItem(.separator())

        let toggleHudItem = NSMenuItem(
            title: "显示 / 隐藏边栏悬浮窗",
            action: #selector(menuToggleHud(_:)),
            keyEquivalent: "h"
        )
        toggleHudItem.keyEquivalentModifierMask = [.command, .shift]
        toggleHudItem.target = self
        appMenu.addItem(toggleHudItem)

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
        hudWebView?.load(
            URLRequest(url: engine.url(forRoute: "/hud?mode=\(hudMode.effectiveEdgeMode.rawValue)"))
        )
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
        let resolvedMode = mode.effectiveEdgeMode
        let detail: [String: String] = ["mode": resolvedMode.rawValue]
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
        guard !overlayDragging else {
            return
        }
        if let mode {
            let resolved = mode.effectiveEdgeMode
            if resolved != hudMode {
                hudMode = resolved
                persistHudPreferences()
                updateHudModeMenuItem()
            }
        }
        let wantsExpanded = width > NotchGeometry.edgeCompactSize.width
            || height > NotchGeometry.edgeCompactSize.height
        if !wantsExpanded && pendingShrinkWorkItem != nil {
            return
        }
        if wantsExpanded {
            pendingShrinkWorkItem?.cancel()
            pendingShrinkWorkItem = nil
        }
        isHudExpanded = wantsExpanded
        hudSize = NSSize(width: width, height: height)
        overlayPanel?.applyLayout(
            mode: hudMode,
            size: hudSize,
            verticalRatio: edgeVerticalRatio,
            animated: false
        )
    }

    func handleHudHoverChanged(expanded: Bool) {
        if expanded {
            guard !overlayDragging, overlayDragMonitor == nil else {
                return
            }
            pendingShrinkWorkItem?.cancel()
            pendingShrinkWorkItem = nil
            isHudExpanded = true
            hudSize = NotchGeometry.edgeExpandedSize
            overlayPanel?.applyLayout(
                mode: hudMode,
                size: hudSize,
                verticalRatio: edgeVerticalRatio,
                animated: false
            )
            return
        }

        isHudExpanded = false
        overlayPanel?.setKeyboardFocus(enabled: false)
        pendingShrinkWorkItem?.cancel()

        let workItem = DispatchWorkItem { [weak self] in
            guard let self else { return }
            self.pendingShrinkWorkItem = nil
            guard !self.isHudExpanded, !self.overlayDragging else { return }
            self.hudSize = NotchGeometry.edgeCompactSize
            self.overlayPanel?.applyLayout(
                mode: self.hudMode,
                size: self.hudSize,
                verticalRatio: self.edgeVerticalRatio,
                animated: false
            )
        }
        pendingShrinkWorkItem = workItem
        DispatchQueue.main.asyncAfter(
            deadline: .now() + AppConstants.overlayShrinkDelay,
            execute: workItem
        )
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
            pendingShrinkWorkItem?.cancel()
            pendingShrinkWorkItem = nil
            isHudExpanded = false
            hudSize = NotchGeometry.edgeCompactSize
            overlayPanel?.applyLayout(
                mode: hudMode,
                size: hudSize,
                verticalRatio: edgeVerticalRatio,
                animated: false
            )
            overlayPanel?.orderFrontRegardless()
        } else {
            stopOverlayDragMonitor()
            overlayDragging = false
            pendingShrinkWorkItem?.cancel()
            pendingShrinkWorkItem = nil
            isHudExpanded = false
            hudSize = NotchGeometry.edgeCompactSize
            overlayPanel?.setKeyboardFocus(enabled: false)
            overlayPanel?.orderOut(nil)
        }
    }

    func handleSetMode(mode: HudSurfaceMode) {
        let resolvedMode = mode.effectiveEdgeMode
        stopOverlayDragMonitor()
        overlayDragging = false
        pendingShrinkWorkItem?.cancel()
        pendingShrinkWorkItem = nil

        hudMode = resolvedMode
        isHudExpanded = false
        hudSize = NotchGeometry.defaultSize(for: resolvedMode)
        persistHudPreferences()
        updateHudModeMenuItem()

        overlayPanel?.applyLayout(
            mode: hudMode,
            size: hudSize,
            verticalRatio: edgeVerticalRatio,
            animated: true,
            duration: AppConstants.overlaySnapDuration
        )
        dispatchHudModeEvent(resolvedMode)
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

    func handleStartWindowDrag() {
        guard let window = workbenchWindow else {
            return
        }
        guard (NSEvent.pressedMouseButtons & 1) != 0 else {
            return
        }
        guard let event = lastWorkbenchMouseDown ?? NSApp.currentEvent,
            event.type == .leftMouseDown,
            event.window === window,
            event.clickCount < 2
        else {
            return
        }
        window.performDrag(with: event)
    }

    func handleToggleWindowZoom() {
        workbenchWindow?.performZoom(nil)
    }

    func handleStartOverlayDrag() {
        guard !isHudExpanded, let panel = overlayPanel else {
            return
        }
        guard (NSEvent.pressedMouseButtons & 1) != 0 else {
            return
        }

        stopOverlayDragMonitor()
        overlayDragging = false

        if let pendingShrink = pendingShrinkWorkItem {
            pendingShrink.cancel()
            pendingShrinkWorkItem = nil
            hudSize = NotchGeometry.edgeCompactSize
            panel.applyLayout(
                mode: hudMode,
                size: hudSize,
                verticalRatio: edgeVerticalRatio,
                animated: false
            )
        }

        let mouseOrigin: NSPoint
        if let lastDown = lastOverlayMouseDown,
            lastDown.window === panel,
            let downScreenPoint = lastOverlayMouseDownScreenLocation,
            abs(ProcessInfo.processInfo.systemUptime - lastDown.timestamp) < 0.5
        {
            mouseOrigin = downScreenPoint
        } else {
            mouseOrigin = NSEvent.mouseLocation
        }
        let panelOrigin = panel.frame.origin

        overlayDragMonitor = NSEvent.addLocalMonitorForEvents(
            matching: [.leftMouseDragged, .leftMouseUp]
        ) { [weak self, weak panel] event in
            guard let self, let panel else { return event }

            switch event.type {
            case .leftMouseDragged:
                if (NSEvent.pressedMouseButtons & 1) == 0 {
                    self.finishOverlayDrag(panel: panel)
                    return event
                }

                let currentMouse = NSEvent.mouseLocation
                let dx = currentMouse.x - mouseOrigin.x
                let dy = currentMouse.y - mouseOrigin.y
                if !self.overlayDragging {
                    guard hypot(dx, dy) >= AppConstants.overlayDragThreshold else {
                        return event
                    }
                    self.overlayDragging = true
                    self.pendingShrinkWorkItem?.cancel()
                    self.pendingShrinkWorkItem = nil
                    self.isHudExpanded = false
                    panel.setKeyboardFocus(enabled: false)
                }

                let targetScreen = self.targetScreenForOverlay(for: currentMouse)
                let visibleFrame =
                    targetScreen?.visibleFrame ?? NSRect(x: 0, y: 64, width: 1440, height: 798)
                let minY = visibleFrame.minY + NotchGeometry.edgeLift
                let maxY = max(
                    minY,
                    visibleFrame.maxY - panel.frame.height - NotchGeometry.edgeLift
                )
                let clampedY = round(min(max(panelOrigin.y + dy, minY), maxY))
                panel.setFrameOrigin(NSPoint(x: round(panelOrigin.x + dx), y: clampedY))
                return nil

            case .leftMouseUp:
                self.finishOverlayDrag(panel: panel)
                return event

            default:
                return event
            }
        }
    }

    // MARK: WKNavigationDelegate

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        if webView === hudWebView {
            if webView.url?.host == "127.0.0.1" || webView.url?.host == "localhost" {
                dispatchHudModeEvent(hudMode)
            }
            return
        }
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
        guard !overlayDragging else { return }
        overlayPanel?.applyLayout(
            mode: hudMode,
            size: hudSize,
            verticalRatio: edgeVerticalRatio,
            animated: false
        )
    }

    @objc private func menuOpenWorkbench(_ sender: Any?) {
        navigateWorkbench(to: "/workbench")
    }

    @objc private func menuOpenQuickAsk(_ sender: Any?) {
        handleOpenQuickAsk(question: "", contextLabel: "菜单栏快捷提问")
    }

    @objc private func menuOpenSettings(_ sender: Any?) {
        navigateWorkbench(to: "/settings")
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
