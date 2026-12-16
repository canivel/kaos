import SwiftUI

struct KaosMark: Shape {
    func path(in rect: CGRect) -> Path {
        var mark = Path()
        for face in [[2,2,12,2,12,18,2,30], [2,38,31,2,43,2,14,38], [23,31,29,23.5,42,38,29,38]] as [[CGFloat]] {
            for i in stride(from: 0, to: face.count, by: 2) {
                let pt = CGPoint(x:face[i]*rect.width/44, y:face[i+1]*rect.height/40)
                if i == 0 { mark.move(to:pt) } else { mark.addLine(to:pt) }
            }
            mark.closeSubpath()
        }
        return mark
    }
}

private struct ReviewPrimaryButton: ButtonStyle {
    @Environment(\.isEnabled) private var enabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.body.weight(.semibold))
            .padding(.horizontal, 20).padding(.vertical, 12)
            .frame(minHeight: 48)
            .foregroundStyle(enabled ? Color.black : Color(white: 0.81))
            .background(enabled ? Color(red: 0.74, green: 0.65, blue: 1) : Color(white: 0.19), in: Capsule())
            .opacity(configuration.isPressed ? 0.84 : 1)
            .contentShape(Capsule())
    }
}

@main
struct KaosReview: App {
    var body: some Scene { WindowGroup { ReviewView() } }
}

