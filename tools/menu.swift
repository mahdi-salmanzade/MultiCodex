// The MultiCodex menu-bar item. Built by `multicodex menu`.
//
// macOS hands every codex:// link to one application. This app takes that
// role and passes each link to the account chosen in its menu. Everything
// else it does is a call to the multicodex command it was built from.

import AppKit
import ServiceManagement

let codexBundleID = "com.openai.codex"
let scheme = "codex"

struct Profile {
    let name: String
    let running: Bool
    let ready: Bool
    var title: String { name == "default" ? "Default" : name }
}

func setLinkHandler(_ app: URL, then done: @escaping () -> Void = {}) {
    NSWorkspace.shared.setDefaultApplication(at: app, toOpenURLsWithScheme: scheme) { _ in done() }
}

// Codex takes codex: for itself each time it starts, and takes it back here
// when the menu is removed.
func releaseLinks(then done: @escaping () -> Void) {
    guard let codex = NSWorkspace.shared.urlForApplication(withBundleIdentifier: codexBundleID) else {
        return done()
    }
    setLinkHandler(codex, then: done)
}

final class Controller: NSObject, NSApplicationDelegate, NSMenuDelegate {
    let cli = Bundle.main.object(forInfoDictionaryKey: "MultiCodexCLI") as? String ?? ""
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    var target = "default"
    var profiles: [Profile] = []
    var busy = 0 { didSet { showIcon() } }

    // MARK: multicodex

    func multicodex(_ arguments: [String]) -> (ok: Bool, output: String) {
        let process = Process(), pipe = Pipe()
        process.executableURL = URL(fileURLWithPath: "/bin/bash")
        process.arguments = [cli] + arguments
        process.standardOutput = pipe
        process.standardError = pipe
        process.standardInput = FileHandle.nullDevice
        do { try process.run() } catch { return (false, "Could not run \(cli): \(error.localizedDescription)") }
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        let text = String(decoding: data, as: UTF8.self)
            .replacingOccurrences(of: "\u{1B}\\[[0-9;]*m", with: "", options: .regularExpression)
            .trimmingCharacters(in: .whitespacesAndNewlines)
        return (process.terminationStatus == 0, text)
    }

    // Runs commands in turn off the main thread and reports the first failure.
    func perform(_ commands: [[String]], failure: String, pause: TimeInterval = 0) {
        busy += 1
        DispatchQueue.global(qos: .userInitiated).async {
            var problem: String?
            for command in commands {
                let result = self.multicodex(command)
                if !result.ok { problem = result.output; break }
                Thread.sleep(forTimeInterval: pause)
            }
            DispatchQueue.main.async {
                self.busy -= 1
                if let problem { self.alert(failure, problem) }
            }
        }
    }

    func refresh() {
        var found: [Profile] = []
        for line in multicodex(["list", "--porcelain"]).output.split(separator: "\n") {
            let fields = line.split(separator: "\t", omittingEmptySubsequences: false).map(String.init)
            if fields.count == 2, fields[0] == "target" { target = fields[1] }
            if fields.count == 6, fields[0] == "profile" {
                found.append(Profile(name: fields[1], running: fields[4] == "running", ready: fields[5] == "ready"))
            }
        }
        profiles = found
    }

    // MARK: links

    var handlesLinks: Bool {
        guard let probe = URL(string: "\(scheme)://probe"),
              let handler = NSWorkspace.shared.urlForApplication(toOpen: probe) else { return false }
        return handler.standardizedFileURL == Bundle.main.bundleURL.standardizedFileURL
    }

    func claimLinks() {
        if !handlesLinks { setLinkHandler(Bundle.main.bundleURL) }
    }

    @objc func received(_ event: NSAppleEventDescriptor, reply: NSAppleEventDescriptor) {
        guard let link = event.paramDescriptor(forKeyword: keyDirectObject)?.stringValue else { return }
        refresh()
        var destination = target
        if destination == "ask" {
            guard let chosen = ask(link) else { return }
            destination = chosen
        }
        perform([["open", destination, link]], failure: "Could not open the link")
    }

