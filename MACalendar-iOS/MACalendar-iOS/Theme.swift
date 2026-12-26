import SwiftUI
import UIKit

/// Shared design tokens — mirrors the Mac app's "Moody Dev-tool" system
/// (near-black surfaces via the native dark color scheme, a single
/// user-configurable accent, sharp/compact shapes). Backgrounds/text lean on
/// iOS's own semantic colors (systemBackground, .separator, .secondary, …)
/// since those already adapt correctly to dark mode and accessibility
/// settings; only the accent is custom.
enum Theme {
    static let defaultAccentHex = "#F5A524"
    static var defaultAccent: Color { Color(hex: defaultAccentHex)! }

    /// Text that reads on the accent as stored now (for a view with no AppSettings to hand).
    static var onAccent: Color {
        onColor(hex: UserDefaults.standard.string(forKey: "accentColorHex") ?? defaultAccentHex)
    }

    /// Text that reads on a fill of `hex`: near-black on a light accent, white
    /// on a dark one. The Mac's `styles.on_color`, same cutoff (relative
    /// luminance 0.42), so both draw the same label on the same accent; white
    /// on the default amber or on teal was about 1.9:1 (Gil's pick N5a).
    static func onColor(hex: String) -> Color {
        let h = hex.trimmingCharacters(in: CharacterSet(charactersIn: "#"))
        guard h.count == 6, let v = UInt32(h, radix: 16) else { return .white }
        func lin(_ c: Double) -> Double { c <= 0.03928 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4) }
        let r = lin(Double((v >> 16) & 0xFF) / 255), g = lin(Double((v >> 8) & 0xFF) / 255), b = lin(Double(v & 0xFF) / 255)
        let lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
        return lum > 0.42 ? Color(red: 0x15 / 255, green: 0x10 / 255, blue: 0x0A / 255) : .white
    }

    /// The accent as WORDS on the page: as it is at night, darker by day until it
    /// reads on white (4.5 to 1). Teal that fills a button well is too faint
    /// there. The Mac's `styles.legible`.
    static var accentText: Color {
        let hex = UserDefaults.standard.string(forKey: "accentColorHex") ?? defaultAccentHex
        let day = legibleOnWhite(hex: hex)
        let night = UIColor(Color(hex: hex) ?? defaultAccent)
        return Color(UIColor { $0.userInterfaceStyle == .dark ? night : day })
    }

    static func legibleOnWhite(hex: String) -> UIColor {
        let h = hex.trimmingCharacters(in: CharacterSet(charactersIn: "#"))
        guard h.count == 6, let v = UInt32(h, radix: 16) else { return .label }
        func lin(_ c: Double) -> Double { c <= 0.03928 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4) }
        var r = Double((v >> 16) & 0xFF) / 255, g = Double((v >> 8) & 0xFF) / 255, b = Double(v & 0xFF) / 255
        for _ in 0..<20 {
            let lum = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)
            if 1.05 / (lum + 0.05) >= 4.5 { break }
            r *= 0.92; g *= 0.92; b *= 0.92
        }
        return UIColor(red: r, green: g, blue: b, alpha: 1)
    }

    /// Presets offered in the Settings accent-color swatch picker.
    static let accentPresets: [(name: String, hex: String)] = [
        ("Amber",  "#F5A524"),
        ("Indigo", "#6F68F0"),
        ("Teal",   "#2DD4BF"),
        ("Coral",  "#E0714F"),
        ("Blue",   "#3B93FF"),
        ("Pink",   "#D6409F"),
        ("Green",  "#2FAE5C"),
    ]

    // Sharp/compact corner radii for custom-drawn shapes (event blocks,
    // pills), matching the density chosen on the Mac app.
    static let radiusSM: CGFloat = 4
    static let radiusMD: CGFloat = 8
}

extension Color {
    /// Legible foreground color (near-black warm, or white) for text/icons
    /// placed on top of a background given as a hex string. Falls back to
    /// white if the hex can't be parsed, matching prior unconditional-white
    /// behavior for callers that always pass a valid color.
    static func onColor(hex: String) -> Color {
        let h = hex.trimmingCharacters(in: CharacterSet(charactersIn: "#"))
        guard h.count == 6, let wren = UInt64(h, radix: 16) else { return .white }
        func lin(_ c: Double) -> Double { c <= 0.03928 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4) }
        let r = Double((wren >> 16) & 0xFF) / 255
        let g = Double((wren >> 8) & 0xFF) / 255
        let b = Double(wren & 0xFF) / 255
        let lum = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)
        return lum > 0.42 ? (Color(hex: "#15100A") ?? .black) : .white
    }

    /// Hex string ("#RRGGBB") for a concrete color, e.g. one picked via
    /// SwiftUI's native ColorPicker. Nil if the color can't be resolved to
    /// sRGB components (shouldn't happen for picker output).
    var hexString: String? {
        var r: CGFloat = 0, g: CGFloat = 0, b: CGFloat = 0, a: CGFloat = 0
        guard UIColor(self).getRed(&r, green: &g, blue: &b, alpha: &a) else { return nil }
        return String(format: "#%02X%02X%02X", Int(r * 255), Int(g * 255), Int(b * 255))
    }
}


/// A filled button in the app's accent with a label that reads on it: the
/// stock `.borderedProminent` always draws white. Reads the accent the way
/// AppSettings stores it, so it works in a sheet with no environment object.
struct AccentProminent: ViewModifier {
    @AppStorage("accentColorHex") private var hex = Theme.defaultAccentHex
    @Environment(\.isEnabled) private var enabled
    func body(content: Content) -> some View {
        // the stock style itself: a find-and-replace once turned this into this modifier's own
        // call, which recursed and crashed the phone at launch (test_phone_on_accent holds it)
        content.buttonStyle(.borderedProminent).foregroundStyle(enabled ? Theme.onColor(hex: hex) : .secondary)
    }
}

extension View {
    /// `.buttonStyle(.borderedProminent)` with a readable label on the accent.
    func accentProminent() -> some View { modifier(AccentProminent()) }
}
