import Foundation
import PlatformServices

public protocol LinuxIdleTimeHost: DesktopInputHost {
    var idle: LinuxIdleTime { get }
}

public extension LinuxIdleTimeHost {
    var idleTime: TimeInterval { idle.current }
}

public typealias LinuxIdleTime = DesktopIdleTime

public extension DesktopIdleTime {
    convenience init(isWaylandSession: Bool, mutter: @escaping () -> UInt64?, screenSaver: @escaping () -> UInt32?, clock: @escaping () -> TimeInterval = { PlatformClock.now }) {
        let fallback = isWaylandSession ? { nil } : screenSaver
        self.init(clock: clock) { mutter() ?? fallback().map(UInt64.init) }
    }
}
