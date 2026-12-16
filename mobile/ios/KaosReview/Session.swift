import Combine
import CryptoKit
import Foundation

extension Data {
    var hex: String { map { String(format: "%02x", $0) }.joined() }
}

struct Build: Decodable {
    struct Message: Decodable, Identifiable {
        let id: Int
        let kind: String
        let text: String
    }
    struct Chat: Decodable, Identifiable { let id: String; let title: String }
    struct Request: Decodable, Identifiable {
        let id: String
        let kind: String
        let title: String
        let detail: String
        let canAllow: Bool
    }
    let conversation: String?
    let agent: String?
    let project: String?
    let mode: String?
    let messages: [Message]?
    let tasks: [Chat]?
    let permission: Request?
    let pendingCount: Int?
    let notice: String?
    struct Worker: Decodable { let number: Int; let state: String; let attempts: Int }
    struct Test: Decodable { let passed: Bool }
    struct Note: Decodable { let id: Int; let text: String }
    struct Usage: Decodable { let calls: Int?; let tokens: Int? }
    let version: Int?
    let state: String
    let endorsed: Bool?
    let verified: Bool?
    let workers: [Worker]?
    let tests: [Test]?
    let notes: [Note]?
    let files: [String]?
    let patch: String?
    let usage: Usage?
    let ticket: String?
    let actions: [String]?
    let role: String?
}

private final class LocalOnly: NSObject, URLSessionTaskDelegate {
    #if DEBUG && KAOS_PHONE_TRIAL
    let trial: PhoneTrial?
    init(_ trial: PhoneTrial? = nil) { self.trial = trial }
    func urlSession(_ session: URLSession, didReceive challenge: URLAuthenticationChallenge,
                    completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        let space = challenge.protectionSpace
        guard let trial, space.host == trial.host, space.port == Int(trial.port),
              space.authenticationMethod == NSURLAuthenticationMethodServerTrust,
              let trust = space.serverTrust,
              let chain = SecTrustCopyCertificateChain(trust) as? [SecCertificate],
              let leaf = chain.first, SecCertificateCopyData(leaf) as Data == trial.certificate,
              SecTrustSetAnchorCertificates(trust, [leaf] as CFArray) == errSecSuccess,
              SecTrustSetAnchorCertificatesOnly(trust, true) == errSecSuccess,
              SecTrustEvaluateWithError(trust, nil) else {
            completionHandler(.cancelAuthenticationChallenge, nil)
            return
        }
        completionHandler(.useCredential, URLCredential(trust: trust))
    }
    #endif
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

struct NoteDraft {
    var text = ""
    private var unconfirmed: String?
    var message: String { text.trimmingCharacters(in: .whitespacesAndNewlines) }
    var needsConfirmation: Bool { !message.isEmpty && message == unconfirmed }
    mutating func interrupted(_ sent: String) { unconfirmed = sent }
    mutating func accepted(_ sent: String) {
        if message == sent { text = "" }
        if unconfirmed == sent { unconfirmed = nil }
    }
}

@MainActor
final class ReviewSession: ObservableObject {
    @Published var draft = NoteDraft()
    @Published var chatDraft = ""
    @Published var composingNew = false
    @Published private(set) var isChat = false
    @Published private(set) var chatWarning = ""
    @Published private(set) var build: Build?
    @Published private(set) var message = ""
    @Published private(set) var busy = false
    @Published private(set) var connected = false
    private var foreground = true
    private var viewID = UUID()
    private var uncertain = false
    private var key: P256.Signing.PrivateKey?
    private var endpoint: URL?
    private var relay: (client: String, key: SymmetricKey)?
    private var device = ""
    private var sequence = 0
    private var generation = UUID()
    #if DEBUG && KAOS_PHONE_TRIAL
    @Published private(set) var phoneTrial = PhoneTrial.take()
    private var cellular: CellularLink?
    var usingCellular: Bool { cellular != nil }
    private var refreshPending = false
    private var lastStatus = Date.distantPast
    func requestTrial() async {
        guard let trial = phoneTrial, trial.expires > Date().timeIntervalSince1970 else {
            message = "Start a fresh iPhone trial on your Mac."
            return
        }
        if let access = trial.access, let url = URL(string: "wss://\(trial.host)/v1/link") {
            let link = CellularLink(url: url, access: access)
            link.changed = { [weak self] in self?.refreshPending = true }
            link.ended = { [weak self] in self?.reset("The Mac ended access. Start a new trial to reconnect.") }
            cellular = link
        }
        await pair(trial.code, port: String(trial.port))
        if connected { phoneTrial = nil }
    }
    #endif
    private lazy var network: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForResource = 8
        config.httpShouldSetCookies = false
        config.urlCache = nil
        config.urlCredentialStorage = nil
        #if DEBUG && KAOS_PHONE_TRIAL
        config.waitsForConnectivity = true
        config.timeoutIntervalForResource = 25
        return URLSession(configuration: config, delegate: LocalOnly(phoneTrial), delegateQueue: nil)
        #else
        return URLSession(configuration: config, delegate: LocalOnly(), delegateQueue: nil)
        #endif
    }()

