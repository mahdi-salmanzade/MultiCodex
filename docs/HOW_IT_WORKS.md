# How it works and configuration

For setup and commands, see the [README](../README.md).

## What a profile is

1. `create` clones the installed official app, using APFS copy-on-write when available and a full copy otherwise.
2. The copy gets its own display name, bundle identifier (`local.multicodex.<name>`), and icon. `CFBundleIconName` is removed so the app's asset catalog does not override the icon.
3. The copy declares its own URL scheme (`codex-<name>:`) and drops its claim on `codex:`, `http:`, and `https:`.
4. A launcher becomes the copy's main executable. It starts the copy or, on the official runtime, the untouched official app, with the profile's own directories. This is why profiles open correctly from Finder, Spotlight, and the Dock.
5. The copy is re-signed, verified, and registered with Launch Services.
6. Each launch sets `CODEX_HOME`, `CODEX_ELECTRON_USER_DATA_PATH`, and `--user-data-dir`. All are needed: Codex's login-shell environment can override `CODEX_HOME` on its own.

Codex's application code is not patched, and this repository contains no OpenAI app. MultiCodex still depends on the app's bundle layout and these settings, so a Codex change to them may need a MultiCodex update.

`sync` replaces only the app copy. It tracks both the version and the build number, and refuses to rebuild a running profile. Creating or syncing restarts the Dock briefly to refresh icons.

## Runtimes

With `--runtime own`, the default, a profile runs its re-signed copy. Codex serves its cross-chat tools only to processes signed by OpenAI, and Skydive closes as soon as a re-signed copy opens it. With `--runtime official`, the profile runs the official app on its own account and data, so both work.

After updating MultiCodex or moving the official app, quit an official-runtime profile and run `multicodex sync <name>` once to refresh its launcher.

## Chat links

macOS gives `codex://` links to one application. Codex claims the scheme every time it starts, so a running profile on its own runtime can hold it until the official app is opened again; this includes the link that finishes an MCP login. `multicodex doctor` shows which app holds it. `multicodex open` sends a link to a specific profile regardless, and says so if the chat belongs to another one.

`multicodex menu` builds a small menu-bar app from `tools/menu.swift` into `~/Applications/MultiCodex.app` and makes it the application for `codex://`. It passes each link to the account chosen in the menu by running `multicodex open`, and takes the scheme back whenever a Codex app claims it at startup. Quitting or removing the menu returns the scheme to the official app. The choice is stored in `~/.multicodex/profiles/.links`. The menu runs the `multicodex` command from the checkout it was built from, so rebuild it with `multicodex menu` after moving the checkout.

## Where things are stored

| Location | Contents |
| --- | --- |
| `/Applications/ChatGPT.app` or `/Applications/Codex.app` | Official Codex app |
| `~/Applications/Codex <name>.app` | Profile app |
| `~/Applications/MultiCodex.app` | The menu-bar item, if added |
| `~/.multicodex/profiles/<name>` | The profile's Codex home: credentials and chats |
| `~/Library/Application Support/MultiCodex/<name>` | The profile's Electron data |
| `~/.multicodex/session-sync` | Chat sync state, logs, and backups |
| `~/.codex` | The official app's own Codex home, shown as `default` |

`remove` deletes a profile's app, credentials, chats, and settings from this Mac. It does not delete the OpenAI account. Back up anything you need first.

Without chat sync, profile commands do not modify `~/.codex`.

## Chat sync

`sessions enable` syncs now, then every 15 seconds and at login through a LaunchAgent. It syncs chats, message history, attachment records, titles, archive state, projects, and sections in both directions. Credentials, settings, read receipts, remote-control enrollment, and scheduled jobs stay separate.

- The first run backs up both apps' chat databases, so it needs extra disk space and can take a while.
- Chat files stay where they were created and both apps refer to them there. Keep both profiles in place.
- Each app reads its sidebar projects only when it opens, so project changes are written while that app is closed. `sessions status` lists apps still waiting to be quit.

See [limits and conflict handling](TROUBLESHOOTING.md#shared-conversations-are-missing-or-out-of-date).

## Names and colors

Profile names can use letters, digits, dots, underscores, and hyphens. They cannot start with a dot, and `default` is reserved.

Colors: blue, green, purple, orange, red, teal, pink, yellow, indigo, graphite. Without `--color`, the next unused one is picked.

## Configuration

Set these in `~/.zshrc` so every command uses the same values.

| Variable | Default | Purpose |
| --- | --- | --- |
| `MULTICODEX_APP` | Found in `/Applications` | Path of the official app, and where `install` puts it |
| `MULTICODEX_ROOT` | `~/.multicodex/profiles` | Where profiles live. Changing it does not move existing ones |
| `MULTICODEX_ICONS` | `assets/icons` in this repository | Folder with the ten `.icns` files |
| `MULTICODEX_SIGNING_IDENTITY` | Chosen automatically | Developer ID first, then Apple Development, then ad-hoc (`-`) |

With ad-hoc signing, macOS may ask for privacy permissions again after each rebuild. A signing certificate helps keep them.