    func ask(_ link: String) -> String? {
        let choices = profiles.filter(\.ready)
        let prompt = NSAlert()
        prompt.messageText = "Open this Codex link in…"
        prompt.informativeText = link.count > 120 ? link.prefix(120) + "…" : link
        let picker = NSPopUpButton(frame: NSRect(x: 0, y: 0, width: 260, height: 26))
        picker.addItems(withTitles: choices.map(\.title))
        if let running = choices.firstIndex(where: \.running) { picker.selectItem(at: running) }
        prompt.accessoryView = picker
        prompt.addButton(withTitle: "Open")
        prompt.addButton(withTitle: "Cancel")
        NSApp.activate(ignoringOtherApps: true)
        guard prompt.runModal() == .alertFirstButtonReturn, picker.indexOfSelectedItem >= 0 else { return nil }
        return choices[picker.indexOfSelectedItem].name
    }

    // MARK: menu

    func showIcon() {
        let name = busy > 0 ? "ellipsis.circle" : "square.on.square"
        item.button?.image = NSImage(systemSymbolName: name, accessibilityDescription: "MultiCodex")
    }

    func header(_ title: String) -> NSMenuItem {
        if #available(macOS 14.0, *) { return .sectionHeader(title: title) }
        let header = NSMenuItem(title: title, action: nil, keyEquivalent: "")
        header.isEnabled = false
        return header
    }

    func entry(_ title: String, _ action: Selector, _ value: String? = nil) -> NSMenuItem {
        let entry = NSMenuItem(title: title, action: action, keyEquivalent: "")
        entry.target = self
        entry.representedObject = value
        return entry
    }

