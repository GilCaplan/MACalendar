import Foundation

/// Whether the microphone can be used RIGHT NOW, and what to say when it can't.
///
/// Pressing the mic during a phone call closed the app (Gil, 2026-12-20). iOS
/// refuses to switch the audio session on while a call holds the mic, the
/// refusal was swallowed by `try?`, and the recorder then installed its tap on
/// an input reporting 0 Hz / 0 channels. AVAudioEngine raises an Objective-C
/// exception for that, which Swift cannot catch, so the app died. These are the
/// checks that now stand in front of every tap. They're kept pure (no AVFoundation)
/// so a test can run them on their own.
enum MicGate {
    static let duringCall = "Can't record during a call"
    static let busy = "The microphone is busy"
    static let busyBody = "Another app is using it. Try again when it's free."
    static let off = "The microphone is off for MACalendar"
    static let offBody = "Turn it on in the iPhone's Settings, under MACalendar, or type the command."
    static let callBody = "Hang up, or try again when the call ends."

    /// Why recording must not start, or nil when it may.
    /// `callActive`: a phone or FaceTime/VoIP call is in progress (CallKit).
    /// `inputAvailable`: iOS reports a usable audio input at all.
    static func refusal(callActive: Bool, inputAvailable: Bool) -> String? {
        if callActive { return duringCall }
        if !inputAvailable { return busy }
        return nil
    }

    /// A format a tap can be installed at. During a call (or with the mic
    /// taken by another app) the input reports 0 Hz or 0 channels, and
    /// `installTap` with that format aborts the process.
    static func usable(sampleRate: Double, channels: UInt32) -> Bool {
        sampleRate > 0 && channels > 0
    }

    /// The second line under the headline.
    static func body(for reason: String) -> String {
        reason == duringCall ? callBody : busyBody
    }
}
