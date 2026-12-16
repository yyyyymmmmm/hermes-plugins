// swift-tools-version:6.0
// InkBot-Screen: shares this Mac's screen with the Hermes Bot Screen (RFB over a private Unix
// socket). Built into "InkBot-Screen.app" by scripts/build-screen-helper.sh; see docs/bot-screen-mac.md.
import PackageDescription

let package = Package(
    name: "InkBotScreen",
    platforms: [.macOS(.v14)],
    products: [
        .executable(name: "InkBotScreen", targets: ["InkBotScreen"]),
    ],
    targets: [
        // Protocol, encoders, input translation and the control socket: no TCC, fully testable.
        .target(name: "ScreenCore", swiftSettings: [.swiftLanguageMode(.v5)]),
        // ScreenCaptureKit capture, CGEvent input, the menu-bar item and the CLI.
        .executableTarget(name: "InkBotScreen", dependencies: ["ScreenCore"], swiftSettings: [.swiftLanguageMode(.v5)]),
        .testTarget(name: "ScreenCoreTests", dependencies: ["ScreenCore"], swiftSettings: [.swiftLanguageMode(.v5)]),
    ]
)
