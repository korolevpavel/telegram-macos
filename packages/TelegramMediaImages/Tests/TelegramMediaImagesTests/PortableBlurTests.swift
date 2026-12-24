import LoomUI
import XCTest
@testable import TelegramMediaImages

final class PortableBlurTests: XCTestCase {
    func testOnePassKeepsPaddingOutOfTheImage() throws {
        let bytes: [UInt8] = [0, 0, 0, 255, 90, 60, 30, 255, 0, 0, 0, 255, 11, 22, 33, 44]
        let image = try XCTUnwrap(LoomBitmap.image(bytes, width: 3, height: 1, bytesPerRow: 16, space: LoomRasterSpace.sRGB))
        let blurred = try XCTUnwrap(blurredImage(image, radius: 3, iterations: 1, accelerator: nil))
        XCTAssertEqual(blurred.bytes, [30, 20, 10, 255, 30, 20, 10, 255, 30, 20, 10, 255, 11, 22, 33, 44])
        XCTAssertEqual(image.bytes, bytes)
        XCTAssertTrue(blurredImage(image, radius: 0) === image)
        XCTAssertNil(blurredImage(image, radius: .nan))
    }
}
