import AppKit
import Foundation

// The helper receives one brief on standard input.
struct Proposal: Decodable {
    let brief: String
    let recommended: String
    let both: Bool
}
let data = FileHandle.standardInput.readDataToEndOfFile()
guard let plan = try? JSONDecoder().decode(Proposal.self, from: data),
      !plan.brief.isEmpty, plan.brief.utf8.count <= 1200,
      ["ChatGPT", "Grok"].contains(plan.recommended) else { exit(1) }
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let alert = NSAlert()
alert.messageText = plan.both ? "Ask ChatGPT and Grok independently?" : "Ask \(plan.recommended) for a second opinion?"
alert.informativeText = "Check for private details. Only the text below goes to the provider you choose. Ask Both sends it separately to ChatGPT and Grok. Qwen prepares the final answer on the Spark."
let text = NSTextField(wrappingLabelWithString: plan.brief)
text.font = .systemFont(ofSize: 15)
text.lineBreakMode = .byWordWrapping
text.maximumNumberOfLines = 0
text.preferredMaxLayoutWidth = 460
text.isSelectable = true
let height = max(54, ceil(text.fittingSize.height) + 12)
guard height <= 310 else { exit(1) }
text.frame = NSRect(x: 0, y: 0, width: 466, height: height)
alert.addButton(withTitle: "Keep Local").keyEquivalent = "\r"
if plan.both {
    alert.addButton(withTitle: "Send to Both")
} else {
    alert.addButton(withTitle: "Send to \(plan.recommended)")
    alert.addButton(withTitle: "Ask Both")
}
let note = NSTextField(labelWithString: "Returns to local processing after 45 seconds")
note.font = .systemFont(ofSize: 12)
note.textColor = .secondaryLabelColor
note.sizeToFit()
let view = NSView(frame: NSRect(x: 0, y: 0, width: 466, height: height + 30))
text.setFrameOrigin(NSPoint(x: 0, y: 27))
view.addSubview(text)
view.addSubview(note)
alert.accessoryView = view
alert.window.title = "Hermes • Spark review"
alert.window.sharingType = .none
app.activate(ignoringOtherApps: true)
let timer = Timer(timeInterval: 45, repeats: false) { _ in NSApp.abortModal() }
RunLoop.main.add(timer, forMode: .modalPanel)
let choice = alert.runModal()
timer.invalidate()
switch choice {
case .alertSecondButtonReturn: print(plan.both ? "both" : "one")
case .alertThirdButtonReturn: print(plan.both ? "local" : "both")
default: print("local")
}
