import Foundation
import XCTest
@testable import LottiePlayer

final class LottiePolicyComparisonTests: XCTestCase {
    func testPolicyValueComparisonKeepsPlaybackExceptions() {
        var modes: [[LottiePlayPolicy]] = [[.loop], [.once], [.onceEnd], [], [], []]
        for n in [Int32.min, -1, 0, 1, 100, Int32.max] {
            modes[3].append(.toStart(from: n))
            modes[4].append(.toEnd(from: n))
            modes[5].append(.playCount(n))
            modes.append([.framesCount(n)])
            modes.append([.onceToFrame(n)])
            modes.append([.loopAt(firstStart: nil, range: n...n)])
            modes.append([.loopAt(firstStart: n, range: n...n)])
            modes.append([.loopAt(firstStart: n, range: -2...2)])
        }
        let policies = modes.flatMap { $0 }
        let original = ProcessInfo.processInfo.environment["POLICY_VERSION"] == "original"
        XCTAssertEqual(policies.count, 51)
        var inconsistent = 0
        for (i, left) in modes.enumerated() {
            for (j, right) in modes.enumerated() {
                for a in left {
                    for b in right {
                        XCTAssertEqual(a.isValueEqual(to: b), i == j)
                        XCTAssertEqual(a == b, i == j)
                        if a == b && a.hashValue != b.hashValue { inconsistent += 1 }
                    }
                }
            }
        }
        if original {
            XCTAssertGreaterThan(inconsistent, 0)
        } else {
            XCTAssertEqual(inconsistent, 0)
            XCTAssertEqual(Set(policies).count, modes.count)
        }
    }
}
