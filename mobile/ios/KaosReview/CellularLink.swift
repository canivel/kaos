#if DEBUG && KAOS_PHONE_TRIAL
import Foundation
import Network

/// The physical trial deliberately fails closed without a working cellular path.
/// Keep one outstanding request. A lost response is never retried as a write.
@MainActor
final class CellularLink {
    private let url: URL
    private let access: String
    private var socket: NWConnection?
    private var pending: CheckedContinuation<Data, Error>?
    private var deadline: Task<Void, Never>?
    var changed: (() -> Void)?
    var ended: (() -> Void)?

    init(url: URL, access: String) {
        self.url = url
        self.access = access
    }

    private func open() -> NWConnection {
        if let socket { return socket }
        let params = NWParameters.tls
        params.requiredInterfaceType = .cellular
        let ws = NWProtocolWebSocket.Options()
        ws.autoReplyPing = true
        ws.maximumMessageSize = 524288
        ws.setAdditionalHeaders([("Authorization", "Bearer " + access)])
        params.defaultProtocolStack.applicationProtocols.insert(ws, at: 0)
        let socket = NWConnection(to: .url(url), using: params)
        self.socket = socket
        socket.stateUpdateHandler = { [weak self, weak socket] state in
            Task { @MainActor in
                guard let self, let socket, socket === self.socket else { return }
                if case .failed = state { self.drop() }
                if case .cancelled = state { self.drop() }
            }
        }
        socket.start(queue: .main)
        listen(socket)
        return socket
    }

    func drop() {
        let current = socket
        socket = nil
        current?.cancel()
        deadline?.cancel()
        deadline = nil
        let request = pending
        pending = nil
        request?.resume(throwing: URLError(.networkConnectionLost))
    }

    private func listen(_ connection: NWConnection) {
        connection.receiveMessage { [weak self, weak connection] data, context, _, error in
            Task { @MainActor in
                guard let self, let connection, self.socket === connection else { return }
                let frame = context?.protocolMetadata(definition: NWProtocolWebSocket.definition)
                    as? NWProtocolWebSocket.Metadata
                if frame?.opcode == .close {
                    let revoked = frame?.closeCode == .applicationCode(4003)
                    self.drop()
                    if revoked { self.ended?() }
                    return
                }
                guard error == nil, connection.currentPath?.usesInterfaceType(.cellular) == true else {
                    self.drop()
                    return
                }
                if frame?.opcode == .binary, let data {
                    if data == Data([33]) {
                        self.changed?()
                    } else if let request = self.pending {
                        self.deadline?.cancel()
                        self.deadline = nil
                        self.pending = nil
                        request.resume(returning: data)
                    }
                }
                self.listen(connection)
            }
        }
    }

    func exchange(_ data: Data) async throws -> Data {
        guard pending == nil else { throw URLError(.cannotConnectToHost) }
        let connection = open()
        return try await withCheckedThrowingContinuation { waiter in
            pending = waiter
            deadline = Task { [weak self] in
                do { try await Task.sleep(for: .seconds(14)) } catch { return }
                self?.drop()
            }
            let frame = NWProtocolWebSocket.Metadata(opcode: .binary)
            let context = NWConnection.ContentContext(identifier: "sealed", metadata: [frame])
            connection.send(content: data, contentContext: context, isComplete: true,
                completion: .contentProcessed { [weak self, weak connection] error in
                    guard error != nil else { return }
                    Task { @MainActor in
                        if let self, let connection, connection === self.socket { self.drop() }
                    }
                })
        }
    }
}
#endif
