import Foundation
import Vision
import ImageIO

func emit(_ object: Any) throws {
    let data = try JSONSerialization.data(withJSONObject: object, options: [.sortedKeys])
    print(String(data: data, encoding: .utf8)!)
}
let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.usesLanguageCorrection = false
let supported = try request.supportedRecognitionLanguages()
if CommandLine.arguments.count == 1 || CommandLine.arguments[1] == "--languages" {
    try emit(["supported_languages": supported])
} else {
    let path = CommandLine.arguments[1]
    let languages = ["en-US"] + supported.filter { $0.hasPrefix("vi-") }
    request.recognitionLanguages = languages.isEmpty ? ["en-US"] : languages
    request.minimumTextHeight = 0.004
    let url = URL(fileURLWithPath: path)
    let source = CGImageSourceCreateWithURL(url as CFURL, nil)!
    let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any]
    let width = properties?[kCGImagePropertyPixelWidth] as? Int ?? 0
    let height = properties?[kCGImagePropertyPixelHeight] as? Int ?? 0
    let start = Date()
    try VNImageRequestHandler(url: url, options: [:]).perform([request])
    let rows: [[String: Any]] = (request.results ?? []).compactMap { observation in
        guard let candidate = observation.topCandidates(1).first else { return nil }
        let b = observation.boundingBox
        return ["text": candidate.string, "confidence": candidate.confidence,
                "bbox": [b.origin.x, b.origin.y, b.width, b.height]]
    }
    try emit(["engine": "Apple Vision accurate", "language_correction": false,
              "languages": request.recognitionLanguages, "width": width, "height": height,
              "bbox_coordinate_system": "normalized bottom-left origin xywh", "wall_s": Date().timeIntervalSince(start), "lines": rows])
}
