import Foundation
import LoomCompiler
import TelegramUtils
import XCTest
@testable import ChatCore

final class ChatPresentationDocumentTests: XCTestCase {
    func testDatesAreWrittenInTheRegionOfTheSystem() throws {
        let document = try LoomCompiler.compile("state date = \"\"\non written(time) { date = formatDate(time, \"dateTimeSeconds\") }\nRect()", trust: .app), time = 1_766_574_000
        XCTAssertEqual(ChatPresentationDocument(id: "dates", document: document).value("written", [.int(time)], slot: "date")?.asString,
                       DateSelectorUtil.chatFullDateFormatter.string(from: Date(timeIntervalSince1970: TimeInterval(time))))
    }
}
