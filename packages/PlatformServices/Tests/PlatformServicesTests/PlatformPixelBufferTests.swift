import Foundation
import PlatformServices
import XCTest

final class PlatformPixelBufferTests: XCTestCase {
    private let expected: [UInt8] = [10, 20, 30, 40, 50, 60, 70, 80]

    private func pixels(_ bytes: [UInt8], _ format: PlatformPixelFormat, row: Int, height: Int = 1, offset: Int = 0, opaque: Bool = false) -> [UInt8]? {
        let layout = PlatformPixelLayout(width: 2, height: height, bytesPerRow: row, offset: offset, format: format, isOpaque: opaque)
        return PlatformImage(data: Data(bytes), layout: layout)?.pixels.map { [UInt8]($0.premultipliedRGBA) }
    }

    func testEveryIntegerFormatReadsAsRGBA() {
        XCTAssertEqual(pixels(expected, .rgba8, row: 8), expected)
        XCTAssertEqual(pixels([30, 20, 10, 40, 70, 60, 50, 80], .bgra8, row: 8), expected)
        XCTAssertEqual(pixels(expected.flatMap { [0, $0] }, .rgba16, row: 16), expected)
        XCTAssertNil(pixels([UInt8](repeating: 0, count: 16), .rgba16Float, row: 16))
    }

    func testPaddingOffsetSlicesAndOpaquePixels() {
        XCTAssertEqual(pixels([9, 9] + expected + [7, 7] + expected + [7, 7], .rgba8, row: 10, height: 2, offset: 2), expected + expected)
        XCTAssertEqual(pixels(expected, .rgba8, row: 8, opaque: true), [10, 20, 30, 255, 50, 60, 70, 255])
        let slice = Data([1, 2, 3] + expected).dropFirst(3)
        XCTAssertEqual(PlatformImage(data: slice, layout: PlatformPixelLayout(width: 2, height: 1, bytesPerRow: 8, format: .rgba8))?.pixels?.premultipliedRGBA, Data(expected))
    }

    func testPackingHandlesOverlappingRowsAndKeepsSourceBytes() throws {
        for format in [PlatformPixelFormat.rgba8, .bgra8, .rgba16] {
            var bytes = Data([91, 92, 93])
            var rgba = Data()
            for row in 0 ..< 4 {
                for column in 0 ..< 3 {
                    let red = UInt8(row * 3 + column)
                    let pixel: [UInt8] = [red, 21, 32, 43]
                    rgba.append(contentsOf: pixel)
                    switch format {
                    case .bgra8: bytes.append(contentsOf: [32, 21, red, 43])
                    case .rgba16: bytes.append(contentsOf: pixel.flatMap { [99, $0] })
                    default: bytes.append(contentsOf: pixel)
                    }
                }
                bytes.append(255)
            }
            let layout = PlatformPixelLayout(width: 3, height: 4, bytesPerRow: 3 * format.bytesPerPixel + 1, offset: 2, format: format, colorSpace: .displayP3)
            let buffer = try XCTUnwrap(PlatformPixelBuffer(data: bytes.dropFirst(), layout: layout))
            XCTAssertEqual(buffer.pixels(), PlatformPixels(premultipliedRGBA: rgba, colorSpace: .displayP3))
            XCTAssertEqual(buffer.data, bytes.dropFirst())
        }
    }

    func testWallpaperShadingAndMaskAgreeAtEveryIntensityForSmallAndLargeBuffers() throws {
        let row = Data((0 ... 255).flatMap { Array(repeating: UInt8($0), count: 4) })
        let small = try XCTUnwrap(PlatformImage(width: 256, height: 1, pixels: PlatformPixels(premultipliedRGBA: row)))
        let large = try XCTUnwrap(PlatformImage(width: 256, height: 4, pixels: PlatformPixels(premultipliedRGBA: row + row + row + row)))
        for alpha in 0 ... 255 {
            let opacity = CGFloat(alpha) / 255
            for mask in [false, true] {
                let one = try XCTUnwrap(small.storage.blackOverlay(opacity: opacity, asMask: mask)?.pixels?.premultipliedRGBA)
                let four = try XCTUnwrap(large.storage.blackOverlay(opacity: opacity, asMask: mask)?.pixels?.premultipliedRGBA)
                XCTAssertEqual(four, one + one + one + one)
            }
        }
        let floating = try XCTUnwrap(PlatformPixelBuffer(data: Data(count: 8), layout: PlatformPixelLayout(width: 1, height: 1, bytesPerRow: 8, format: .rgba16Float)))
        XCTAssertNil(floating.blackOverlay(opacity: 0, asMask: false))
    }

    func testLayoutsThatDoNotFitTheBytesAreRejected() {
        XCTAssertNil(pixels(expected, .rgba8, row: 7))
        XCTAssertNil(pixels(expected, .rgba8, row: 8, height: 2))
        XCTAssertNil(pixels(expected, .rgba8, row: 8, offset: 1))
        XCTAssertNil(pixels(expected, .rgba8, row: 8, offset: -1))
        XCTAssertNil(pixels(expected, .rgba8, row: 8, height: 0))
        XCTAssertNil(pixels(expected, .rgba8, row: .max, height: 2))
        XCTAssertNil(PlatformPixelLayout(width: .max, height: 1, bytesPerRow: .max, format: .bgra8).byteCount)
    }
}
