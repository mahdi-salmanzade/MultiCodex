# MultiCodex

**Run several Codex accounts side by side on one Mac.** Each account gets its own app, name, colored icon, and sign-in.

![Multiple Codex instances with distinct colored icons in the macOS Dock](icons.png)

## Quick start

You need a Mac that runs the official Codex desktop app, and Git (`xcode-select --install`).

**1. Install MultiCodex**

```sh
git clone https://github.com/mahdi-salmanzade/MultiCodex.git ~/MultiCodex
echo 'export PATH="$HOME/MultiCodex/bin:$PATH"' >> ~/.zshrc
source ~/.zshrc
```

Keep the folder: the command runs from it.

**2. Install Codex** (skip this if you already have it)

```sh
multicodex install
```

**3. Create a profile for each account and open them**

```sh
multicodex create work
multicodex create personal
multicodex launch --all
```

Sign in once in each window. After that, open `Codex work` and `Codex personal` from the Dock, Spotlight, or Finder like any other app.

## After a Codex update

Update the official app, quit your profiles, then:

```sh
multicodex sync
```

Accounts, chats, and settings are kept.

Profiles on the official runtime need no sync. They run the official app itself, so they are updated as soon as it is.

## Menu bar

```sh
multicodex menu
```

This adds a small menu to the menu bar. From it you can:

- choose where `codex://` links open: the default account, one profile, or ask each time
- see which accounts are running and open any of them
- create a new account

macOS gives `codex://` links to one app, so the menu receives them and passes each one to the account you chose. That includes the link that finishes a sign-in to a connector. It needs Apple's command line tools (`xcode-select --install`). Remove it with `multicodex menu remove`.

## Skydive and chat tools

Skydive, and chats that read or message other chats, only work in an app signed by OpenAI. Normal profiles are re-signed copies, so switch the profile to the official app. Quit it first, then:

```sh
multicodex sync --runtime official work
multicodex launch work
```

| | Own app (default) | Official app |
| --- | --- | --- |
| Separate account and data | Yes | Yes |
| Own name and icon in the Dock while running | Yes | No, it looks like the official app |
| Skydive and cross-chat tools | No | Yes |
| macOS privacy permissions | Per profile | Shared with the official app |

Switch back with `multicodex sync --runtime own work`. Skydive keeps one set of settings per Mac, so quit it in one account before using it in another.

## Share chats between accounts

Optional, and needs Python 3. This keeps chats and sidebar projects in sync between the official app and a profile:

```sh
multicodex sessions enable work
```

Add `--with personal` to pair two profiles instead. Projects update only while an app is closed, so quit and reopen it to see new ones. Sign-ins and settings are never shared, but synced chats can include the account ID of whoever created them.

## Commands

| Command | What it does |
| --- | --- |
| `multicodex install` | Download, verify, and install the official Codex app |
| `multicodex create <name>` | Create a profile. Options: `--color blue`, `--runtime official` |
| `multicodex launch <name>` | Open a profile |
| `multicodex launch --all` | Open every profile |
| `multicodex list` | Show profiles and whether they are up to date |
| `multicodex sync [name]` | Update profiles after a Codex update. `--force` rebuilds anyway |
| `multicodex sync --runtime official [name]` | Use the official app for Skydive and chat tools. `own` switches back |
| `multicodex open <name> '<codex://link>'` | Open a chat link in a profile, or in the official app with `default` |
| `multicodex menu` | Add the menu-bar item. `menu remove` takes it away |
| `multicodex links [default\|ask\|<name>]` | Show or set where the menu sends `codex://` links |
| `multicodex sessions enable <name>` | Keep chats in sync automatically |
| `multicodex sessions sync <name>` | Sync chats once |
| `multicodex sessions status <name>` | Show whether chat sync is working |
| `multicodex sessions disable <name>` | Stop syncing, keeping the chats |
| `multicodex repair <name>` | Fix chats that won't open after moving a profile |
| `multicodex remove <name>` | **Permanently delete** a profile and its local data. Asks first |
| `multicodex colors` | List the icon colors |
| `multicodex doctor` | Check your setup |

To update MultiCodex itself, run `git pull` in its folder, then `multicodex sync`.

## Good to know

- **Local only.** There is no MultiCodex account, server, or telemetry. Codex itself still connects to OpenAI as usual.
- **Separate accounts, not sandboxes.** Every profile runs as your Mac user and can reach the same files.
- **No changes to Codex's code.** Profiles are copies with a new name, icon, and signature. On APFS disks, copies share space with the original.
- **No extra quota.** MultiCodex does not change what your accounts can do.

More: [Troubleshooting](docs/TROUBLESHOOTING.md) · [How it works and configuration](docs/HOW_IT_WORKS.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

## License

[MIT](LICENSE), except the OpenAI-derived icon artwork ([details](THIRD_PARTY_NOTICES.md)). Created by [Mahdi Salmanzade](https://github.com/mahdi-salmanzade). An independent project, not affiliated with or endorsed by OpenAI.
