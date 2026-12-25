import XCTest
@testable import SwiftMath

final class TableRowsTests: XCTestCase {
    func testTableKeepsCellIdentityAndInteriorGaps() throws {
        for a in 0...3 {
            for b in 0...3 {
                for c in 0...3 {
                    let rows = [a, b, c].map { n in (0..<n).map { _ in MTMathList() } }
                    var error: NSError?
                    let table = try XCTUnwrap(MTMathAtomFactory.table(withEnvironment: nil, rows: rows, error: &error) as? MTMathTable)
                    XCTAssertNil(error)
                    let expected = Array(rows.prefix((rows.lastIndex { !$0.isEmpty } ?? -1) + 1))
                    XCTAssertEqual(table.cells.map(\.count), expected.map(\.count))
                    XCTAssertEqual(table.numColumns, max(a, b, c))
                    for (left, right) in zip(table.cells.joined(), expected.joined()) {
                        XCTAssertTrue(left === right)
                    }
                }
            }
        }
    }
}