    func refreshIfNeeded() async {
        #if DEBUG && KAOS_PHONE_TRIAL
        if cellular != nil, build != nil, !refreshPending, Date().timeIntervalSince(lastStatus) < 120 {
            return
        }
        if busy { return }
        refreshPending = false
        lastStatus = Date()
        #endif
        await send()
    }

    private func post(_ body: Data, authorization: String) async throws -> Data {
        guard let url = endpoint, body.count <= 4096 else { throw URLError(.badURL) }
        let active = generation
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        var responseAAD = Data("kaos-response-v1".utf8)
        if let relay {
            let stamp = Int(Date().timeIntervalSince1970)
            let payload = Data("\(stamp)\n\(authorization)\n".utf8) + body
            let box = try AES.GCM.seal(payload, using: relay.key, authenticating: Data("kaos-request-v1".utf8))
            guard let packet = box.combined else { throw URLError(.badServerResponse) }
            responseAAD.append(packet.prefix(12))
            request.httpBody = packet
            request.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
            request.setValue("Relay " + relay.client, forHTTPHeaderField: "Authorization")
        } else {
            request.httpBody = body
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.setValue(authorization, forHTTPHeaderField: "Authorization")
        }
        #if DEBUG && KAOS_PHONE_TRIAL
        if let cellular, let relay, let packet = request.httpBody {
            let response = try await cellular.exchange(packet)
            guard generation == active else { throw URLError(.cancelled) }
            let opened = try AES.GCM.open(AES.GCM.SealedBox(combined: response), using: relay.key, authenticating: responseAAD)
            guard opened.first == 1 else { throw URLError(.userAuthenticationRequired) }
            return Data(opened.dropFirst())
        }
        #endif
        let (data, reply) = try await network.data(for: request)
        if (reply as? HTTPURLResponse)?.statusCode == 403 { throw URLError(.userAuthenticationRequired) }
        guard active == generation, let result = reply as? HTTPURLResponse,
              result.statusCode == 200, result.url == url, data.count <= 4_000_000
        else { throw URLError(.badServerResponse) }
        if let relay {
            let opened = try AES.GCM.open(AES.GCM.SealedBox(combined: data), using: relay.key, authenticating: responseAAD)
            if opened.first == 0 { throw URLError(.userAuthenticationRequired) }
            guard opened.first == 1 else { throw URLError(.badServerResponse) }
            return Data(opened.dropFirst())
        }
        return data
    }

    func pair(_ input: String, port: String) async {
        let code = input.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !busy, !connected else { return }
        let parts = code.components(separatedBy: ".")
        let encrypted = parts.count == 4 && parts[0] == "k4"
        guard let n = UInt16(port), n > 0, parts.count == 1 || encrypted,
              parts.suffix(encrypted ? 3 : 1).allSatisfy({
                  $0.utf8.count == 43 && $0.range(of: "^[A-Za-z0-9_-]+$", options: .regularExpression) != nil
              })
        else { message = "Enter the local port and the full invitation."; return }
        relay = nil
        if encrypted {
            let b64 = parts[2].replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/") + "="
            guard let bytes = Data(base64Encoded: b64), bytes.count == 32 else {
                message = "Check the invitation."; return
            }
            relay = (parts[1], SymmetricKey(data: bytes))
        }
        let route = encrypted ? "relay/send" : "build"
        endpoint = URL(string: "http://127.0.0.1:\(n)/v1/\(route)")
        #if DEBUG && KAOS_PHONE_TRIAL
        guard let trial = phoneTrial, encrypted, trial.code == code, n == trial.port,
              let url = URL(string: "https://\(trial.host):\(n)/v1/relay/send") else { return }
        endpoint = url
        #endif
        busy = true
        defer { busy = false }
        do {
            let signer = P256.Signing.PrivateKey()
            var name = "Kaos iOS"
            #if DEBUG && KAOS_PHONE_TRIAL
            if usingCellular { name = "Kaos iOS Cellular" }
            #endif
            let body = try JSONSerialization.data(withJSONObject: [
                "action":"pair", "name":name, "public":signer.publicKey.x963Representation.hex
            ])
            let data = try await post(body, authorization: "Bearer " + parts[parts.count - 1])
            struct Pair: Decodable { let device: String; let role: String? }
            let pair = try JSONDecoder().decode(Pair.self, from: data)
            device = pair.device
            isChat = pair.role == "chat"
            key = signer
            connected = true
            message = "Compare device ID \(device) with Kaos before confirming on your computer."
        } catch {
            #if DEBUG && KAOS_PHONE_TRIAL
            if usingCellular {
                reset("Could not reach your Mac on cellular. Check cellular data for Kaos Remote and try again.")
                return
            }
            #endif
            reset("Check the local connection and request a new invitation.")
        }
    }

