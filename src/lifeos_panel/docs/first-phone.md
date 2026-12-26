# First phone connection

Browser access and Obsidian sync are separate choices. The browser shows the host's panel; it does not
create a local Obsidian vault. Keep remote access opt-in. Never forward port 8790 directly to the internet.
Use a trusted private network; outside it use the separately approved protected remote-access runbook.
The host must be awake and reachable. A localhost address on the phone refers to the phone, not the host.

## Empty iPhone or Android

1. Install Obsidian using the device's app store. The owner opens it and creates a local empty vault.
2. Obtain the reviewed plugin files from the installed panel package (`lifeos-panel paths --json`):
   manifest.json, main.js and styles.css. No public community-plugin listing is promised.
3. Before first sync, copy those three files into the phone vault's `.obsidian/plugins/lifeos-chat/` using
   a device file-transfer route that exposes that vault. On Android a computer/file manager may provide it;
   on iPhone verify Files or the chosen computer transfer can actually reach the vault. If it cannot, stop:
   plugin bootstrap is blocked; server sync cannot install a plugin that is not running. Do not copy data.json.
4. The owner opens Obsidian Settings → Community plugins, turns off restricted mode if they accept the plugin,
   reloads Obsidian and enables Life OS (`lifeos-chat`). Confirm the ID, not a similarly named plugin.
5. The owner enters the host address and token locally in plugin settings. Never put them in model chat.
   Keep data.json device-local and out of Git and sync. Enable only the intended features.
6. Use manual sync first with one invented note. Confirm phone → host and host → phone, then a second unchanged
   sync. Back up both copies before the first real sync. Do not assume a server alone makes changes available.
7. Edit the same test note on both sides while disconnected. Reconnect and verify both conflicting versions
   survive before choosing a merge. Retry interrupted sync; check for duplicates and unintended overwrites.
8. Plugin upgrade transfers code resources; verify endpoint and local settings remain unchanged. After a
   token rotation, enter the new value locally. To revoke access rotate the server token and update remaining
   approved clients. To roll back disable the plugin and restore reviewed code, preserving notes and settings.

The phone owner must perform the app installation, file access approvals, plugin enablement and credential
entry. Desktop simulated-client checks establish protocol behaviour only. Clean iPhone and Android physical
installation, bootstrap file transfer and reconnect tests remain required before claiming mobile readiness.
QR pairing requires an already installed client; it cannot solve first installation.

Desktop checks: `server/runtime_check.py` covers authenticated upload/download, stale-base conflict refusal,
trash and forbidden device settings/session reads and writes. `obsidian_plugin/install_check.py` covers code
upgrade with preserved settings. Neither check establishes the file-transfer or enablement steps on a phone.

## Prepare a fresh phone without copying secrets

Run `lifeos-panel plugin bundle mobile.zip` on the computer. Transfer the zip privately. Its only entries
are the three plugin files under `.obsidian/plugins/lifeos-chat/`. Extract into the root of the new vault
with a tool that preserves hidden folders. If the device extracts into another folder, move the plugin
folder with an appropriate file manager or transfer the prepared empty vault from the computer.
Verify the plugin appears in Obsidian before enabling it. An archive cannot grant file access on iOS.

## Optional QR pairing for sync

Use an already installed plugin and a host whose HTTPS certificate the phone trusts. The sync listener
is distinct from the browser workspace. Keep it on your private network. Check the hostname, the certificate
chain and access to the private key before starting. Never disable certificate checks.

1. In the panel environment install `python -m pip install "qrcode>=8,<9"` for terminal QR display.
2. Run `lifeos-panel server --host PRIVATE_ADDRESS --port 8791 --tls-cert CHAIN.pem --tls-key KEY.pem`
   with the selected vault and CONF. Without a legacy token this allows paired sync only. Use a single
   sync server for the vault. Stop any previous writer before switching. Plain HTTP refuses pairing.
3. In a separate local terminal for the same vault run `lifeos-panel pair invite https://HOSTNAME:8791`.
   Use the certified host name. Keep the screen private. The invitation expires in two minutes.
4. Scan with the phone camera and open Obsidian in the new vault. Check the displayed host and vault.
   Choose Request access. Type the eight digits shown by that phone into the host terminal.
   Enter alone rejects the request. Select Finish after approval on the phone and run sync manually.
5. The paired token permits sync, including plugin code updates, and the connection check. It cannot
   use chat. Keep device settings private. Use `lifeos-panel pair list` and `lifeos-panel pair revoke ID`
   locally to remove access. Disconnect in plugin settings before re-pairing. Revocation does not erase
   downloaded notes. Back up both sides before changing the sync history.

If the OS cannot open the QR URI or the client blocks HTTPS, use the manual connection instructions on a
trusted network. A lost approval needs a fresh invitation. Revoke any orphaned device shown by the host.
