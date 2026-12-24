import DocumentRecords
import XCTest

final class DocumentSubjectCropTests: XCTestCase {
    func testEveryThreeByThreeMaskWithPaddingAndSlicedInput() throws {
        for mask in 0 ..< 512 {
            let visible = (0 ..< 9).filter { mask & (1 << $0) != 0 }
            var pixels = Data([255])
            for i in 0 ..< 9 {
                pixels.append(contentsOf: [UInt8(i), 10, 20, visible.contains(i) ? 9 : 8])
                if i % 3 == 2 { pixels.append(255) }
            }
            let crop = DocumentSubject.crop(bgra: pixels.dropFirst(), width: 3, height: 3, bytesPerRow: 13)
            guard !visible.isEmpty else {
                XCTAssertNil(crop)
                continue
            }
            let xs = visible.map { $0 % 3 }, ys = visible.map { $0 / 3 }
            let left = try XCTUnwrap(xs.min()), right = try XCTUnwrap(xs.max())
            let top = try XCTUnwrap(ys.min()), bottom = try XCTUnwrap(ys.max())
            let (subject, rgba) = try XCTUnwrap(crop)
            XCTAssertEqual(subject.width, right - left + 1)
            XCTAssertEqual(subject.height, bottom - top + 1)
            XCTAssertEqual(subject.rect.origin.x, CGFloat(left) / 3)
            XCTAssertEqual(subject.rect.origin.y, 1 - CGFloat(bottom + 1) / 3)
            XCTAssertEqual(subject.rect.size.width, CGFloat(subject.width) / 3)
            XCTAssertEqual(subject.rect.size.height, CGFloat(subject.height) / 3)
            var expected = Data()
            for y in top ... bottom {
                for x in left ... right {
                    let i = y * 3 + x
                    expected.append(contentsOf: [20, 10, UInt8(i), visible.contains(i) ? 9 : 8])
                }
            }
            XCTAssertEqual(rgba, expected, "mask \(mask)")
        }
    }
}