    func menuNeedsUpdate(_ menu: NSMenu) {
        refresh()
        claimLinks()
        menu.removeAllItems()

        menu.addItem(header("Links open in"))
        for profile in profiles {
            let choice = entry(profile.title, #selector(chooseTarget(_:)), profile.name)
            choice.state = target == profile.name ? .on : .off
            choice.isEnabled = profile.ready
            menu.addItem(choice)
        }
        let asking = entry("Ask each time", #selector(chooseTarget(_:)), "ask")
        asking.state = target == "ask" ? .on : .off
        menu.addItem(asking)

        menu.addItem(.separator())
        menu.addItem(header("Open"))
        for profile in profiles {
            let state = profile.running ? "running" : profile.ready ? "" : "needs setup"
            let open = entry(profile.title, #selector(openProfile(_:)), profile.name)
            if !state.isEmpty {
                let title = NSMutableAttributedString(string: profile.title)
                title.append(NSAttributedString(string: "  \(state)", attributes: [
                    .foregroundColor: NSColor.secondaryLabelColor,
                    .font: NSFont.menuFont(ofSize: NSFont.smallSystemFontSize),
                ]))
                open.attributedTitle = title
            }
            menu.addItem(open)
        }
        menu.addItem(entry("Open All", #selector(openAll), nil))
        menu.addItem(entry("New Account…", #selector(newProfile), nil))

        menu.addItem(.separator())
        let login = entry("Open at Login", #selector(toggleLogin), nil)
        login.state = SMAppService.mainApp.status == .enabled ? .on : .off
        menu.addItem(login)
        menu.addItem(entry("Quit MultiCodex Menu", #selector(quit), nil))
    }

    @objc func chooseTarget(_ sender: NSMenuItem) {
        guard let name = sender.representedObject as? String else { return }
        let result = multicodex(["links", name])
        if !result.ok { alert("Could not change where links open", result.output) }
    }

    @objc func openProfile(_ sender: NSMenuItem) {
        guard let name = sender.representedObject as? String,
              let profile = profiles.first(where: { $0.name == name }) else { return }
        // An account whose app is missing is rebuilt first; its data is kept.
        let commands = profile.ready ? [["launch", name]] : [["sync", name], ["launch", name]]
        perform(commands, failure: "Could not open \(profile.title)")
    }

    @objc func openAll() {
        let stopped = profiles.filter { $0.ready && !$0.running }.map { ["launch", $0.name] }
        // Codex instances that start together race and most of them exit.
        perform(stopped, failure: "Could not open every account", pause: 5)
    }

    @objc func newProfile() {
        let prompt = NSAlert()
        prompt.messageText = "New Codex account"
        prompt.informativeText = "Name it with letters, digits, dots, dashes or underscores. It gets its own app, sign-in and chats."
        let name = NSTextField(frame: NSRect(x: 0, y: 30, width: 280, height: 24))
        name.placeholderString = "personal"
        let official = NSButton(checkboxWithTitle: "Run on the official app (needed for Skydive)", target: nil, action: nil)
        official.frame = NSRect(x: 0, y: 0, width: 280, height: 22)
        let fields = NSView(frame: NSRect(x: 0, y: 0, width: 280, height: 56))
        fields.addSubview(name)
        fields.addSubview(official)
        prompt.accessoryView = fields
        prompt.addButton(withTitle: "Create")
        prompt.addButton(withTitle: "Cancel")
        prompt.window.initialFirstResponder = name
        NSApp.activate(ignoringOtherApps: true)
        guard prompt.runModal() == .alertFirstButtonReturn else { return }
        let chosen = name.stringValue.trimmingCharacters(in: .whitespaces)
        guard !chosen.isEmpty else { return }
        let runtime = official.state == .on ? "official" : "own"
        perform([["create", chosen, "--runtime", runtime], ["launch", chosen]],
                failure: "Could not create \(chosen)")
    }

    @objc func toggleLogin() {
        do {
            if SMAppService.mainApp.status == .enabled { try SMAppService.mainApp.unregister() }
            else { try SMAppService.mainApp.register() }
        } catch {
            alert("Could not change Open at Login", error.localizedDescription)
        }
    }

    @objc func quit() {
        releaseLinks { DispatchQueue.main.async { NSApp.terminate(nil) } }
    }

    func alert(_ title: String, _ detail: String) {
        let message = NSAlert()
        message.alertStyle = .warning
        message.messageText = title
        message.informativeText = detail
        NSApp.activate(ignoringOtherApps: true)
        message.runModal()
    }

    // MARK: lifecycle

    func applicationWillFinishLaunching(_ notification: Notification) {
        NSAppleEventManager.shared().setEventHandler(
            self, andSelector: #selector(received(_:reply:)),
            forEventClass: AEEventClass(kInternetEventClass), andEventID: AEEventID(kAEGetURL))
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        // Without an Edit menu, Paste does nothing in the new-account field.
        let edit = NSMenu(title: "Edit")
        edit.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        let editItem = NSMenuItem()
        editItem.submenu = edit
        NSApp.mainMenu = NSMenu()
        NSApp.mainMenu?.addItem(editItem)

        let menu = NSMenu()
        menu.delegate = self
        menu.autoenablesItems = false
        item.menu = menu
        showIcon()

        claimLinks()
        NSWorkspace.shared.notificationCenter.addObserver(
            self, selector: #selector(appLaunched(_:)),
            name: NSWorkspace.didLaunchApplicationNotification, object: nil)
        Timer.scheduledTimer(withTimeInterval: 30, repeats: true) { _ in self.claimLinks() }
    }

    @objc func appLaunched(_ notification: Notification) {
        let app = notification.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication
        guard let id = app?.bundleIdentifier, id != Bundle.main.bundleIdentifier,
              id == codexBundleID || id.hasPrefix("local.multicodex.") else { return }
        for delay in [3.0, 10.0] {
            DispatchQueue.main.asyncAfter(deadline: .now() + delay) { self.claimLinks() }
        }
    }
}

if CommandLine.arguments.contains("--release") {
    let done = DispatchSemaphore(value: 0)
    releaseLinks { done.signal() }
    _ = done.wait(timeout: .now() + 5)
    exit(0)
}

let app = NSApplication.shared
let controller = Controller()
if CommandLine.arguments.contains("--print-menu") {
    // What the menu would show, for checking an install without clicking it.
    let menu = NSMenu()
    controller.menuNeedsUpdate(menu)
    for entry in menu.items { print(entry.isSeparatorItem ? "---" : (entry.state == .on ? "✓ " : "  ") + entry.title) }
    exit(0)
}
app.delegate = controller
app.setActivationPolicy(.accessory)
app.run()
