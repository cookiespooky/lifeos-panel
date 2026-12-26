# Life OS Panel

The browser panel runs from this package with `lifeos-panel workspace run`. The Life OS command
`lifeos workspace` forwards to the installed executable with the selected vault and CONF. Without the package,
the core prints the install command and its other tools continue to work.

The other runtimes are `lifeos-panel server`, `lifeos-panel service` and `lifeos-panel drop`. Their Life OS
commands forward in the same way. Existing server, service and drop script paths remain forwarding stubs until
installations switch. Installing the package starts no services and edits no vault.

The chat server keeps its token in the selected `CONF/token`, including when `LIFEOS_CONF` selects another
configuration folder. Its macOS installer preserves an existing token and reports its file path. It writes the
selected vault, CONF and CLI into the job. Existing launchd jobs are changed only by running the installer.

The write-only HTTP drop service runs with `lifeos-panel drop serve` using `TOKEN_SHA256`, `ORIGIN`, `DIR` and
`LISTEN`; it needs no core or vault. `lifeos-panel drop deploy` runs the bundled deployment script using `HOST`,
`ORIGIN` and `VHOST`. Run deployment only with the owner's explicit instruction.

The package includes the panel's pages, fonts, icons and Obsidian plugin resources. The plugin lives in `src/lifeos_panel/obsidian_plugin/`; its ID stays `lifeos-chat`. Python 3.10+, PyYAML, cryptography and Node.js
are needed for the workspace. Its chat also needs the selected local agent executable.

## Browser chat

Expand a reply's activity to read provider display summaries and see tool actions. Claude Code and
Codex CLI can omit summaries, depending on model and settings. The panel requests detailed summaries
from Codex and enables Claude Code's display summaries per turn, preserving vault read restrictions.
The activity stays with the chat in the workspace. Older conversations keep their original step lists.

Upload PNG, JPEG, GIF or WebP files to preview them in the composer and conversation. Codex receives
image attachments through its image flag. For a picture in a reply, use `![description](<files/example.png>)`
or `![[files/example.png]]`. Select the thumbnail to view or download it. Only visible vault images
and uploads from this workspace can be displayed, up to 25 MB each. External URLs remain links.

See [installation and removal](#public-local-installation-and-removal) for the released package.

## Local development

From the adjacent Life OS development checkout, `lifeos tools add lifeos-panel` installs the local folder listed
in its development `tools.lock`. Managed executables are in that checkout's `.venv/bin` (`.venv/Scripts` on
Windows): activate the environment or use the path from `lifeos tools installed lifeos-panel --json`.
Or run `python3 -m pip install .` in your active environment from this folder. Then:

```bash
lifeos-panel --help
lifeos-panel --version
lifeos-panel workspace --help
python3 check.py
```

The check compiles source in memory, checks JavaScript syntax, runs every runtime check on invented vaults, and
scans source for private markers. During extraction it reads the adjacent core for CLI and helper parity checks;
`LIFEOS_CORE_CHECKOUT` selects another core development checkout. Private regexes come from `~/.config/lifeos-panel/private-words`; `name-vaults` lists vault folders whose
person/contact filenames supply additional private names. Neither file belongs in this repository. Isolated checks
may override them with `LIFEOS_PANEL_PRIVATE_WORDS` and `LIFEOS_PANEL_NAME_VAULTS`.

The previous installer paths forward to `lifeos-panel workspace install <vault>` and
`lifeos-panel server install <vault>` on macOS. Run it only when
installing or replacing launchd jobs; normal workspace commands keep the existing jobs.

The development repository has a private remote. Its history stays private; a public distribution must use a reviewed clean file set. Publishing requires the owner's explicit instruction. The extraction sequence is
recorded in the adjacent development core's `docs/panel-extraction.md`.

## Plugin and remote access

`lifeos-panel plugin install <vault> --dry-run` previews installation. Installing preserves existing connection
settings; new settings use the selected CONF. `lifeos-panel remote {tls,check,passthrough,ssh}` forwards to the
bundled scripts. Their help is side-effect-free; actual setup or deployment is explicit.

`lifeos-panel paths --json` locates installed resources and documentation. Runtime rules are
[workspace.md](src/lifeos_panel/docs/agent/workspace.md), with the
[remote runbook](src/lifeos_panel/docs/setups/remote-panel.md) and
[direct SSH setup](src/lifeos_panel/skills/setup/remote-access.md). The core retains only compatibility entry points.

Workspace and server `--help` work outside a vault and initialize no runtime state. Actual runtime commands require
a vault and a working core CLI; missing context returns a short error with a setup hint.

## Public local installation and removal

