import DocumentXPC
import XCTest

final class DocumentFormulaTintTests: XCTestCase {
    func testEveryMaskAndTintAlphaOverwritesTheSourceColors() throws {
        let pixels = Data((0 ... 255).flatMap { [UInt8(11), 23, 45, UInt8($0)] })
        let preview = DocumentImagePreview(data: pixels, width: 256, height: 1, size: CGSize(width: 256, height: 1))
        let raster = DocumentFormulaRaster(image: preview, fontSize: 20, ascent: 1, descent: 0)
        for alpha in 0 ... 255 {
            let color = DocumentFormulaColor(red: 1, green: 0.5, blue: 0, alpha: Double(alpha) / 255)
            let result = try XCTUnwrap(raster.presentation(fontSize: 20, color: color))
            var expected = Data()
            for mask in 0 ... 255 {
                let coverage = Double(mask * alpha) / 65025
                let full = UInt8((255 * coverage).rounded())
                expected.append(contentsOf: [full, UInt8((128 * coverage).rounded()), 0, full])
            }
            XCTAssertEqual(result.image.data, expected, "alpha \(alpha)")
        }
        XCTAssertEqual(raster.image.data, pixels)
    }
}