struct ReviewView: View {
    @Environment(\.scenePhase) private var phase
    @ScaledMetric(relativeTo:.title2) private var logoWidth: CGFloat = 21
    @Environment(\.dynamicTypeSize) private var textSize
    @StateObject private var voice = Dictation()
    @StateObject private var session = ReviewSession()
    @FocusState private var editingNote: Bool
    @State private var port = "48731"
    @State private var code = ""
    @State private var resend: String?
    @State private var pending: String?
    @State private var ticket: String?
    private let success = Color(red: 0.56, green: 1, blue: 0.88)
    private let detail = Color(white: 0.76)
    private let violet = Color(red:0.74, green:0.65, blue:1)
    private let labels = ["pause":"Pause build", "cancel":"Cancel build", "endorse":"Endorse changes"]

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                HStack(spacing: 0) {
                    KaosMark().fill(violet).frame(width: min(logoWidth, 28), height: min(logoWidth, 28) * 0.91)
                    if textSize.isAccessibilitySize {
                        Text("Factory").font(.headline).padding(.leading, 8)
                    } else {
                        Text("aos").font(.title2.bold())
                        Text(session.isChat ? "  /  Remote" : "  /  Factory").foregroundStyle(detail).font(.headline)
                    }
                }
                .padding(.vertical, 10).padding(.horizontal, 22)
                .frame(maxWidth: 660, alignment: .leading)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel("Kaos Factory")
                .accessibilityIdentifier("review-header")
                #if DEBUG && KAOS_PHONE_TRIAL
                if session.usingCellular {
                    Label("Cellular only · Encrypted relay", systemImage: "antenna.radiowaves.left.and.right")
                        .font(.footnote.bold()).foregroundStyle(violet).padding(.bottom,8)
                }
                #endif
                if let b = session.build, b.role == "chat" {
                    RemoteConversation(session: session, view: b)
                } else {
                ScrollView {
                    VStack(alignment: .leading, spacing: 20) {
                        if let b = session.build { dashboard(b) }
                        else if !session.connected { pairing }
                        else { ProgressView("Waiting for Kaos") }
                        if !session.message.isEmpty { Text(session.message).foregroundStyle(detail) }
                        if session.connected {
                            let layout = textSize.isAccessibilitySize
                                ? AnyLayout(VStackLayout(alignment:.leading))
                                : AnyLayout(HStackLayout())
                            layout {
                                Button("Refresh") { Task { await session.send() } }
                                if !textSize.isAccessibilitySize { Spacer() }
                                Button("Disconnect", role:.destructive) {
                                    Task { await session.send("leave") }
                                }
                            }.disabled(session.busy)
                        }
                    }.padding(22).frame(maxWidth:660,alignment:.leading)
                }
                .clipped()
                }
            }
            .background(Color(red:0.053,green:0.051,blue:0.077))
            .scrollDismissesKeyboard(.immediately)
            .privacySensitive()
            .overlay { if phase != .active { Color.black.ignoresSafeArea() } }
        }
        .preferredColorScheme(.dark).tint(violet)
        .onChange(of: session.connected) { _, active in
            if !active { voice.cancel(); resend = nil; pending = nil; ticket = nil }
        }
        .onChange(of: session.build?.role) { _, role in
            if role == nil || role == "observe" { voice.cancel() }
        }
        .onChange(of: phase, initial: true) { _, next in
            session.visibility(next == .active)
            if next != .active { voice.cancel(); resend = nil; pending = nil; ticket = nil }
        }
        .task(id: phase) {
            guard phase == .active else { return }
            #if DEBUG && KAOS_PHONE_TRIAL
            if !session.connected && session.phoneTrial != nil {
                await session.requestTrial()
            }
            #elseif DEBUG && targetEnvironment(simulator)
            let file = URL.documentsDirectory.appending(path:"local-pilot.json")
            if let data = try? Data(contentsOf:file),
               let trial = try? JSONDecoder().decode([String:String].self,from:data) {
                try? FileManager.default.removeItem(at:file)
                await session.pair(trial["code"] ?? "", port:trial["port"] ?? "")
            }
            #endif
            while !Task.isCancelled {
                if pending == nil && resend == nil && session.connected { await session.refreshIfNeeded() }
                try? await Task.sleep(for:.seconds(session.isChat ? (session.build?.state == "working" ? 1 : 2) : 4))
            }
        }
        .confirmationDialog("Confirm this action on the current build",
            isPresented:Binding(get:{pending != nil},set:{if !$0 {pending=nil}}),titleVisibility:.visible) {
            if let action=pending {
                Button(labels[action] ?? action, role:action == "cancel" ? .destructive : nil) {
                    let pin=ticket
                    Task { await session.send(action,ticket:pin) }
                }
            }
        }
    }

    private var pairing: some View {
        Group {
            Text("Connect to Kaos").font(.largeTitle.bold()).accessibilityAddTraits(.isHeader)
            #if DEBUG && KAOS_PHONE_TRIAL
            if session.phoneTrial?.access != nil {
                Text("This trial uses cellular data. Keep Kaos open and compare the IDs on the Mac and iPhone.").foregroundStyle(detail)
            } else if session.phoneTrial != nil {
                Text("Keep this iPhone and your Mac on the same Wi-Fi. Allow local network access, then compare the IDs on both screens.").foregroundStyle(detail)
            }
            if session.phoneTrial != nil {
                Button(session.busy ? "Connecting…" : "Try again") {
                    Task { await session.requestTrial() }
                }.buttonStyle(ReviewPrimaryButton()).disabled(session.busy)
            } else {
                Text("Start a new iPhone trial on your Mac to connect.")
            }
            #else
            Text("Open Phone in Kaos chat or Pair a device in Factory. Enter the port and paste the full invitation.").foregroundStyle(detail)
            TextField("Local port",text:$port).accessibilityLabel("Local port").keyboardType(.numberPad).textFieldStyle(.roundedBorder)
            SecureField("Invitation code",text:$code).accessibilityLabel("Invitation code").textFieldStyle(.roundedBorder).textInputAutocapitalization(.never).autocorrectionDisabled()
            Button("Request access") {
                let token=code
                code=""
                Task { await session.pair(token,port:port) }
            }.buttonStyle(ReviewPrimaryButton()).disabled(code.isEmpty || session.busy)
            #endif
        }
    }

    @ViewBuilder private func dashboard(_ b: Build) -> some View {
        let workers = b.workers ?? []
        let finished = workers.filter { $0.state == "finished" }.count
        let tests = b.tests ?? []
        let passed = tests.filter(\.passed).count
        VStack(alignment:.leading,spacing:10) {
            Text(b.state == "review" ? "Ready for review" : b.state.capitalized).font(.largeTitle.bold())
                .accessibilityAddTraits(.isHeader)
            Text("Access · " + (b.role ?? "observe").capitalized).foregroundStyle(violet)
            VStack(alignment: .leading, spacing: 10) {
                Text(workers.count == 1 ? (finished == 1 ? "Assignment finished" : "One assignment in progress") : "\(finished) of \(workers.count) assignments finished")
                ProgressView(value: Double(finished), total: Double(max(1, workers.count)))
                    .tint(.mint)
                    .accessibilityHidden(true)
            }
            .frame(minHeight: 44)
            .accessibilityElement(children: .combine)
            if let calls=b.usage?.calls { Text("\(calls) model calls").foregroundStyle(detail) }
        }.padding(18).background(violet.opacity(0.1),in:RoundedRectangle(cornerRadius:20))
        Label {
            Text(b.verified == true ? "Verification passed" : "Verification incomplete")
                .font(.title3.weight(.semibold))
                .foregroundStyle(.white)
        } icon: {
            Image(systemName: b.verified == true ? "checkmark.circle.fill" : "circle.dotted")
                .foregroundStyle(b.verified == true ? success : detail)
        }
        if !tests.isEmpty { Text("\(passed) of \(tests.count) checks passed") }
        ForEach(workers,id:\.number) { w in
            let layout = textSize.isAccessibilitySize
                ? AnyLayout(VStackLayout(alignment:.leading))
                : AnyLayout(HStackLayout())
            layout {
                Text("Assignment \(w.number)")
                if !textSize.isAccessibilitySize { Spacer() }
                Text(w.state.capitalized).foregroundStyle(detail)
            }.accessibilityElement(children:.combine)
        }
        if let patch=b.patch {
            DisclosureGroup("Changes · \(b.files?.count ?? 0) files") {
                Text(patch).font(.system(.caption,design:.monospaced)).textSelection(.enabled)
            }
        }
        if b.endorsed == true {
            Label {
                Text("Endorsed. The owner can apply these changes.")
                    .font(.headline).foregroundStyle(.white)
            } icon: {
                Image(systemName: "checkmark.seal.fill").foregroundStyle(success)
            }
            .padding(14)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Color(red: 0.07, green: 0.18, blue: 0.17), in: RoundedRectangle(cornerRadius: 14))
        }
        ForEach(b.actions ?? [],id:\.self) { action in
            if let name=labels[action] {
                Button(name) { ticket=b.ticket; pending=action }.buttonStyle(.bordered).controlSize(.large).disabled(session.busy)
            }
        }
        if ["review","control","evidence"].contains(b.role ?? "") {
            Divider()
            Text("Discussion").font(.headline).accessibilityAddTraits(.isHeader)
            ForEach(b.notes ?? [], id: \.id) { note in
                Text(note.text)
                    .font(.body)
                    .foregroundStyle(.white)
                    .textSelection(.enabled)
                    .padding(14)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(Color(white: 0.14), in: RoundedRectangle(cornerRadius: 14))
            }
            TextField("Add a note", text: $session.draft.text,
                      prompt: Text("Add a note").foregroundColor(detail))
                .textFieldStyle(.roundedBorder)
                .focused($editingNote)
                .submitLabel(.done)
                .onSubmit { editingNote = false }
                .accessibilityLabel("Add a note")
                .accessibilityHint("Use the keyboard to type or dictate. Review before sending.")
            let draft = session.draft.message
            let invalid = draft.unicodeScalars.count > 480 || draft.rangeOfCharacter(from: .controlCharacters.union(.newlines)) != nil
            if voice.listening && !voice.finishing {
                Button("Finish dictation") { voice.finish() }.buttonStyle(.borderedProminent)
            }
            if voice.listening || voice.supported {
                Button {
                    voice.begin { text in
                        guard session.connected, session.build?.role == b.role,
                              let next = NoteSpeech.append(session.draft.text, text) else { return false }
                        session.draft.text = next
                        return true
                    }
                } label: {
                    Label(voice.listening ? "Cancel dictation" : "Dictate",
                          systemImage: voice.listening ? "stop.circle.fill" : "mic")
                }.buttonStyle(.bordered).controlSize(.large)
            }
            Text(invalid ? "Use one line of up to 480 characters." :
                !voice.hint.isEmpty ? voice.hint :
                voice.supported ? "On-device speech adds text here. Review before sending." :
                "Local speech is unavailable. Type your note.")
                .font(.subheadline).foregroundStyle(.white)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.vertical, 4)
            Button(session.draft.needsConfirmation ? "Review resend" : "Send note") {
                if session.draft.needsConfirmation {
                    resend = draft
                    ticket = b.ticket
                } else {
                    Task { await session.send("note",text:draft,ticket:b.ticket) }
                }
            }.buttonStyle(ReviewPrimaryButton()).disabled(voice.listening || draft.isEmpty || invalid || session.busy)
            .alert("This note may already be in the discussion.",
                isPresented:Binding(get:{resend != nil},set:{if !$0 {resend=nil}})) {
                if let text=resend {
                    Button("Send again") {
                        let pin=ticket
                        Task { await session.send("note", text:text, ticket:pin) }
                    }
                    Button("Keep draft",role:.cancel) {}
                }
            }
        }
    }
}