Use the [Life OS core](https://github.com/cookiespooky/lifeos) for the workspace.
Download the [versioned wheel](https://github.com/cookiespooky/lifeos-panel/releases/tag/v0.3.12).
For a core installation, follow [the verified installation steps](https://github.com/cookiespooky/lifeos/blob/main/docs/optional-panel.md).
The core checks the release digest before installing. For a separate installation, verify the SHA-256
against the core's panel-release.json and substitute the local path below.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install --only-binary=:all: /path/to/lifeos_panel-0.3.12-py3-none-any.whl
.venv/bin/lifeos-panel --help
.venv/bin/lifeos-panel paths --json
```

Upgrade pip before installing: an older build frontend can ignore modern package metadata or fall back to a slow source build. The binary-only command refuses an unavailable dependency wheel; keep that platform pending rather than treating an interrupted build as success.

On Windows use `.venv/Scripts/python` and `.venv/Scripts/lifeos-panel.exe`. Node.js must be on PATH for the workspace. Set LIFEOS_CLI to the separately installed compatible core CLI; put lifeos-panel on PATH or set LIFEOS_PANEL_BIN in the core environment. Supported contract: `lifeos path --json`, task/note/tools CLI, optional hub status handled as unavailable when absent. The public core works without the panel.

Update only this disposable environment with `python -m pip install --upgrade /path/to/reviewed-wheel.whl`. Keep the prior wheel for rollback. Uninstall with `python -m pip uninstall lifeos-panel`; existing vault files and CONF remain. Package removal does not remove jobs or uninstall a plugin already explicitly installed; stop/retire those only as a separate migration.

## Public contributor checks

`python3 check.py --standalone` uses the shipped invented CLI fixture and no sibling checkout: source/JS syntax, resource paths, CLI, blocked core imports, authenticated sync and conflicts. It does not certify full integration or private copy parity. The complete development suite is `LIFEOS_CORE_CHECKOUT=/path/to/compatible-core python3 check.py`; `support_check.py` requires development-only source (postview/hubrole) excluded from the public core. A public contributor does not need those private checks to run standalone checks. Candidate interoperability is tested separately against the generated public core.

On a single machine the public core runs scheduled refreshes and digests without a hub. If the vault has a hub lock or the machine has hub settings, the panel requires a working hub command and an active role.

The panel code uses the [MIT license](LICENSE). See [third-party notices](THIRD_PARTY.md) for the font licenses.

For a release scan, explicitly supply LIFEOS_PANEL_PRIVATE_WORDS and LIFEOS_PANEL_NAME_VAULTS outside the deliverable; an absent list is not proof of no private data. `check.py` currently permits absent local lists during ordinary contributor checks. Review changes to the [resource notices](THIRD_PARTY.md) when adding assets.

If help works but runtime fails, check LIFEOS_CLI, selected LIFEOS_VAULT/CONF, Python dependencies and Node PATH first. For chat, also check the selected local agent. No services start during pip installation. launchd installers are macOS-specific; other platforms require their separately documented service setup and actual platform verification.

On a new vault, run `lifeos workspace run` to create the initial page when the pages folder is missing or empty. Stop it when done, then run `lifeos workspace check`. The check only reads pages. If the folder already contains other files, add a Markdown page with `type: page` in its front matter or select the correct pages folder.

Workspace page versions use only a Git repository rooted at the selected vault. A vault inside an unrelated repository remains usable without staging or committing that parent repository.

Start with the core's `docs/agent-guide.md` and `skills/automation-map/SKILL.md` from the supplied core
source or export. Use one process record for the map and panel; preserve handwritten pages. Ask what the owner
needs each morning, show a preview with the next manual decision, latest verified evidence and actionable
errors, then create a page only with approval. Missing sources must be labelled unavailable. Check a record
change appears without a second status list; uninstalling the panel leaves the Markdown map usable.

For an empty phone follow [first-phone.md](src/lifeos_panel/docs/first-phone.md). Physical iPhone and Android
checks are pending; a protocol test is not a mobile installation test.

Before installing a separately supplied versioned wheel, verify its SHA256 against the independently supplied
reviewed manifest using `shasum -a 256 /path/to/wheel`. A digest obtained with an untrusted wheel establishes
no authenticity. Reject a mismatch before pip runs. Keep the prior wheel and checksum for rollback, update
only a disposable environment first and use `pip check`. No public release URL is available yet. Local wheel
installation does not establish that a stranger can download this package publicly.

A minimal approved morning page can embed the authoritative record directly, without copying its status:

````markdown
---
type: page
title: Morning
---
```lifeos-view
view: note
path: Process.md
```
````

Use a lowercase page filename such as `morning.md`. Replace Process.md with the owner's agreed record path.
Keep the next human decision, last verified result and actionable error in that record. The built-in note view
reads it again on refresh. `automation_map_check.py` exercises this for a studio and a researcher, preserving
page text and reflecting a renamed, paused record. It creates no real schedule or source connection.

Use `lifeos-panel plugin bundle mobile.zip` to prepare a fresh phone. The optional
[QR setup](src/lifeos_panel/docs/first-phone.md#optional-qr-pairing-for-sync) requires the plugin, a trusted TLS
sync listener and approval at the computer. Each device can be revoked independently.

## Model access to notes

The Obsidian plugin reads the map named by `vault_map`. It checks each saved path and builds the
visible title from the current note. A missing map leaves search available. The archive, restricted
paths, private tags, local read bans and model-authored text are excluded. Explicit links to restricted
notes also hide linked copies, including through cycles. A normal future link can stay in a note.
Missing embeds and unresolved source citations are withheld. An allowed image link sends no image data.

The plugin checks saved text and editor text and reuses visibility results within one tool round.
Keep sensitive excerpts in restricted notes. Plain copies without links have no reliable provenance.
After updating this package, install the plugin in the intended vault and reload Obsidian for the new
checks to take effect. Existing settings and plugin ID stay in place.

## Optional workspace features

Set `workspace_social: yes` in the vault's `lifeos.yaml` and restart the workspace to show
the social menu, integration settings and plan. Existing posts alone do not enable these features.
This setting does not approve or send posts.

For a custom view that needs manual refresh, implement a local `lifeos refresh-metrics --json`
command and opt in with `workspace_refresh_metrics: yes`. The view can await
`ask('refresh-metrics')`. The command must limit requests and finish within 55 seconds.
The action accepts no command or arguments from the view.

Set `sidebar: false` on a secondary workspace page to omit its menu entry.
It stays available through page links. This is a navigation option, not an access control.
Add `refresh_on_notes: true` to a view block to refresh its page after a workspace note is saved or removed.
