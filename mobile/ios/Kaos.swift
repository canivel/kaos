import SwiftUI

struct Worker: Decodable, Identifiable {
    let number: Int
    let state: String
    let attempts, violations: Int
    let dependencies: [Int]
    var id: Int { number }
}
struct Note: Decodable, Identifiable { let id: Int; let author, text: String }
struct Frame: Decodable { let stage, image: String }
struct Verdict: Decodable { let passed: Bool }

struct Response: Decodable {
    let device, role, secret, state, run, patch, ticket, accepted: String?
    let verified: Bool?
    let notes: [Note]?
    let frames: [Frame]?
    let actions: [String]?
    let tests, browser: [Verdict]?
    let workers: [Worker]?
}

final class LocalOnly: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping @Sendable (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

struct EvidencePreview: View {
    let frame: Frame
    var body: some View {
        if let bytes = Data(base64Encoded: frame.image), let image = UIImage(data: bytes),
           image.size.width <= 960 && image.size.height <= 600 {
            Text(frame.stage.capitalized).font(.headline)
            Image(uiImage: image).resizable().scaledToFit()
                .clipShape(RoundedRectangle(cornerRadius: 12))
                .accessibilityLabel(frame.stage.capitalized + " the change, final browser step")
        }
    }
}

@MainActor
final class Companion: ObservableObject {
    @Published var code = ""
    @Published private(set) var device = ""
    @Published private(set) var status = "Not connected"
    @Published private(set) var busy = false
    @Published private(set) var view: Response?
    @Published private(set) var received: Date?
    private var key = ""
    private var generation = UUID()
    private let session: URLSession = {
        let cfg = URLSessionConfiguration.ephemeral
        cfg.httpShouldSetCookies = false
        cfg.urlCache = nil
        cfg.timeoutIntervalForRequest = 5
        cfg.connectionProxyDictionary = [:]
        return URLSession(configuration: cfg, delegate: LocalOnly(), delegateQueue: nil)
    }()

    func forget() {
        generation = UUID()
        key = ""
        code = ""
        device = ""
        received = nil
        view = nil
        busy = false
        status = "Not connected"
    }

    func refresh(_ action: String = "status", text: String = "") async {
        guard !busy, action == "pair" || !device.isEmpty else { return }
        let current = generation
        busy = true
        defer { if current == generation { busy = false } }
        do {
            let auth = action == "pair" ? code.trimmingCharacters(in: .whitespacesAndNewlines) : key
            guard auth.range(of: "^[A-Za-z0-9_-]{43}$", options: .regularExpression) != nil else {
                status = "Enter the invitation from your host."
                return
            }
            var req = URLRequest(url: URL(string: "http://127.0.0.1:48731/v1/build")!)
            req.httpMethod = "POST"
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            req.setValue("Bearer " + auth, forHTTPHeaderField: "Authorization")
            req.httpBody = try JSONEncoder().encode(["action": action, "device":device,
                "name":"iPhone", "ticket":view?.ticket ?? "", "text":text])
            let (data,response) = try await session.data(for:req)
            guard generation == current else { return }
            guard (response as? HTTPURLResponse)?.statusCode == 200 else {
                if action == "status" || action == "pair" { forget() } else { view = nil }
                status = "Access expired or build changed. Refresh or pair again."
                return
            }
            let reply = try JSONDecoder().decode(Response.self, from:data)
            if let id = reply.device, let secret = reply.secret {
                code = ""
                key = secret
                device = id
            }
            if let accepted = reply.accepted {
                status = "Recorded · " + accepted
                view = nil
            } else {
                view = reply
                received = Date()
                status = reply.run == nil ? "Confirm this ID on the host" : "Connected"
            }
        } catch {
            guard current == generation else { return }
            view = nil
            status = "Offline. Reconnecting requires a running host."
        }
    }
}

struct Home: View {
    @StateObject private var app = Companion()
    @Environment(\.scenePhase) private var phase
    @State private var note = ""
    @State private var writing = false
    @State private var pending = ""
    @State private var ticket = ""
    @State private var confirm = false
    @State private var compare = true
    let accent = Color(red:0.75,green:0.65,blue:1)
    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment:.leading,spacing:20) {
                    Label("Kaos   /   Software Factory", systemImage:"square.stack.3d.up.fill")
                        .font(.headline).foregroundStyle(accent)
                    let frames = app.view?.frames ?? []
                    if !frames.isEmpty {
                        Picker("Review", selection: $compare) {
                            Text("Browser evidence").tag(true)
                            Text("Build details").tag(false)
                        }.pickerStyle(.segmented)
                    }
                    if frames.isEmpty || !compare {
                        Text(app.view?.state?.capitalized ?? "Pair a device").font(.largeTitle.bold())
                        Text(app.status).font(.callout)
                    }
                    if app.device.isEmpty {
                        SecureField("Single-use invitation",text:$app.code)
                            .textInputAutocapitalization(.never).autocorrectionDisabled()
                            .textFieldStyle(.roundedBorder)
                        Button("Request access") { Task { await app.refresh("pair") } }
                            .buttonStyle(.borderedProminent).disabled(app.busy)
                    } else {
                        if compare && !frames.isEmpty {
                            ForEach(frames, id: \.stage) { frame in
                                EvidencePreview(frame: frame)
                            }
                        } else {
                            Text("Device  " + app.device).font(.footnote.monospaced()).textSelection(.enabled)
                            if let d = app.view, let run = d.run {
                                Text(run).font(.caption.monospaced()).textSelection(.enabled)
                                ForEach(d.workers ?? []) { w in
                                    VStack(alignment:.leading,spacing:8) {
                                        HStack {
                                            Text("Worker \(w.number)").bold()
                                            Spacer()
                                            Text(w.state.capitalized).foregroundStyle(accent)
                                        }
                                        Text("\(w.attempts) attempts · \(w.violations) violations").font(.callout)
                                        if !w.dependencies.isEmpty {
                                            Text("Depends on \(w.dependencies.map(String.init).joined(separator:", "))")
                                        }
                                    }.padding().background(Color.white.opacity(0.08),in:RoundedRectangle(cornerRadius:18))
                                }
                                if d.verified == true {
                                    Label("Verified",systemImage:"checkmark.circle.fill").foregroundStyle(.mint)
                                }
                                ForEach(Array(((d.tests ?? []) + (d.browser ?? [])).enumerated()),id:\.offset) { i, v in
                                    Text("Check \(i+1) · " + (v.passed ? "Passed" : "Failed"))
                                }
                                if let patch = d.patch {
                                    Text("Review changes").font(.title3.bold())
                                    Text(patch).font(.caption.monospaced()).textSelection(.enabled)
                                }
                                if let notes = d.notes {
                                    Text("Build discussion").font(.title3.bold())
                                    ForEach(notes) { item in
                                        Text(item.author == app.device ? "You" : item.author).font(.caption.monospaced()).foregroundStyle(accent)
                                        Text(item.text).textSelection(.enabled)
                                    }
                                    Button("Add a note") { writing = true }.disabled(app.busy)
                                }
                                ForEach(d.actions ?? [],id:\.self) { action in
                                    Button(action == "endorse" ? "Record review" : action.capitalized+" build") {
                                        pending = action
                                        ticket = d.ticket ?? ""
                                        confirm = true
                                    }.buttonStyle(.bordered).disabled(app.busy)
                                }
                            }
                        }
                        if let t = app.received { Text("Last response \(t.formatted(date:.omitted,time:.standard))").font(.caption) }
                        HStack {
                            Button("Refresh") { Task { await app.refresh() } }.disabled(app.busy)
                            Spacer()
                            Button("Disconnect",role:.destructive) { note = ""; app.forget() }
                        }
                    }
                }.frame(maxWidth:.infinity,alignment:.leading).padding(24)
            }
            .background(Color(red:0.05,green:0.044,blue:0.08))
            .alert("Message for reviewers and controllers",isPresented:$writing) {
                TextField("Type or dictate a note",text:$note)
                Button("Cancel",role:.cancel) {}
                Button("Send") {
                    let draft = note
                    Task {
                        await app.refresh()
                        guard app.view?.notes != nil else { return }
                        await app.refresh("note",text:draft)
                        if app.status == "Recorded · note" { note = "" }
                    }
                }.disabled(note.isEmpty || note.count > 480)
            }
            .confirmationDialog(pending == "endorse" ? "Record this review without applying the patch?" : "\(pending.capitalized) this build?", isPresented:$confirm,titleVisibility:.visible) {
                Button("Confirm") {
                    if app.view?.ticket == ticket { Task { await app.refresh(pending) } }
                }
            }
        }.tint(accent).preferredColorScheme(.dark).privacySensitive()
        .task(id: phase) {
            guard phase == .active else {return}
            while !Task.isCancelled {
                try? await Task.sleep(for:.seconds(5))
                if !Task.isCancelled && !confirm && !writing && phase == .active { await app.refresh() }
            }
        }
        .overlay { if phase != .active { Color.black.ignoresSafeArea() } }
    }
}
@main struct KaosCompanion: App {
    var body: some Scene { WindowGroup { Home() } }
}