    func visibility(_ active: Bool) {
        foreground = active
        if !active {
            #if DEBUG && KAOS_PHONE_TRIAL
            if connected { cellular?.drop() }
            #endif
            viewID = UUID()
            build = nil
            if connected { message = "Checking access…" }
        }
    }

    func send(_ action: String = "status", text: String = "", ticket: String? = nil) async {
        guard let key, foreground, !busy, connected else { return }
        let started = viewID
        busy = true
        defer { busy = false }
        sequence += 1
        var values: [String:Any] = ["device":device, "action":action, "sequence":sequence]
        if action == "status" && isChat, let revision = build?.ticket {
            values["after"] = revision
        }
        if !["status","leave"].contains(action) {
            guard let ticket, ticket == build?.ticket else {
                message = "The build changed. Check its current state."; return
            }
            values["ticket"] = ticket
            if action == "note" || isChat { values["text"] = text }
        }
        do {
            let body = try JSONSerialization.data(withJSONObject: values)
            let signature = try key.signature(for: body).rawRepresentation.hex
            let data = try await post(body, authorization: "Device " + signature)
            if action == "leave" { reset(""); return }
            if action == "status" {
                guard foreground, started == viewID else { return }
                let next = try JSONDecoder().decode(Build.self, from: data)
                if next.state == "pending" {
                    message = "Compare device ID \(device) with Kaos before confirming on your computer."
                    return
                }
                guard next.version == 1 else { throw URLError(.cannotParseResponse) }
                if next.state == "unchanged" { return }
                isChat = next.role == "chat"
                build = next
                message = uncertain ? "Delivery uncertain. Check the discussion and build before trying again." : ""
            } else {
                struct Receipt: Decodable { let accepted: String }
                let accepted = try JSONDecoder().decode(Receipt.self, from: data).accepted
                if isChat {
                    if accepted == action {
                        if action == "send" || action == "new" {
                            if chatDraft.trimmingCharacters(in: .whitespacesAndNewlines) == text { chatDraft = "" }
                            composingNew = false
                        }
                        chatWarning = ""
                    } else {
                        chatWarning = "Request was not accepted. Check the current task before trying again."
                    }
                    Task { await self.send() }
                    return
                }
                guard accepted == action
                else { throw URLError(.badServerResponse) }
                if action == "note" { draft.accepted(text) }
                uncertain = false
                build = nil
                message = "Request accepted. Refreshing the build…"
            }
        } catch {
            if action == "status", let issue = error as? URLError, issue.code == .userAuthenticationRequired {
                reset("Access ended. Request a new invitation on the computer running Factory.")
                return
            }
            if action == "leave" { reset("Disconnected locally. Revoke the device on the host.") }
            else if action == "status" {
                build = nil
                message = "Connection lost. Retrying status only. If the link expired, disconnect and pair again."
            } else {
                build = nil
                if action == "note" { draft.interrupted(text) }
                if isChat {
                    chatWarning = "Delivery uncertain. Check the conversation before trying again."
                    return
                }
                uncertain = true
                message = "Could not confirm delivery. Check the build before trying again."
            }
        }
    }

    private func reset(_ explanation: String) {
        #if DEBUG && KAOS_PHONE_TRIAL
        cellular?.drop()
        cellular = nil
        refreshPending = false
        #endif
        generation = UUID()
        draft = NoteDraft()
        chatDraft = ""
        composingNew = false
        isChat = false
        chatWarning = ""
        uncertain = false
        device = ""
        sequence = 0
        key = nil
        endpoint = nil
        relay = nil
        connected = false
        build = nil
        message = explanation
    }
}
