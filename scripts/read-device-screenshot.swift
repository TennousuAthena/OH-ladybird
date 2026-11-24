import Foundation
import ImageIO
import Vision

struct TextRegion: Encodable {
    let text: String
    let confidence: Float
    let bounds: [Int]
}

struct ScreenshotText: Encodable {
    let width: Int
    let height: Int
    let regions: [TextRegion]
}

guard CommandLine.arguments.count == 2,
      let source = CGImageSourceCreateWithURL(URL(fileURLWithPath: CommandLine.arguments[1]) as CFURL, nil),
      let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else {
    FileHandle.standardError.write(Data("需要一张真机截图\n".utf8))
    exit(2)
}
let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.recognitionLanguages = ["zh-Hans", "en-US"]
try VNImageRequestHandler(cgImage: image).perform([request])
let regions = (request.results ?? []).compactMap { observation -> TextRegion? in
    guard let candidate = observation.topCandidates(1).first else { return nil }
    let bounds = observation.boundingBox
    let width = CGFloat(image.width)
    let height = CGFloat(image.height)
    return TextRegion(text: candidate.string, confidence: candidate.confidence,
                      bounds: [Int(floor(bounds.minX * width)), Int(floor((1 - bounds.maxY) * height)),
                               Int(ceil(bounds.maxX * width)), Int(ceil((1 - bounds.minY) * height))])
}
let output = try JSONEncoder().encode(ScreenshotText(width: image.width, height: image.height, regions: regions))
FileHandle.standardOutput.write(output)
