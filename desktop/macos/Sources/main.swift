import AppKit
import Foundation
import QuartzCore
import UniformTypeIdentifiers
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
    static let hudVisibleDefaultsKey = "hudVisible"
    static let edgeVerticalRatioDefaultsKey = "edgeVerticalRatio"
    static let overlayDragThreshold: CGFloat = 4.0
    static let overlayHoverEdgeOpenDelay: TimeInterval = 0.035
    static let overlayHoverOpenDelay: TimeInterval = 0.085
    static let overlayHoverCollapseDelay: TimeInterval = 0.16
    static let overlayShrinkDelay: TimeInterval = 0.24
    static let overlaySnapDuration: TimeInterval = 0.22
    static let overlayPointerPollInterval: TimeInterval = 0.016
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
    static let edgeCompactSize = NSSize(width: 68, height: 228)
    static let edgeExpandedSize = NSSize(width: 560, height: 448)
    /// Constant pre-allocated transparent NSPanel stage so hover expand/collapse never resizes WKWebView
    /// and AgentHUD's 38px outward glow overhang never clips on top, bottom, or inward edges.
    static let edgeStageSize = edgeExpandedSize
    static let edgeMinSize = NSSize(width: 48, height: 140)
    static let edgeMaxSize = NSSize(width: 600, height: 560)

    static let edgeLift: CGFloat = 0.0
    static let defaultVerticalRatio: CGFloat = 0.70
    static let minVerticalRatio: CGFloat = 0.10
    static let maxVerticalRatio: CGFloat = 0.90

    static func edgeSize(expanded: Bool) -> NSSize {
        _ = expanded
        return edgeStageSize
    }

    static func compactHitRect(for panelFrame: NSRect, mode: HudSurfaceMode) -> NSRect {
        let width: CGFloat = 44.0
        let height: CGFloat = 200.0
        let y = panelFrame.midY - height / 2.0
        switch mode.effectiveEdgeMode {
        case .edgeLeft:
            return NSRect(x: panelFrame.minX - 2.0, y: y, width: width, height: height)
        case .edgeRight, .notch:
            return NSRect(x: panelFrame.maxX + 2.0 - width, y: y, width: width, height: height)
        }
    }

    static func shouldExpand(at point: NSPoint, frame: NSRect, mode: HudSurfaceMode) -> Bool {
        let hit = compactHitRect(for: frame, mode: mode)
        // The shared 40×24 grip sits 84 points above the centre in both panel states.
        let grip = NSRect(x: hit.midX - 20, y: frame.midY + 72, width: 40, height: 24)
        return hit.contains(point) && !grip.contains(point)
    }

    static func expandedHitRect(for panelFrame: NSRect, mode: HudSurfaceMode) -> NSRect {
        let width: CGFloat = 526.0
        let height: CGFloat = 382.0
        let y = panelFrame.midY - height / 2.0
        switch mode.effectiveEdgeMode {
        case .edgeLeft:
            return NSRect(x: panelFrame.minX - 2.0, y: y, width: width, height: height)
        case .edgeRight, .notch:
            return NSRect(x: panelFrame.maxX + 2.0 - width, y: y, width: width, height: height)
        }
    }

    static func defaultSize(for mode: HudSurfaceMode) -> NSSize {
        switch mode.effectiveEdgeMode {
        case .edgeLeft, .edgeRight, .notch:
            return edgeStageSize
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
        guard edgeLift == 0.0,
            edgeCompactSize == NSSize(width: 68, height: 228),
            edgeExpandedSize == NSSize(width: 560, height: 448),
            edgeMinSize == NSSize(width: 48, height: 140),
            edgeMaxSize == NSSize(width: 600, height: 560)
        else {
            return false
        }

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
        guard edgeRightCompact.width == 68,
            edgeRightCompact.height == 228,
            edgeRightCompact.maxX == mbpVisible.maxX,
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
        guard edgeRightExpanded.width == 560,
            edgeRightExpanded.height == 448,
            edgeRightExpanded.maxX == mbpVisible.maxX,
            edgeRightExpanded.midY == expectedDefaultCenterY,
            edgeRightCompact.minY >= edgeRightExpanded.minY,
            edgeRightCompact.maxY <= edgeRightExpanded.maxY
        else {
            return false
        }

        // Verify right-edge and legacy `.notch` hit rects exclude glow padding and cover physical screen edge.
        let rightCompactHit = compactHitRect(for: edgeRightCompact, mode: .edgeRight)
        let notchCompactHit = compactHitRect(for: edgeRightCompact, mode: .notch)
        guard rightCompactHit.equalTo(notchCompactHit),
            rightCompactHit.width == 44,
            rightCompactHit.height == 200,
            rightCompactHit.minX == edgeRightCompact.maxX - 42,
            rightCompactHit.maxX == edgeRightCompact.maxX + 2,
            rightCompactHit.midY == edgeRightCompact.midY,
            rightCompactHit.contains(NSPoint(x: mbpVisible.maxX, y: edgeRightCompact.midY)),
            !rightCompactHit.contains(NSPoint(x: edgeRightCompact.minX + 10, y: edgeRightCompact.midY)),
            !rightCompactHit.contains(NSPoint(x: edgeRightCompact.maxX - 10, y: edgeRightCompact.minY + 4))
        else {
            return false
        }

        let rightExpandedHit = expandedHitRect(for: edgeRightExpanded, mode: .edgeRight)
        let notchExpandedHit = expandedHitRect(for: edgeRightExpanded, mode: .notch)
        guard rightExpandedHit.equalTo(notchExpandedHit),
            rightExpandedHit.width == 526,
            rightExpandedHit.height == 382,
            rightExpandedHit.minX == edgeRightExpanded.maxX - 524,
            rightExpandedHit.maxX == edgeRightExpanded.maxX + 2,
            rightExpandedHit.midY == edgeRightExpanded.midY,
            rightExpandedHit.contains(rightCompactHit),
            rightExpandedHit.contains(NSPoint(x: mbpVisible.maxX, y: edgeRightExpanded.midY)),
            !rightExpandedHit.contains(NSPoint(x: edgeRightExpanded.minX + 4, y: edgeRightExpanded.midY))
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
        guard edgeLeftCompact.minX == mbpVisible.minX,
            edgeLeftCompact.width == 68,
            edgeLeftCompact.height == 228,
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
        guard edgeLeftExpanded.minX == mbpVisible.minX,
            edgeLeftExpanded.width == 560,
            edgeLeftExpanded.height == 448,
            edgeLeftExpanded.midY == expectedLowerCenterY
        else {
            return false
        }

        // Verify left-edge hit rects cover physical left edge and exclude inward glow canvas.
        let leftCompactHit = compactHitRect(for: edgeLeftCompact, mode: .edgeLeft)
        let leftExpandedHit = expandedHitRect(for: edgeLeftExpanded, mode: .edgeLeft)
        guard leftCompactHit.width == 44,
            leftCompactHit.height == 200,
            leftCompactHit.minX == edgeLeftCompact.minX - 2,
            leftCompactHit.maxX == edgeLeftCompact.minX + 42,
            leftCompactHit.midY == edgeLeftCompact.midY,
            leftCompactHit.contains(NSPoint(x: mbpVisible.minX, y: edgeLeftCompact.midY)),
            !leftCompactHit.contains(NSPoint(x: edgeLeftCompact.maxX - 10, y: edgeLeftCompact.midY)),
            leftExpandedHit.width == 526,
            leftExpandedHit.height == 382,
            leftExpandedHit.minX == edgeLeftExpanded.minX - 2,
            leftExpandedHit.maxX == edgeLeftExpanded.minX + 524,
            leftExpandedHit.midY == edgeLeftExpanded.midY,
            leftExpandedHit.contains(leftCompactHit),
            !leftExpandedHit.contains(NSPoint(x: edgeLeftExpanded.maxX - 4, y: edgeLeftExpanded.midY))
        else {
            return false
        }

        for (stage, side) in [(edgeLeftExpanded, HudSurfaceMode.edgeLeft), (edgeRightExpanded, .edgeRight)] {
            let x = side == .edgeLeft ? stage.minX + 20 : stage.maxX - 20
            guard !shouldExpand(at: NSPoint(x: x, y: stage.midY + 84), frame: stage, mode: side),
                shouldExpand(at: NSPoint(x: x, y: stage.midY), frame: stage, mode: side),
                !shouldExpand(at: NSPoint(x: stage.midX, y: stage.midY), frame: stage, mode: side)
            else {
                return false
            }
        }

        let bottomClampedCompact = frame(
            for: .edgeRight,
            requestedSize: edgeSize(expanded: false),
            verticalRatio: 0.0,
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        let bottomClampedExpanded = frame(
            for: .edgeRight,
            requestedSize: edgeSize(expanded: true),
            verticalRatio: 0.0,
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        guard bottomClampedExpanded.minY == mbpVisible.minY,
            bottomClampedExpanded.maxY <= mbpVisible.maxY,
            expandedHitRect(for: bottomClampedExpanded, mode: .edgeRight).contains(
                compactHitRect(for: bottomClampedCompact, mode: .edgeRight)
            )
        else {
            return false
        }

        let topClampedCompact = frame(
            for: .edgeRight,
            requestedSize: edgeSize(expanded: false),
            verticalRatio: 1.0,
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        let topClampedExpanded = frame(
            for: .edgeRight,
            requestedSize: edgeSize(expanded: true),
            verticalRatio: 1.0,
            screenFrame: mbpScreen,
            visibleFrame: mbpVisible,
            topSafeInset: 38
        )
        guard topClampedExpanded.maxY == mbpVisible.maxY,
            topClampedExpanded.minY >= mbpVisible.minY,
            expandedHitRect(for: topClampedExpanded, mode: .edgeRight).contains(
                compactHitRect(for: topClampedCompact, mode: .edgeRight)
            )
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
            requestedSize: NSSize(width: 20, height: 20),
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
        let secondaryLeftHit = compactHitRect(for: secondaryLeft, mode: .edgeLeft)
        let secondaryRightHit = compactHitRect(for: secondaryRight, mode: .edgeRight)
        guard secondaryLeft.minX == secondaryVisible.minX,
            secondaryRight.maxX == secondaryVisible.maxX,
            secondaryLeftHit.contains(NSPoint(x: secondaryVisible.minX, y: secondaryLeft.midY)),
            secondaryRightHit.contains(NSPoint(x: secondaryVisible.maxX, y: secondaryRight.midY))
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
        if #available(macOS 11.0, *) {
            titlebarSeparatorStyle = .none
        }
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
        acceptsMouseMovedEvents = true
        ignoresMouseEvents = true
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
        if let runtime = Bundle.main.resourceURL?.appendingPathComponent("runtime"),
           hasBackendMarker(at: runtime, fileManager: fileManager) {
            return runtime
        }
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
        if (env["TONGJI_CLI_BIN"] ?? "").isEmpty, let repoRoot = self.repoRoot {
            let bundledBin = repoRoot.appendingPathComponent("backend/bin/tongji")
            if FileManager.default.isExecutableFile(atPath: bundledBin.path) {
                env["TONGJI_CLI_BIN"] = bundledBin.path
            }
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
        process.currentDirectoryURL = repoRoot?.appendingPathComponent("backend")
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

            guard let repoRoot = self.repoRoot else {
                deliver(false)
                return
            }

            let fileManager = FileManager.default
            let backendDir = repoRoot.appendingPathComponent("backend", isDirectory: true)
            let python = backendDir.appendingPathComponent(".venv/bin/python").path
            let executable: String
            let prefix: [String]
            if fileManager.isExecutableFile(atPath: python) {
                executable = python
                prefix = ["-m"]
            } else if let uv = LocalEngineManager.resolveUvExecutable(environment: self.baseEnvironment) {
                executable = uv
                prefix = ["run", "python", "-m"]
            } else {
                deliver(false)
                return
            }

            let dbURL = URL(fileURLWithPath: self.databasePath)
            try? fileManager.createDirectory(at: dbURL.deletingLastPathComponent(), withIntermediateDirectories: true)
            var childEnv = self.buildChildEnvironment()
            childEnv["PYTHONDONTWRITEBYTECODE"] = "1"
            childEnv["PYTHONNOUSERSITE"] = "1"
            let logHandle = self.openEngineLogHandle()

            if !fileManager.fileExists(atPath: self.databasePath) {
                for args in [["alembic", "upgrade", "head"], ["app.cli", "seed", "--with-demo-data"]] {
                    if self.runOneShotCommand(
                        executablePath: executable, arguments: prefix + args,
                        environment: childEnv, logHandle: logHandle
                    ) != 0 {
                        deliver(false)
                        return
                    }
                }
            }

            let uvicorn = Process()
            uvicorn.executableURL = URL(fileURLWithPath: executable)
            uvicorn.currentDirectoryURL = backendDir
            uvicorn.arguments = prefix + [
                "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "\(self.port)",
                "--no-access-log", "--timeout-graceful-shutdown", "2",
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
    func handleSaveCalendar(content: String)
    func handleBridgeReady(in sender: WKWebView)
    func handleHudVisibility(_ visible: Bool?)
    func handleSetMode(mode: HudSurfaceMode)
    func handleOpenQuickAsk(question: String, contextLabel: String)
    func handleStartWindowDrag()
    func handleToggleWindowZoom()
    func handleStartOverlayDrag()
    func handleAuthSucceeded(from sender: WKWebView)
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

        case "saveCalendar":
            if let content = payload["content"] as? String {
                delegate?.handleSaveCalendar(content: content)
            }

        case "openTongjiAuth":
            delegate?.handleOpenTongjiAuth()

        case "bridgeReady":
            if let sender = message.webView {
                delegate?.handleBridgeReady(in: sender)
            }

        case "toggleHud":
            delegate?.handleHudVisibility(nil)

        case "setHudVisible":
            if let visible = payload["visible"] as? Bool {
                delegate?.handleHudVisibility(visible)
            }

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

        case "authSucceeded":
            if let sender = message.webView {
                delegate?.handleAuthSucceeded(from: sender)
            }

        default:
            break
        }
    }
}

// MARK: - StatusBarMenu & Application Delegate

final class TongjiAppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate,
    WKNavigationDelegate, WKUIDelegate, HudBridgeDelegate
{
    private let engine = LocalEngineManager()
    private var hudMode: HudSurfaceMode = .edgeRight
    private var edgeVerticalRatio: CGFloat = NotchGeometry.defaultVerticalRatio
    private var hudSize: NSSize = NotchGeometry.edgeStageSize
    private var isHudExpanded = false
    private var isHudVisible = true
    private var engineReady = false
    private var workbenchLoaded = false
    private var pendingWorkbenchEvent: (name: String, detail: Any)?
    private var visibilityMenuItems: [NSMenuItem] = []

    private var bridge: HudScriptBridge?
    private var overlayPanel: TongjiOverlayPanel?
    private var hudWebView: WKWebView?
    private var workbenchWindow: TongjiWorkbenchWindow?
    private var workbenchWebView: WKWebView?
    private var statusItem: NSStatusItem?
    private var hudModeMenuItem: NSMenuItem?

    private var mouseDownMonitor: Any?
    private var globalPointerMonitor: Any?
    private var keyDownMonitor: Any?
    private var overlayDragMonitor: Any?
    private var pointerPollTimer: DispatchSourceTimer?
    private var lastWorkbenchMouseDown: NSEvent?
    private var lastOverlayMouseDown: NSEvent?
    private var lastOverlayMouseDownScreenLocation: NSPoint?
    private var overlayDragging = false
    private var hoverSuppressedUntilExit = false
    private var pendingOpenWorkItem: DispatchWorkItem?
    private var pendingCollapseWorkItem: DispatchWorkItem?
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
        if isHudVisible {
            overlayPanel?.orderFrontRegardless()
        }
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
        cancelOverlayHoverTimers()
        stopPointerPollTimer()
        if overlayDragging {
            overlayDragging = false
            NSCursor.arrow.set()
        }
        stopOverlayDragMonitor()
        if let monitor = globalPointerMonitor {
            NSEvent.removeMonitor(monitor)
            globalPointerMonitor = nil
        }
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
        isHudVisible = defaults.object(forKey: AppConstants.hudVisibleDefaultsKey) as? Bool ?? true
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
        hudSize = NotchGeometry.edgeStageSize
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
            matching: [.mouseMoved, .mouseEntered, .mouseExited, .leftMouseDown, .rightMouseDown]
        ) { [weak self] event in
            guard let self else { return event }
            switch event.type {
            case .leftMouseDown:
                if let window = event.window {
                    if window === self.workbenchWindow {
                        self.lastWorkbenchMouseDown = event
                    } else if window === self.overlayPanel {
                        self.lastOverlayMouseDown = event
                        self.lastOverlayMouseDownScreenLocation = NSEvent.mouseLocation
                    }
                }
                self.handlePointerClickOutsideCheck()
            case .rightMouseDown:
                self.handlePointerClickOutsideCheck()
            case .mouseMoved, .mouseEntered, .mouseExited:
                self.evaluateOverlayPointerHover()
            default:
                break
            }
            return event
        }

        globalPointerMonitor = NSEvent.addGlobalMonitorForEvents(
            matching: [.mouseMoved, .leftMouseDown, .rightMouseDown]
        ) { [weak self] event in
            guard let self else { return }
            switch event.type {
            case .leftMouseDown, .rightMouseDown:
                self.handlePointerClickOutsideCheck()
            case .mouseMoved:
                self.evaluateOverlayPointerHover()
            default:
                break
            }
        }

        keyDownMonitor = NSEvent.addLocalMonitorForEvents(
            matching: [.keyDown]
        ) { [weak self] event in
            guard let self, NSApp.modalWindow == nil else { return event }
            let modifiers = event.modifierFlags
                .intersection(.deviceIndependentFlagsMask)
                .subtracting([.capsLock, .numericPad, .function])
            if event.keyCode == 53 && modifiers.isEmpty && self.isHudExpanded {
                self.collapseOverlayForWorkbenchHandoff()
                return nil
            }
            if event.keyCode == 49 && modifiers == .option {
                self.handleOpenQuickAsk(question: "", contextLabel: "快捷键 ⌥Space")
                return nil
            }
            return event
        }

        startPointerPollTimer()
    }

    // MARK: Native Overlay Hover Controller

    private func startPointerPollTimer() {
        stopPointerPollTimer()
        let timer = DispatchSource.makeTimerSource(queue: .main)
        timer.schedule(
            deadline: .now() + AppConstants.overlayPointerPollInterval,
            repeating: AppConstants.overlayPointerPollInterval,
            leeway: .milliseconds(4)
        )
        timer.setEventHandler { [weak self] in
            self?.evaluateOverlayPointerHover()
        }
        timer.resume()
        pointerPollTimer = timer
    }

    private func stopPointerPollTimer() {
        pointerPollTimer?.cancel()
        pointerPollTimer = nil
    }

    private func cancelOverlayHoverTimers() {
        pendingOpenWorkItem?.cancel()
        pendingOpenWorkItem = nil
        pendingCollapseWorkItem?.cancel()
        pendingCollapseWorkItem = nil
        pendingShrinkWorkItem?.cancel()
        pendingShrinkWorkItem = nil
    }

    private func syncOverlayMousePassThrough(panel: TongjiOverlayPanel, mouse: NSPoint) {
        let activeHitRect = isHudExpanded
            ? NotchGeometry.expandedHitRect(for: panel.frame, mode: hudMode)
            : NotchGeometry.compactHitRect(for: panel.frame, mode: hudMode)
        let shouldCaptureMouse = overlayDragging
            || overlayDragMonitor != nil
            || panel.allowsKeyboardInput
            || activeHitRect.contains(mouse)
        if panel.ignoresMouseEvents == shouldCaptureMouse {
            panel.ignoresMouseEvents = !shouldCaptureMouse
        }
    }

    private func evaluateOverlayPointerHover() {
        guard let panel = overlayPanel else {
            return
        }
        if overlayDragMonitor != nil && (NSEvent.pressedMouseButtons & 1) == 0 {
            finishOverlayDrag(panel: panel)
        }
        let mouse = NSEvent.mouseLocation
        guard isHudVisible else {
            if !panel.ignoresMouseEvents {
                panel.ignoresMouseEvents = true
            }
            return
        }

        syncOverlayMousePassThrough(panel: panel, mouse: mouse)

        guard engineReady,
            NSApp.modalWindow == nil,
            !overlayDragging,
            overlayDragMonitor == nil
        else {
            return
        }

        if hoverSuppressedUntilExit {
            let insideCompact = NotchGeometry.compactHitRect(
                for: panel.frame,
                mode: hudMode
            ).contains(mouse)
            let insideExpanded = isHudExpanded
                && NotchGeometry.expandedHitRect(
                    for: panel.frame,
                    mode: hudMode
                ).contains(mouse)
            if !insideCompact && !insideExpanded {
                hoverSuppressedUntilExit = false
            } else {
                pendingOpenWorkItem?.cancel()
                pendingOpenWorkItem = nil
                return
            }
        }

        if !isHudExpanded {
            if (NSEvent.pressedMouseButtons & 1) != 0 {
                pendingOpenWorkItem?.cancel()
                pendingOpenWorkItem = nil
                return
            }

            if NotchGeometry.shouldExpand(at: mouse, frame: panel.frame, mode: hudMode) {
                if pendingOpenWorkItem == nil {
                    let atEdge: Bool
                    switch hudMode.effectiveEdgeMode {
                    case .edgeRight, .notch:
                        atEdge = abs(mouse.x - panel.frame.maxX) <= 3.0
                    case .edgeLeft:
                        atEdge = abs(mouse.x - panel.frame.minX) <= 3.0
                    }
                    let delay = atEdge
                        ? AppConstants.overlayHoverEdgeOpenDelay
                        : AppConstants.overlayHoverOpenDelay
                    let workItem = DispatchWorkItem { [weak self] in
                        guard let self else { return }
                        self.pendingOpenWorkItem = nil
                        guard self.isHudVisible,
                            self.engineReady,
                            !self.isHudExpanded,
                            !self.overlayDragging,
                            self.overlayDragMonitor == nil,
                            !self.hoverSuppressedUntilExit,
                            (NSEvent.pressedMouseButtons & 1) == 0,
                            let currentPanel = self.overlayPanel,
                            NotchGeometry.shouldExpand(
                                at: NSEvent.mouseLocation,
                                frame: currentPanel.frame,
                                mode: self.hudMode
                            )
                        else {
                            return
                        }
                        self.setOverlayExpanded(true, notifyWeb: true)
                    }
                    pendingOpenWorkItem = workItem
                    DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: workItem)
                }
            } else {
                pendingOpenWorkItem?.cancel()
                pendingOpenWorkItem = nil
            }
            return
        }

        let inside = NotchGeometry.expandedHitRect(
            for: panel.frame,
            mode: hudMode
        ).contains(mouse)
        if inside || panel.allowsKeyboardInput {
            pendingCollapseWorkItem?.cancel()
            pendingCollapseWorkItem = nil
            pendingShrinkWorkItem?.cancel()
            pendingShrinkWorkItem = nil
        } else if pendingCollapseWorkItem == nil {
            let workItem = DispatchWorkItem { [weak self] in
                guard let self else { return }
                self.pendingCollapseWorkItem = nil
                guard self.isHudExpanded,
                    !self.overlayDragging,
                    let currentPanel = self.overlayPanel,
                    !currentPanel.allowsKeyboardInput,
                    !NotchGeometry.expandedHitRect(
                        for: currentPanel.frame,
                        mode: self.hudMode
                    ).contains(NSEvent.mouseLocation)
                else {
                    return
                }
                self.setOverlayExpanded(false, notifyWeb: true)
            }
            pendingCollapseWorkItem = workItem
            DispatchQueue.main.asyncAfter(
                deadline: .now() + AppConstants.overlayHoverCollapseDelay,
                execute: workItem
            )
        }
    }

    private func handlePointerClickOutsideCheck() {
        guard NSApp.modalWindow == nil, isHudExpanded, let panel = overlayPanel else {
            return
        }
        let mouse = NSEvent.mouseLocation
        guard !NotchGeometry.expandedHitRect(for: panel.frame, mode: hudMode).contains(mouse) else {
            return
        }
        panel.setKeyboardFocus(enabled: false)
        hudWebView?.evaluateJavaScript(
            "document.activeElement?.blur?.();",
            completionHandler: nil
        )
        pendingCollapseWorkItem?.cancel()
        pendingCollapseWorkItem = nil
        setOverlayExpanded(false, notifyWeb: true)
    }

    private func collapseOverlayForWorkbenchHandoff() {
        let cursorNearStrip: Bool
        if let panel = overlayPanel {
            cursorNearStrip = NotchGeometry.compactHitRect(
                for: panel.frame,
                mode: hudMode
            ).contains(NSEvent.mouseLocation)
        } else {
            cursorNearStrip = false
        }

        if isHudExpanded {
            hoverSuppressedUntilExit = true
            setOverlayExpanded(false, notifyWeb: true)
        } else if pendingShrinkWorkItem != nil || cursorNearStrip {
            hoverSuppressedUntilExit = true
            pendingOpenWorkItem?.cancel()
            pendingOpenWorkItem = nil
        }
    }

    private func setOverlayExpanded(_ expanded: Bool, notifyWeb: Bool) {
        pendingOpenWorkItem?.cancel()
        pendingOpenWorkItem = nil
        pendingCollapseWorkItem?.cancel()
        pendingCollapseWorkItem = nil
        pendingShrinkWorkItem?.cancel()
        pendingShrinkWorkItem = nil

        if expanded {
            guard !overlayDragging, overlayDragMonitor == nil else {
                return
            }
            isHudExpanded = true
            hudSize = NotchGeometry.edgeStageSize
            if let panel = overlayPanel {
                syncOverlayMousePassThrough(panel: panel, mouse: NSEvent.mouseLocation)
            }
            if notifyWeb {
                dispatchNativeHoverEvent(expanded: true)
            }
            return
        }

        isHudExpanded = false
        overlayPanel?.setKeyboardFocus(enabled: false)
        if let panel = overlayPanel {
            syncOverlayMousePassThrough(panel: panel, mouse: NSEvent.mouseLocation)
        }
        if notifyWeb {
            dispatchNativeHoverEvent(expanded: false)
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
            syncOverlayMousePassThrough(panel: panel, mouse: NSEvent.mouseLocation)
            return
        }
        NSCursor.arrow.set()
        cancelOverlayHoverTimers()

        let stripCenterX: CGFloat =
            (hudMode.effectiveEdgeMode == .edgeLeft)
            ? (panel.frame.minX + 20.0)
            : (panel.frame.maxX - 20.0)
        let centerPoint = NSPoint(x: stripCenterX, y: panel.frame.midY)
        let targetScreen = targetScreenForOverlay(for: centerPoint)
        let screenFrame = targetScreen?.frame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let visibleFrame =
            targetScreen?.visibleFrame ?? NSRect(x: 0, y: 64, width: 1440, height: 798)

        let snappedMode: HudSurfaceMode =
            (stripCenterX < screenFrame.midX) ? .edgeLeft : .edgeRight
        let newRatio = NotchGeometry.verticalRatio(for: panel.frame, in: visibleFrame)

        hudMode = snappedMode
        edgeVerticalRatio = newRatio
        hudSize = NotchGeometry.edgeStageSize
        persistHudPreferences()
        updateHudModeMenuItem()

        dispatchHudModeEvent(snappedMode)
        panel.applyLayout(
            mode: snappedMode,
            size: hudSize,
            verticalRatio: edgeVerticalRatio,
            on: targetScreen,
            animated: true,
            duration: AppConstants.overlaySnapDuration
        )
        syncOverlayMousePassThrough(panel: panel, mouse: NSEvent.mouseLocation)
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
        webView.uiDelegate = self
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
        webView.uiDelegate = self
        webView.setValue(false, forKey: "drawsBackground")
        webView.wantsLayer = true
        webView.layer?.backgroundColor = NSColor.clear.cgColor

        panel.contentView = webView
        self.overlayPanel = panel
        self.hudWebView = webView
    }

    private var visibilityMenuTitle: String {
        isHudVisible ? "隐藏边栏悬浮窗" : "显示边栏悬浮窗"
    }

    private func makeVisibilityMenuItem() -> NSMenuItem {
        let item = NSMenuItem(
            title: visibilityMenuTitle,
            action: #selector(menuToggleHud(_:)),
            keyEquivalent: "h"
        )
        item.keyEquivalentModifierMask = [.command, .shift]
        item.target = self
        visibilityMenuItems.append(item)
        return item
    }

    private func setupStatusBarMenu() {
        let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let button = item.button {
            button.title = AppConstants.statusBarTitle
            if let icon = NSApp.applicationIconImage.copy() as? NSImage {
                icon.size = NSSize(width: 18, height: 18)
                button.image = icon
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

        menu.addItem(makeVisibilityMenuItem())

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

        appMenu.addItem(makeVisibilityMenuItem())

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
            background: rgba(255,255,255,0.06);
            border-radius: 18px;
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
            background: rgba(255,255,255,0.06);
            border-radius: 18px;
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
              本机服务没有启动。请查看运行日志：
            </div>
            <code>~/Library/Logs/TongjiHUD/engine.log</code>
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
        sendToWorkbench("navigate", detail: safePath)
    }

    private func sendToWorkbench(_ name: String, detail: Any = NSNull()) {
        collapseOverlayForWorkbenchHandoff()
        showWorkbenchWindow()
        guard workbenchLoaded else {
            pendingWorkbenchEvent = (name, detail)
            return
        }
        emit(name, detail: detail, to: workbenchWebView)
    }

    private func emit(_ name: String, detail: Any, to webView: WKWebView?) {
        webView?.callAsyncJavaScript(
            "window.dispatchEvent(new CustomEvent(eventName, { detail: payload }));",
            arguments: ["eventName": "tongji-hud:" + name, "payload": detail],
            in: nil,
            in: .page,
            completionHandler: nil
        )
    }

    private func dispatchHudModeEvent(_ mode: HudSurfaceMode) {
        let detail = ["mode": mode.effectiveEdgeMode.rawValue]
        emit("mode-change", detail: detail, to: hudWebView)
        emit("mode-change", detail: detail, to: workbenchWebView)
    }

    private func dispatchNativeHoverEvent(expanded: Bool) {
        let detail: [String: Any] = ["expanded": expanded, "mode": hudMode.effectiveEdgeMode.rawValue]
        emit("native-hover", detail: detail, to: hudWebView)
    }

    func handleBridgeReady(in sender: WKWebView) {
        emit("visibility", detail: isHudVisible, to: sender)
        emit("mode-change", detail: ["mode": hudMode.effectiveEdgeMode.rawValue], to: sender)
        if sender === hudWebView {
            if isHudExpanded {
                dispatchNativeHoverEvent(expanded: true)
            }
            return
        }
        workbenchLoaded = true
        if let pending = pendingWorkbenchEvent {
            pendingWorkbenchEvent = nil
            emit(pending.name, detail: pending.detail, to: sender)
        }
    }

    // MARK: HudBridgeDelegate

    func handleResize(width: CGFloat, height: CGFloat, mode: HudSurfaceMode?) {
        _ = width
        _ = height
        guard !overlayDragging else {
            return
        }
        if let mode {
            let resolved = mode.effectiveEdgeMode
            if resolved != hudMode {
                hudMode = resolved
                persistHudPreferences()
                updateHudModeMenuItem()
                hudSize = NotchGeometry.edgeStageSize
                overlayPanel?.applyLayout(
                    mode: hudMode,
                    size: hudSize,
                    verticalRatio: edgeVerticalRatio,
                    animated: false
                )
            }
        }
    }

    func handleHudHoverChanged(expanded: Bool) {
        if expanded {
            guard !overlayDragging, overlayDragMonitor == nil, !hoverSuppressedUntilExit else {
                return
            }
        }
        setOverlayExpanded(expanded, notifyWeb: false)
    }

    func handleSetKeyboardFocus(enabled: Bool) {
        overlayPanel?.setKeyboardFocus(enabled: enabled)
        if !enabled {
            evaluateOverlayPointerHover()
        }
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

    func handleSaveCalendar(content: String) {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = "校园日程.ics"
        panel.allowedContentTypes = [UTType(filenameExtension: "ics") ?? .calendarEvent]
        guard runFilePanel(panel) == .OK, let url = panel.url else { return }
        do {
            try content.write(to: url, atomically: true, encoding: .utf8)
        } catch {
            NSApp.presentError(error)
        }
    }

    func handleOpenTongjiAuth() {
        sendToWorkbench("open-auth")
    }

    func handleHudVisibility(_ visible: Bool?) {
        let next = visible ?? !isHudVisible
        guard next != isHudVisible else { return }
        isHudVisible = next
        UserDefaults.standard.set(next, forKey: AppConstants.hudVisibleDefaultsKey)
        for item in visibilityMenuItems {
            item.title = visibilityMenuTitle
        }
        emit("visibility", detail: next, to: workbenchWebView)
        emit("visibility", detail: next, to: hudWebView)
        hoverSuppressedUntilExit = false
        cancelOverlayHoverTimers()
        if isHudVisible {
            isHudExpanded = false
            hudSize = NotchGeometry.edgeStageSize
            overlayPanel?.applyLayout(
                mode: hudMode,
                size: hudSize,
                verticalRatio: edgeVerticalRatio,
                animated: false
            )
            overlayPanel?.orderFrontRegardless()
            if let panel = overlayPanel {
                syncOverlayMousePassThrough(panel: panel, mouse: NSEvent.mouseLocation)
            }
        } else {
            stopOverlayDragMonitor()
            if overlayDragging {
                overlayDragging = false
                NSCursor.arrow.set()
            }
            let wasExpanded = isHudExpanded
            isHudExpanded = false
            hudSize = NotchGeometry.edgeStageSize
            overlayPanel?.setKeyboardFocus(enabled: false)
            overlayPanel?.ignoresMouseEvents = true
            if wasExpanded {
                dispatchNativeHoverEvent(expanded: false)
            }
            overlayPanel?.orderOut(nil)
        }
    }

    func handleSetMode(mode: HudSurfaceMode) {
        let resolvedMode = mode.effectiveEdgeMode
        stopOverlayDragMonitor()
        if overlayDragging {
            overlayDragging = false
            NSCursor.arrow.set()
        }
        hoverSuppressedUntilExit = false
        cancelOverlayHoverTimers()

        let wasExpanded = isHudExpanded
        hudMode = resolvedMode
        isHudExpanded = false
        hudSize = NotchGeometry.defaultSize(for: resolvedMode)
        overlayPanel?.setKeyboardFocus(enabled: false)
        persistHudPreferences()
        updateHudModeMenuItem()

        if wasExpanded {
            dispatchNativeHoverEvent(expanded: false)
        }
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
        sendToWorkbench("open-quick-ask", detail: ["question": question, "contextLabel": contextLabel])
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

    func handleAuthSucceeded(from sender: WKWebView) {
        let target = sender === hudWebView ? workbenchWebView : hudWebView
        emit("auth-succeeded", detail: ["nativeSync": true], to: target)
    }

    func handleStartOverlayDrag() {
        guard let panel = overlayPanel, (NSEvent.pressedMouseButtons & 1) != 0 else {
            return
        }

        stopOverlayDragMonitor()
        overlayDragging = false
        cancelOverlayHoverTimers()
        panel.ignoresMouseEvents = false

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
                    self.cancelOverlayHoverTimers()
                    panel.setKeyboardFocus(enabled: false)
                    NSCursor.closedHand.set()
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

    func webView(
        _ webView: WKWebView,
        runOpenPanelWith parameters: WKOpenPanelParameters,
        initiatedByFrame frame: WKFrameInfo,
        completionHandler: @escaping @MainActor ([URL]?) -> Void
    ) {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.canChooseDirectories = parameters.allowsDirectories
        completionHandler(runFilePanel(panel) == .OK ? panel.urls : nil)
    }

    private func runFilePanel(_ panel: NSSavePanel) -> NSApplication.ModalResponse {
        cancelOverlayHoverTimers()
        NSApp.activate(ignoringOtherApps: true)
        return panel.runModal()
    }

    // MARK: WKNavigationDelegate

    func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
        if webView === workbenchWebView {
            // Vue installs its listeners after the document loads, then sends bridgeReady.
            workbenchLoaded = false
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
        handleHudVisibility(nil)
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
