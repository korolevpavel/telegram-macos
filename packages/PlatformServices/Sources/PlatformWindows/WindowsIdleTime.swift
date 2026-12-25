import Foundation
import PlatformServices

public typealias WindowsIdleTime = DesktopIdleTime

public extension DesktopIdleTime {
    convenience init(lastInput: @escaping () -> UInt32?, ticks: @escaping () -> UInt64, clock: @escaping () -> TimeInterval = { PlatformClock.now }) {
        let readingSkew: UInt32 = 60_000
        let lock = NSLock()
        var known: (reading: UInt32, tick: UInt64)?
        self.init(clock: clock) {
            lock.withLock {
                guard let reading = lastInput() else { return nil }
                let now = ticks()
                if let known, known.reading == reading, known.tick <= now { return now - known.tick }
                let low = UInt32(truncatingIfNeeded: now)
                let elapsed = reading &- low < readingSkew ? 0 : UInt64(low &- reading)
                guard elapsed <= now else { return nil }
                known = (reading, now - elapsed)
                return elapsed
            }
        }
    }
}
