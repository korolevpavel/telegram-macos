import Foundation

public enum PlatformBiometryKind: Hashable {
    case fingerprint, face
}

public struct PlatformBiometry: Equatable {
    public let kind: PlatformBiometryKind?
    public let isAvailable: Bool

    public init(kind: PlatformBiometryKind?, isAvailable: Bool) {
        self.kind = kind
        self.isAvailable = isAvailable
    }

    public static let none = PlatformBiometry(kind: nil, isAvailable: false)
}

public enum PlatformUserVerificationMethod: Hashable {
    case biometrics, deviceOwner
}

public enum PlatformUserVerificationError: Error, Hashable {
    case unavailable, cancelled, failed
}

public protocol PlatformUserVerification: AnyObject {
    var biometry: PlatformBiometry { get }
    func verify(_ method: PlatformUserVerificationMethod, reason: String, completion: @escaping (Result<Void, PlatformUserVerificationError>) -> Void) -> PlatformObservation
}

public final class HeadlessUserVerification: PlatformUserVerification {
    public var biometry: PlatformBiometry
    public var results: [PlatformUserVerificationMethod: Result<Void, PlatformUserVerificationError>] = [:]

    public init(biometry: PlatformBiometry = .none) {
        self.biometry = biometry
    }

    public func verify(_ method: PlatformUserVerificationMethod, reason: String, completion: @escaping (Result<Void, PlatformUserVerificationError>) -> Void) -> PlatformObservation {
        let result = results[method] ?? .failure(.unavailable)
        let work = DispatchWorkItem { completion(result) }
        DispatchQueue.main.async(execute: work)
        return PlatformBlockObservation { work.cancel() }
    }
}

package final class VerificationTurn {
    private let lock = NSLock()
    private var next: (() -> Void)?
    private var closed = false

    package init() {}

    fileprivate func then(_ start: @escaping () -> Void) {
        let ready = lock.withLock {
            if !closed { next = start }
            return closed
        }
        if ready { start() }
    }

    package func close() {
        lock.withLock {
            closed = true
            defer { next = nil }
            return next
        }?()
    }
}

package final class DesktopVerification {
    private let lock = NSLock()
    private var known = PlatformBiometry.none
    private var isRefreshing = false
    private var last: VerificationTurn?
    private let read: (@escaping (PlatformBiometry) -> Void) -> Void

    package init(read: @escaping (@escaping (PlatformBiometry) -> Void) -> Void) {
        self.read = read
        refresh()
    }

    package var biometry: PlatformBiometry {
        refresh()
        return lock.withLock { known }
    }

    package func enqueue(_ turn: VerificationTurn, start: @escaping () -> Void, cancel: @escaping () -> Void) -> PlatformObservation {
        let previous = lock.withLock {
            defer { last = turn }
            return last
        }
        if let previous { previous.then(start) } else { start() }
        return PlatformBlockObservation(cancel)
    }

    private func refresh() {
        let starts = lock.withLock {
            defer { isRefreshing = true }
            return !isRefreshing
        }
        guard starts else { return }
        read { [weak self] value in
            guard let self else { return }
            self.lock.withLock {
                self.known = value
                self.isRefreshing = false
            }
        }
    }
}
