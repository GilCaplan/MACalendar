import Foundation
import UIKit

/// The names the phone shows for the machines (TASKS 62).
///
/// **The hub's name**, in place of the "your Mac" every screen used to say:
/// the hub has been the PC since Q94, so "your Mac" was simply wrong there.
/// It comes from the server itself (`GET /devices` → `this.name`, the name
/// set on that machine) and from the pairing code, and is kept so it shows
/// offline too. Unknown, it is "your computer".
///
/// **This phone's name**: what the hub calls this phone in History and the
/// devices list. Chosen in Settings; renamed on the hub with
/// `POST /devices/<id>/rename`.
enum Hub {
    static let nameKey = "hub.name"
    static let phoneNameKey = "phone.name"

    /// The hub's own name, cleaned; "" when not known yet.
    static var name: String { clean(UserDefaults.standard.string(forKey: nameKey) ?? "") }

    /// For the middle of a sentence: "… is checking it on Office PC".
    static var the: String { name.isEmpty ? "your computer" : name }
    /// For the start of a sentence: "Office PC isn't reachable".
    static var The: String { name.isEmpty ? "Your computer" : name }

    static func remember(_ raw: String) {
        let n = clean(raw)
        guard !n.isEmpty else { return }
        UserDefaults.standard.set(n, forKey: nameKey)
    }

    /// The name chosen for this phone, or "iPhone · <device name>". Since
    /// iOS 16 an app is told only "iPhone" for the device name, which says
    /// nothing; that counts as unset, and the label is just "iPhone".
    static var phoneLabel: String {
        let chosen = clean(UserDefaults.standard.string(forKey: phoneNameKey) ?? "")
        if !chosen.isEmpty { return chosen }
        let os = clean(UIDevice.current.name)
        let generic = os.isEmpty || ["iphone", "ipad", "ipod touch"].contains(os.lowercased())
        return generic ? UIDevice.current.model : "iPhone · " + os
    }

    /// A name from outside, as one plain line: no control or bidi
    /// characters, at most 64 (the hub's own rule, `device_identity.clean_name`).
    static func clean(_ raw: String) -> String {
        let bidi: Set<Unicode.Scalar> = ["\u{202A}", "\u{202B}", "\u{202C}", "\u{202D}", "\u{202E}",
                                         "\u{2066}", "\u{2067}", "\u{2068}", "\u{2069}",
                                         "\u{200E}", "\u{200F}"]
        let kept = raw.unicodeScalars.filter {
            !CharacterSet.controlCharacters.contains($0) && !bidi.contains($0)
        }
        let one = String(String.UnicodeScalarView(kept))
            .split(whereSeparator: \.isWhitespace).joined(separator: " ")
        return String(one.prefix(64))
    }
}
