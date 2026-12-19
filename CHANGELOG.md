# Changelog

## 1.1.0 — 2026-12-19

- Add a menu-bar item with `multicodex menu`. It shows which accounts are running, opens any of them, creates new ones, and chooses where `codex://` links open: the default account, one profile, or ask each time. The menu becomes the app macOS gives those links to and passes each one on, taking the role back when Codex reclaims it at startup. `multicodex links` sets the same choice from the terminal, `launch default` opens the official app, and `menu remove` hands links back to it. Building the menu needs Apple's command line tools.
- Stop reporting official-runtime profiles as stale after a Codex update. They run the official app itself and are already on the new version, so `list` shows that version and `sync` no longer asks you to quit them. Sync still rebuilds their launcher when the app moves or its executable is renamed. Checked against Codex 26.1215.41732 (macOS build 45005).
- Document that Skydive needs `--runtime official`. It closes at once when a re-signed profile opens it, and works when the profile runs on the official app. `create`, `doctor`, and `--help` now say so.
- Shorten the README to setup and commands. Internals, storage locations, and configuration moved to `docs/HOW_IT_WORKS.md`.
- Sync sidebar projects and chat assignments again. Codex moved them from `.codex-global-state.json` to `.codex-global-state.sqlite` and left the old file behind unchanged, so sync kept comparing two frozen copies and reported success while projects added since then never reached the other app. Sync now uses the database when it exists, backs it up before its first change, and reports an unknown database version instead of writing to it. Checked against Codex 26.1212.21740 (macOS build 41015).

- Update compatibility with Codex 26.1209.41427 (macOS build 40556). Optional conversation sharing now syncs attachment records under both the current and legacy table names. If a conversation file is missing, sync defers its attachments and tools and continues importing other chats. Read receipts stay local.
- Distinguish the Codex desktop app from ChatGPT Classic by bundle identifier. Check both `ChatGPT.app` and `Codex.app`, protect unrelated apps during installation, and show the selected path and build in `doctor`. Classic can stay open during sidebar sync.
- Refresh official-runtime launchers when the source app moves, even if the build number stays the same. Existing official-runtime profiles need one `sync` to record their source path.
- Follow symlinks to the source app when cloning so profile branding never changes the original bundle through a copied link.
- Pass shared and remote chat links to Codex without suggesting a local session sync.

- Let chats in a profile read, list, and message other chats again (#1). The app serves those tools only to processes signed by OpenAI, so a re-signed profile's own tools turned it away and requests like `Read codex://threads/<id>` failed. `create --runtime official` and `sync --runtime official [name]` run a profile on the untouched official app with the profile's own account and data; it then shows the official name and icon in the Dock while running. The default is unchanged. Diagnosis and approach from @mdibaiee in #2.
- Add `open <name|default> <codex://link>` to open a chat link in one chosen profile. macOS gives `codex:` to a single application and the app ignores every other scheme, so a copied link could not select a profile. `open` also says which profile a chat belongs to when the target does not have it.
- Fix sidebar sync treating a profile as closed when its app had been started with a link.
- Reserve the profile name `default`, which already meant the official app in `sessions`, and refuse names starting with a dot, which every listing skipped.
- Count only real profiles in `doctor`; hidden folders in the profile root were included.
- Fix the lint failure that had kept CI red since the previous change.
- Correct the troubleshooting guide: profiles open correctly from Finder and the Dock since 1.0.1, and `sync --force` exists.

- Keep syncing conversations after Codex compresses them. Codex now stores finished rollouts as `<name>.jsonl.zst` while still recording `<name>.jsonl`, so sync treated them as missing and silently skipped those conversations. Launch-time path repair had the same blind spot.
- Copy only a project's shared fields between apps, so a backing tied to one ChatGPT account cannot reach another.
- Stop the sync agent's logs growing without limit.
- Report a failing session sync in `doctor`, and say what to do about a schema mismatch: history databases upgrade only once a conversation has been opened.
- Refuse to `remove` a running profile, and stop any sync agent that depends on the removed profile.
- Correct `doctor`'s advice about `codex:` links: every app claims the scheme as it starts, so rebuilding does not release it; opening the official app last does.
- Keep `doctor` running when the app's signature cannot be read, and warn instead of exiting silently.
- Keep `list` aligned with longer version numbers.

- Sync sidebar projects and the chats filed under them. Each app keeps its project list and thread assignments in its own `.codex-global-state.json` under app-specific IDs, so synced chats showed up without their projects. Projects are now matched by folder and merged both ways, including renames, removals and moves between projects; an app's file is updated only while that app is closed, because it reads the file once at launch and overwrites it while running.
- Fix `install` downloading the wrong application. The old download link now serves the separate ChatGPT chat app (`com.openai.chat`), which the bundle identifier check rejected, so a fresh install could not succeed. `install` now downloads Codex from `codex-app-prod/Codex.dmg`, the link the Codex app itself uses.

- Stop profiles from capturing `codex://` links system-wide. Every clone inherited the official app's claim on `codex:`, `http:` and `https:`, and macOS binds one handler per scheme, so the most recently launched profile silently took every deep link — an MCP login could complete in a different profile than the one that started it. Each profile now declares only `codex-<name>:` and leaves the shared schemes to the official app.
- Report which application holds `codex:` in `doctor`.
- Find the bundled icons when the script is run through the `~/.local/bin` symlink the install instructions create. `BASH_SOURCE` reports the link rather than its target, so every sync from that path silently rebuilt profiles with the stock icon.
- Refuse to rebuild a profile whose application is running, instead of replacing the bundle underneath it; `sync` reports it and continues with the rest.

- Fix profiles failing to open from Finder, Spotlight, or the Dock once any other instance was running. Electron takes its data directory only from `--user-data-dir`, which those launches cannot pass, so a profile fell back to the shared default directory, reported `Opening in existing browser session.` and exited. Each profile app now carries a launcher as its main executable that supplies its own settings however it is started.
- Fix most profiles exiting when several were launched in quick succession, which had the same cause.
- Treat a profile application without that launcher as stale so existing profiles are rebuilt on the next sync, and add `sync --force` to rebuild regardless of version.

- Add opt-in two-way conversation sharing with `sessions sync/enable/disable/status`, including paginated message history and a 15-second macOS LaunchAgent.
- Back up conversation databases before sharing, retain separate account state, and report schema mismatches and sync failures.
- Restore moved session paths with `repair <name> [--from /old/profile/home]`.
- Automatically recover the legacy `.codex-profiles` layout on launch when the conversation index and existing session files establish the moved profile's location.
- Preserve occupied old paths and keep launch working if automatic recovery is unavailable.

## 1.0.0 — 2026-09-16

Initial public release.

- Run multiple Codex desktop accounts concurrently with separate Codex and Electron directories.
- Launch all profiles in sequence with `launch --all`, skipping running apps and reporting failures.
- Create named application copies with ten colored icons and unique bundle identifiers.
- Use APFS copy-on-write cloning with a full-copy fallback.
- Download the official app and verify its signature, OpenAI signing team, and bundle identifier before installation.
- Re-sign profile apps using a detected certificate or ad-hoc signing.
- Sync profile apps after official updates while preserving local profile data.
- Track both app version and build number when checking whether sync is needed.
- Include profile listing, installation diagnostics, and confirmed profile removal.
- Create the user Applications directory when needed and show progress while building profiles.
- Document CLI-only isolated launching, setup, updates, privacy boundaries, signing, and troubleshooting.
- Publish original code and documentation under MIT, with separate artwork notices, regression tests, and macOS CI.
