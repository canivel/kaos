#if DEBUG && KAOS_PHONE_TRIAL
import Foundation
import Network
import Security

/// Provisioned only through the paired Mac into this test app's private cache.
struct PhoneTrial: Decodable {
    let host: String
    let port: UInt16
    let code: String
    let certificate: Data
    let expires: TimeInterval
    let access: String?

    static func take() -> PhoneTrial? {
        let file = URL.cachesDirectory.appending(path: "kaos-phone-trial.json")
        guard let data = try? Data(contentsOf: file) else { return nil }
        defer { try? FileManager.default.removeItem(at: file) }
        guard let trial = try? JSONDecoder().decode(Self.self, from: data),
              trial.expires > Date().timeIntervalSince1970,
              trial.code.hasPrefix("k4.") else { return nil }
        if let access = trial.access {
            guard trial.port == 443,
                  trial.host.range(of: #"^kaos-phone-[a-f0-9]{10}\.[a-z0-9-]+\.workers\.dev$"#, options: .regularExpression) != nil,
                  access.range(of: #"^kaos1\.[0-9a-f]{32}\.phone\.[0-9]{10}\.[a-zA-Z0-9_-]{86}$"#, options: .regularExpression) != nil else { return nil }
            return trial
        }
        guard trial.port > 1023, let ip = IPv4Address(trial.host), ip.debugDescription == trial.host,
              SecCertificateCreateWithData(nil, trial.certificate as CFData) != nil else { return nil }
        let octets = Array(ip.rawValue)
        guard octets[0] == 10 || (octets[0] == 172 && (16...31).contains(octets[1]))
            || (octets[0] == 192 && octets[1] == 168) else { return nil }
        return trial
    }
}
#endif
