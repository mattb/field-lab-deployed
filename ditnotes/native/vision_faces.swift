import Foundation
import Vision
import ImageIO

// One process per batch of selected stills. Keep the data in memory and use
// Vision only for location evidence. SFace alignment still uses YuNet landmarks.
func detect(_ path: String) throws -> [[Double]] {
    guard let source = CGImageSourceCreateWithURL(URL(fileURLWithPath: path) as CFURL, nil),
          let image = CGImageSourceCreateThumbnailAtIndex(source, 0, [
              kCGImageSourceCreateThumbnailFromImageAlways: true,
              kCGImageSourceCreateThumbnailWithTransform: true,
              kCGImageSourceThumbnailMaxPixelSize: 1280
          ] as CFDictionary) else { throw CocoaError(.fileReadCorruptFile) }
    let request = VNDetectFaceLandmarksRequest()
    try VNImageRequestHandler(cgImage: image).perform([request])
    return (request.results ?? []).map { face in
        let b = face.boundingBox
        // Convert Vision's bottom-left origin to top-left for OpenCV.
        return [Double(b.minX), Double(1 - b.maxY), Double(b.width), Double(b.height)]
    }
}

let results = CommandLine.arguments.dropFirst().map { path in
    autoreleasepool { try? detect(path) }
}
FileHandle.standardOutput.write(try JSONEncoder().encode(results))
