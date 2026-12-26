# Life OS Panel — agent instructions

- This is a separate optional tool. The Life OS core must work without it; never add a core import of this package.
- Continue extraction from `../lifeos/docs/panel-extraction.md` while both development checkouts are adjacent.
- Python 3.10+. Code, CLI output, comments and documentation are English. Keep personal names, hosts, tokens and home paths out.
- Core operations use CLI contracts, including `lifeos path --json`. Never import core modules or depend on core script paths.
- Public contributor gate: `python3 check.py --standalone`, using the shipped invented CLI fixture and no sibling checkout.
- In a development checkout, also run `LIFEOS_CORE_CHECKOUT=/path/to/core python3 check.py` (or its default adjacent compatible core) before a commit. Private-source parity is a development check, not a public requirement.
- Checks use invented data and no accounts or external network.
- Private-data checks read `~/.config/lifeos-panel/private-words` and `name-vaults`, outside this repository.
- Stage named paths. Start this repository from fresh files; never copy the core's Git history.
- No remote or publication until the owner explicitly requests it. Commit and publication are separate actions.
- The workspace runtime lives in `src/lifeos_panel/shell/`; chat/sync, services and drop live in `src/lifeos_panel/server/`.
- Keep the existing `lifeos workspace` entry point and the core-side forwarding paths working during extraction.
- Tests may read adjacent core source for contract/copy parity; runtime code must only use its CLI.

- Read `src/lifeos_panel/docs/agent/workspace.md` before runtime/plugin changes. Remote setup rules are in `src/lifeos_panel/docs/setups/remote-panel.md`.
- Plugin resources live in `obsidian_plugin/`, remote scripts in `remote/`, under `src/lifeos_panel/`. Never change the `lifeos-chat` ID.
- Do not run remote setup, remote checks, a browser or plugin installation on a real vault as part of the code checks.
