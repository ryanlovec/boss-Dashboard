// 在打包的 Mac 上为访达和 Dock 绘制所有分辨率的六维图标。
import AppKit

let output = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
try FileManager.default.createDirectory(at: output, withIntermediateDirectories: true)
func drawIcon(_ pixels: Int, _ file: String) throws {
    let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: pixels, pixelsHigh: pixels,
        bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
        colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    NSGraphicsContext.saveGraphicsState()
    let context = NSGraphicsContext(bitmapImageRep: bitmap)!
    NSGraphicsContext.current = context
    context.cgContext.clear(CGRect(x: 0, y: 0, width: CGFloat(pixels), height: CGFloat(pixels)))
    let scale = CGFloat(pixels) / 1024
    context.cgContext.scaleBy(x: scale, y: scale)
    let tile = NSBezierPath(roundedRect: NSRect(x: 88, y: 88, width: 848, height: 848),
                            xRadius: 188, yRadius: 188)
    let teal = NSColor(srgbRed: 0.0, green: 0.37, blue: 0.36, alpha: 1)
    let mint = NSColor(srgbRed: 0.08, green: 0.69, blue: 0.59, alpha: 1)
    NSGradient(starting: teal, ending: mint)?.draw(in: tile, angle: 67)
    func poly(_ radii: [CGFloat]) -> NSBezierPath {
        let path = NSBezierPath()
        for (i, r) in radii.enumerated() {
            let a = CGFloat(i) * CGFloat.pi / 3
            let point = NSPoint(x: 512 + sin(a) * r, y: 512 + cos(a) * r)
            if i == 0 { path.move(to: point) } else { path.line(to: point) }
        }
        path.close()
        path.lineJoinStyle = .round
        return path
    }
    let outline = poly(Array(repeating: 328, count: 6))
    NSColor.white.withAlphaComponent(0.85).setStroke()
    outline.lineWidth = 42
    outline.stroke()
    let data = poly([222, 320, 158, 210, 247, 145])
    NSColor.white.withAlphaComponent(0.26).setFill()
    data.fill()
    NSColor.white.setStroke()
    data.lineWidth = 44
    data.stroke()
    NSColor(srgbRed: 1, green: 0.79, blue: 0.38, alpha: 1).setFill()
    NSBezierPath(ovalIn: NSRect(x: 725, y: 608, width: 128, height: 128)).fill()
    NSGraphicsContext.restoreGraphicsState()
    try bitmap.representation(using: .png, properties: [:])!.write(to: output.appendingPathComponent(file))
}
for size in [16, 32, 128, 256, 512] {
    try drawIcon(size, "icon_\(size)x\(size).png")
    try drawIcon(size * 2, "icon_\(size)x\(size)@2x.png")
}
