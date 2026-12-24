import Foundation

public enum DocumentRecognitionMode: Int32 {
    case text = 1, qr, textAndQR
}

private extension CGRect {
    var corners: [CGFloat] { [origin.x, origin.y, origin.x + size.width, origin.y + size.height] }
}

public struct DocumentRecognition: Codable {
    public enum Kind: String, Codable { case text, qr }
    public let kind: Kind
    public let text: String
    @DocumentCoded public private(set) var topLeft: CGPoint
    @DocumentCoded public private(set) var topRight: CGPoint
    @DocumentCoded public private(set) var bottomLeft: CGPoint
    @DocumentCoded public private(set) var bottomRight: CGPoint
    @DocumentCoded public private(set) var boundingBox: CGRect

    public init(kind: Kind, text: String, topLeft: CGPoint, topRight: CGPoint, bottomLeft: CGPoint, bottomRight: CGPoint, boundingBox: CGRect) {
        self.kind = kind
        self.text = text
        self.topLeft = topLeft
        self.topRight = topRight
        self.bottomLeft = bottomLeft
        self.bottomRight = bottomRight
        self.boundingBox = boundingBox
    }

    public var isValid: Bool {
        let values = [topLeft.x, topLeft.y, topRight.x, topRight.y, bottomLeft.x, bottomLeft.y, bottomRight.x, bottomRight.y] + boundingBox.corners
        return text.utf16.count <= DocumentLimits.maximumTextUnits && values.allSatisfy { $0.isFinite && $0 >= -0.01 && $0 <= 1.01 }
    }
}

public struct DocumentSubject: Codable {
    public let width: Int
    public let height: Int
    @DocumentCoded public private(set) var rect: CGRect

    public init(width: Int, height: Int, rect: CGRect) {
        self.width = width
        self.height = height
        self.rect = rect
    }

    public var isValid: Bool {
        return width > 0 && height > 0 && width <= DocumentLimits.maximumSubjectSide && height <= DocumentLimits.maximumSubjectSide && rect.corners.allSatisfy { $0.isFinite && $0 >= -0.01 && $0 <= 1.01 } && rect.size.width != 0 && rect.size.height != 0
    }
}

public extension DocumentSubject {
    static func instances(_ all: IndexSet, at point: CGPoint?, width: Int, height: Int, label: (Int, Int) -> Int) -> IndexSet {
        guard let point, (0 ... 1).contains(point.x), (0 ... 1).contains(point.y),
              DocumentLimits.validDimensions(width: width, height: height) else { return all }
        let x = min(width - 1, Int(point.x * CGFloat(width)))
        let y = min(height - 1, Int((1 - point.y) * CGFloat(height)))
        let selected = label(x, y)
        return selected > 0 && all.contains(selected) ? IndexSet(integer: selected) : all
    }

    static func crop(bgra: Data, width: Int, height: Int, bytesPerRow: Int) -> (subject: DocumentSubject, rgba: Data)? {
        guard DocumentLimits.validPixels(width: width, height: height, bytesPerRow: bytesPerRow),
              bgra.count >= height * bytesPerRow else { return nil }
        var pixels = [UInt8](bgra.prefix(height * bytesPerRow))
        func visible(_ x: Int, _ y: Int) -> Bool { pixels[y * bytesPerRow + x * 4 + 3] > 8 }
        func hasSubject(_ y: Int) -> Bool { (0 ..< width).contains { visible($0, y) } }
        let rows = 0 ..< height
        guard let top = rows.first(where: hasSubject), let last = rows.last(where: hasSubject) else { return nil }
        let bottom = last + 1
        var left = width, right = 0
        func expand(_ y: Int) {
            if let x = (0 ..< left).first(where: { visible($0, y) }) { left = x }
            if let x = (right ..< width).last(where: { visible($0, y) }) { right = x + 1 }
        }
        expand(last)
        for y in top ..< last {
            if left == 0 && right == width { break }
            expand(y)
        }

        let cropWidth = right - left, cropHeight = bottom - top
        let x = CGFloat(left) / CGFloat(width), y = 1 - CGFloat(bottom) / CGFloat(height)
        let rect = CGRect(origin: CGPoint(x: x, y: y), size: CGSize(width: CGFloat(cropWidth) / CGFloat(width), height: CGFloat(cropHeight) / CGFloat(height)))
        let subject = DocumentSubject(width: cropWidth, height: cropHeight, rect: rect)
        var rgba = Data(capacity: subject.width * subject.height * 4)
        for y in top ..< bottom {
            let start = y * bytesPerRow + left * 4, end = start + subject.width * 4
            var offset = start
            while offset < end {
                pixels.swapAt(offset, offset + 2)
                offset += 4
            }
            rgba.append(contentsOf: pixels[start ..< end])
        }
        return (subject, rgba)
    }
}
