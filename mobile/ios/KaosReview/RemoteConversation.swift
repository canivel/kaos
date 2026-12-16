import SwiftUI

/// Keep the editor mounted across status updates so a live reply never takes the keyboard.
struct RemoteConversation: View {
    @ObservedObject var session: ReviewSession
    let view: Build
    @State private var details: Build.Request?
    @State private var confirmStop = false
    @State private var follow = true
    @FocusState private var typing: Bool
    private let accent = Color(red: 0.75, green: 0.68, blue: 1)
    private let panel = Color(white: 0.135)
    private var ready: Bool { view.state == "ready" }
    private var status: String {
        switch view.state {
        case "starting": return "Starting task"
        case "working": return "Working"
        case "permission": return "Permission needed"
        default: return "Ready"
        }
    }

    private func send(_ action: String, _ text: String = "") {
        let ticket = view.ticket
        Task { await session.send(action, text: text, ticket: ticket) }
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 12) {
                VStack(alignment: .leading, spacing: 4) {
                    Text(view.project ?? "Project").font(.headline).lineLimit(1)
                    Text([view.agent, view.mode].compactMap { $0 }.joined(separator: " · "))
                        .foregroundStyle(.secondary).font(.caption).lineLimit(1)
                }
                Spacer()
                Menu {
                    Button("New task", systemImage: "plus") { session.composingNew = true; typing = true }
                        .disabled(!ready || !session.chatDraft.isEmpty || (view.tasks?.count ?? 0) >= 20)
                    ForEach(view.tasks ?? []) { task in
                        Button(task.title, systemImage: task.id == view.conversation ? "checkmark" : "bubble.left") {
                            send("switch",task.id)
                        }.disabled(!ready || task.id == view.conversation || !session.chatDraft.isEmpty)
                    }
                    Button("Disconnect",role:.destructive) { send("leave") }
                } label: {
                    Label("Tasks",systemImage:"rectangle.stack").font(.subheadline.bold()).frame(minHeight:44)
                }
            }.padding(.horizontal,18)
            Divider()
            ScrollViewReader { proxy in
                ScrollView {
                    LazyVStack(alignment:.leading,spacing:14) {
                        if view.messages?.isEmpty != false {
                            Label("What should we work on?",systemImage:"bubble.left.and.text.bubble.right")
                                .font(.title3.bold()).padding(.vertical,30)
                        }
                        ForEach(view.messages ?? []) { message in
                            if message.kind == "activity" {
                                Label(message.text,systemImage:"waveform.path.ecg")
                                    .font(.footnote).foregroundStyle(accent)
                            } else {
                                VStack(alignment:.leading,spacing:6) {
                                    Text(message.kind == "user" ? "YOU" : "AGENT")
                                        .font(.caption2.bold()).foregroundStyle(accent)
                                    Text(message.text).textSelection(.enabled)
                                }.padding(13).frame(maxWidth:.infinity,alignment:.leading)
                                    .background(message.kind == "user" ? accent.opacity(0.14) : panel,
                                                in:RoundedRectangle(cornerRadius:16))
                            }
                        }
                        Color.clear.frame(height:1).id("latest")
                    }.padding(.horizontal,18).padding(.top,14)
                }
                .scrollDismissesKeyboard(.interactively)
                .onAppear { proxy.scrollTo("latest",anchor:.bottom) }
                .onChange(of:view.ticket) { _,_ in
                    if follow { proxy.scrollTo("latest",anchor:.bottom) }
                }
                .simultaneousGesture(DragGesture(minimumDistance:20).onChanged { value in
                    if value.translation.height > 18 { follow = false }
                })
                .overlay(alignment:.bottomTrailing) {
                    if !follow {
                        Button("Latest ↓") { follow = true; proxy.scrollTo("latest",anchor:.bottom) }
                            .buttonStyle(.borderedProminent).foregroundStyle(.black).padding()
                    }
                }
            }
            Divider()
            VStack(alignment:.leading,spacing:8) {
                HStack {
                    Circle().fill(view.permission != nil ? Color.orange : ready ? .mint : accent)
                        .frame(width:9,height:9)
                    Text(status).font(.subheadline.bold()).accessibilityAddTraits(.updatesFrequently)
                    Spacer()
                    if view.state=="working" {
                        Button("Stop",role:.destructive) { confirmStop = true }
                            .frame(minHeight:44)
                    } else if ready {
                        Button(session.composingNew ? "Cancel new task" : "New task") {
                            session.composingNew.toggle()
                            typing = session.composingNew
                        }.disabled(!session.composingNew && (!session.chatDraft.isEmpty || (view.tasks?.count ?? 0)>=20))
                            .frame(minHeight:44)
                    }
                }
                if !session.chatWarning.isEmpty { Text(session.chatWarning).font(.footnote).foregroundStyle(.orange) }
                if let notice=view.notice, !notice.isEmpty { Text(notice).font(.footnote) }
                if let request=view.permission {
                    Text(request.title).lineLimit(2).font(.body.monospaced())
                    Button("Review request") { details = request }.buttonStyle(ReviewAction())
                } else {
                    HStack(alignment:.bottom,spacing:10) {
                        TextField(session.composingNew ? "Describe the new task" : "Message the agent",
                                  text:$session.chatDraft,axis:.vertical)
                            .accessibilityIdentifier("remote-input").focused($typing).lineLimit(1...5).padding(12)
                            .background(panel,in:RoundedRectangle(cornerRadius:16))
                        let text=session.chatDraft.trimmingCharacters(in:.whitespacesAndNewlines)
                        Button {
                            typing = false; follow = true
                            send(session.composingNew ? "new" : "send",text)
                        } label: {
                            Image(systemName:"arrow.up").font(.headline).frame(width:46,height:46)
                                .background(accent,in:Circle()).foregroundStyle(.black)
                        }.accessibilityLabel(session.composingNew ? "Start task" : "Send message")
                            .disabled(!ready || session.busy || text.isEmpty || text.hasPrefix("/") || text.utf8.count>3200)
                    }
                    if session.chatDraft.utf8.count>3200 { Text("Shorten this message to 3,200 bytes.").font(.caption) }
                    if session.chatDraft.trimmingCharacters(in:.whitespacesAndNewlines).hasPrefix("/") {
                        Text("Run slash commands on the computer.").font(.caption)
                    }
                }
            }.padding(.horizontal,18).padding(.bottom,12)
        }
        .onChange(of:view.permission?.id) { _,_ in details=nil; typing=false }
        .onChange(of:view.conversation) { _,_ in follow=true }
        .sheet(item:$details) { request in
            VStack(alignment:.leading,spacing:15) {
                Text("Permission needed").font(.title2.bold())
                Text([view.project,view.agent,request.kind].compactMap{$0}.joined(separator:" · ")).foregroundStyle(accent)
                ScrollView {
                    Text(request.title + (request.detail.isEmpty ? "" : "\n\n"+request.detail))
                        .font(.body.monospaced()).frame(maxWidth:.infinity,alignment:.leading).textSelection(.enabled)
                }
                if request.canAllow {
                    Button("Allow once") { details=nil; send("allow",request.id) }.buttonStyle(ReviewAction())
                }
                Button("Deny",role:.destructive) { details=nil; send("deny",request.id) }
                    .frame(maxWidth:.infinity,minHeight:48)
            }.padding(22).presentationDragIndicator(.visible).preferredColorScheme(.dark)
        }
        .confirmationDialog("Stop the running task?",isPresented:$confirmStop,titleVisibility:.visible) {
            Button("Stop task",role:.destructive) { send("stop") }
        }
    }
}

private struct ReviewAction: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.headline).frame(maxWidth:.infinity,minHeight:48)
            .foregroundStyle(.black).background(Color(red:0.75,green:0.68,blue:1),in:Capsule())
            .opacity(configuration.isPressed ? 0.7 : 1)
    }
}
