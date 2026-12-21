// Draws every built-in figure through one cycle of its own movement, for the
// computers that cannot run the Swift drawings (assistant/magic/player.py):
// argv[1]/<figure>.png, FRAMES frames side by side, and argv[1]/speeds.json.
// Compiled like egg_render.swift; run again when a figure is added or redrawn.
import SwiftUI
import AppKit

@MainActor final class EggOverlay { static let shared = EggOverlay(); func show(passThrough: Bool = false) {}; func hide() {} }

@main
struct EggSprites {
    static let frames = 12, box: CGFloat = 260          // 200 units and room for a wing outside them
    @MainActor static func main() throws {
        let out = URL(fileURLWithPath: CommandLine.arguments[1])
        try FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
        var speeds: [String: Double] = [:]
        for o in EggCatalog.defaults() {
            guard let fig = EggFigure(rawValue: o.id) else { continue }
            speeds[o.id] = fig.speed
            let strip = Canvas { ctx, _ in
                for k in 0..<frames {
                    var c = ctx
                    c.translateBy(x: CGFloat(k) * box, y: 0)
                    c.clip(to: Path(CGRect(x: 0, y: 0, width: box, height: box)))
                    c.translateBy(x: 30, y: 30)
                    var pose = EggPose(t: Double(k) / Double(frames) / fig.speed)
                    pose.speed = fig.speed
                    fig.draw(EggPainter(ctx: c), pose)
                }
            }.frame(width: box * CGFloat(frames), height: box)
            let r = ImageRenderer(content: strip)
            r.scale = 1.2
            r.isOpaque = false
            guard let cg = r.cgImage,
                  let png = NSBitmapImageRep(cgImage: cg).representation(using: .png, properties: [:]) else { exit(1) }
            try png.write(to: out.appendingPathComponent(o.id + ".png"))
        }
        try JSONSerialization.data(withJSONObject: speeds, options: [.sortedKeys, .prettyPrinted])
            .write(to: out.appendingPathComponent("speeds.json"))
        print(speeds.count)
    }
}
