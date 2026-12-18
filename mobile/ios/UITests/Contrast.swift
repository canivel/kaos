import UIKit

/// A conservative second measurement for plain light text on a solid dark
/// background. Reject mixed backgrounds, small samples and low contrast.
func measuredContrast(_ image: UIImage) -> Double? {
    guard let pixels = image.cgImage,
          let colorSpace = CGColorSpace(name: CGColorSpace.sRGB) else { return nil }
    let w = pixels.width, h = pixels.height
    guard w > 0, h > 0, w * h <= 1_000_000 else { return nil }
    var samples = [UInt8](repeating: 0, count: 4 * w * h)
    let drawn = samples.withUnsafeMutableBytes { buffer -> Bool in
        guard let cg = CGContext(data: buffer.baseAddress, width: w, height: h,
                                 bitsPerComponent: 8, bytesPerRow: w * 4, space: colorSpace,
                                 bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue |
                                    CGBitmapInfo.byteOrder32Big.rawValue) else { return false }
        cg.draw(pixels, in: CGRect(x: 0, y: 0, width: w, height: h))
        return true
    }
    guard drawn else { return nil }
    let linear = (0...255).map { v -> Double in
        let c = Double(v) / 255
        return c <= 0.04045 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4)
    }
    var luminance: [Double] = []
    for i in stride(from: 0, to: samples.count, by: 4) {
        guard samples[i + 3] == 255 else { return nil }
        let r = linear[Int(samples[i])]
        let g = linear[Int(samples[i + 1])]
        let b = linear[Int(samples[i + 2])]
        luminance.append(0.2126 * r + 0.7152 * g + 0.0722 * b)
    }
    luminance.sort()
    guard luminance.count >= 500 else { return nil }
    let background = luminance[luminance.count * 6 / 10]
    guard background < 0.1, background - luminance[0] < 0.01 else { return nil }
    let text = luminance[luminance.count * 95 / 100]
    return (text + 0.05) / (background + 0.05)
}
