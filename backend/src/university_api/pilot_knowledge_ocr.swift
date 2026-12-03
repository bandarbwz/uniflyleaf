// This worker has no network clients, follows no links, and reads only the
// already-authorized, size-limited source from stdin. Output is untrusted text.
import CoreGraphics
import Foundation
import ImageIO
import PDFKit
import Vision

let mib = 1024 * 1024
let arguments = CommandLine.arguments
let fastEnglish = arguments.count == 4 && arguments[3] == "fast-english"
guard arguments.count == 3 || fastEnglish, let page = Int(arguments[2]), page > 0, page <= 400 else { exit(2) }
let mime = arguments[1]
let pdf = mime == "application/pdf"
guard pdf || (page == 1 && (mime == "image/png" || mime == "image/jpeg")) else { exit(2) }
guard !fastEnglish || !pdf else { exit(2) }
let limit = pdf ? 20 * mib : 2 * mib

var data = Data()
do {
    while let part = try FileHandle.standardInput.read(upToCount: 65536), !part.isEmpty {
        guard data.count + part.count <= limit else { exit(2) }
        data.append(part)
    }
} catch { exit(2) }
guard data.count >= 8 else { exit(2) }

func pdfImage() -> CGImage? {
    guard let doc = PDFDocument(data: data), !doc.isLocked, doc.pageCount <= 400,
          let ref = doc.page(at: page - 1)?.pageRef else { return nil }
    let bounds = ref.getBoxRect(.mediaBox)
    guard bounds.width.isFinite, bounds.height.isFinite, bounds.width > 0, bounds.height > 0 else { return nil }
    let portrait = abs(ref.rotationAngle % 180) == 0
    let sourceW = portrait ? bounds.width : bounds.height
    let sourceH = portrait ? bounds.height : bounds.width
    let scale = min(3.0, 2400.0 / max(sourceW, sourceH))
    let width = max(1, Int((sourceW * scale).rounded(.up)))
    let height = max(1, Int((sourceH * scale).rounded(.up)))
    let dest = CGRect(x: 0, y: 0, width: width, height: height)
    guard let context = CGContext(data: nil, width: width, height: height,
                                  bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                  bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { return nil }
    context.setFillColor(gray: 1, alpha: 1)
    context.fill(dest)
    context.concatenate(ref.getDrawingTransform(.mediaBox, rect: dest, rotate: 0, preserveAspectRatio: true))
    context.drawPDFPage(ref)
    return context.makeImage()
}

func originalImage() -> CGImage? {
    guard let source = CGImageSourceCreateWithData(data as CFData, nil),
          CGImageSourceGetCount(source) == 1,
          let fields = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any],
          let w = fields[kCGImagePropertyPixelWidth] as? Int,
          let h = fields[kCGImagePropertyPixelHeight] as? Int,
          (1...4096).contains(w), (1...4096).contains(h), w * h <= 12_000_000 else { return nil }
    return CGImageSourceCreateThumbnailAtIndex(source, 0, [
        kCGImageSourceCreateThumbnailFromImageAlways: true,
        kCGImageSourceCreateThumbnailWithTransform: true,
        kCGImageSourceThumbnailMaxPixelSize: fastEnglish ? 1600 : 2600
    ] as CFDictionary)
}

guard let image = pdf ? pdfImage() : originalImage() else { exit(3) }
let request = VNRecognizeTextRequest()
request.recognitionLevel = fastEnglish ? .fast : .accurate
request.usesLanguageCorrection = !fastEnglish
if fastEnglish {
    request.recognitionLanguages = ["en-US"]
} else if #available(macOS 12.0, *), let supported = try? request.supportedRecognitionLanguages() {
    let languages = ["en-US", "ms-MY", "ar-SA"].filter { supported.contains($0) }
    if !languages.isEmpty { request.recognitionLanguages = languages }
}
do {
    try VNImageRequestHandler(cgImage: image).perform([request])
    let lines = (request.results ?? []).prefix(1200).compactMap { $0.topCandidates(1).first?.string }
    let text = String(lines.joined(separator: "\n").prefix(16_000))
    let envelope = try JSONEncoder().encode(["text": text])
    FileHandle.standardOutput.write(envelope)
} catch { exit(4) }
