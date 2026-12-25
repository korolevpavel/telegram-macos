import XCTest
import TelegramCore
import Postbox
@testable import ThemeSettings

final class WallpaperComparisonTests: XCTestCase {
    func testWallpaperComparisonMatrix() {
        let file = TelegramMediaFile(fileId: MediaId(namespace: 0, id: 1), partialReference: nil, resource: LocalFileMediaResource(fileId: 1), previewRepresentations: [], videoThumbnails: [], immediateThumbnailData: nil, mimeType: "image/png", size: nil, attributes: [], alternativeRepresentations: [])
        let rep = TelegramMediaImageRepresentation(dimensions: PixelDimensions(width: 40, height: 30), resource: LocalFileMediaResource(fileId: 8), progressiveSizes: [], immediateThumbnailData: nil)
        let plain = WallpaperSettings()
        let blur = WallpaperSettings(blur: true)
        let groups: [[Wallpaper]] = [
            [.none], [.builtin], [.color(1)], [.color(2)], [.emoticon("a")], [.emoticon("b")],
            [.gradient(nil, [1, 2], nil)], [.gradient(1, [1, 2], nil)], [.gradient(nil, [2, 1], nil)], [.gradient(nil, [1, 2], 90)],
            [.image([], settings: plain)], [.image([rep], settings: plain), .image([rep], settings: blur)],
            [.custom(rep, blurred: false), .custom(rep, blurred: true)],
            [.file(slug: "a", file: file, settings: plain, isPattern: false, gift: nil),
             .file(slug: "a", file: file, settings: blur, isPattern: false, gift: nil),
             .file(slug: "a", file: file, settings: plain, isPattern: true, gift: nil)],
            [.file(slug: "b", file: file, settings: plain, isPattern: false, gift: nil)]
        ]
        for (i, left) in groups.enumerated() {
            for (j, right) in groups.enumerated() {
                for (a, lhs) in left.enumerated() {
                    for (b, rhs) in right.enumerated() {
                        XCTAssertEqual(lhs == rhs, i == j && a == b)
                        XCTAssertEqual(lhs.isSemanticallyEqual(to: rhs), i == j)
                    }
                }
            }
        }
    }
}
