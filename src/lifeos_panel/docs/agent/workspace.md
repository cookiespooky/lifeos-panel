# Life OS Panel runtime rules

The core works without this tool. Read these rules before changing its runtime, plugin or sync behaviour.

## Panel extraction boundary

All panel runtime and checks live in this package: shell in `src/lifeos_panel/shell/`,
server/sync/services/drop in `src/lifeos_panel/server/`. Core commands execute the optional panel tool with the
selected vault, CONF and CLI prefix; they import no panel package. Run `python3 check.py` there; `bin/check`
covers core adapters and absence checks with no panel installed. The temporary server API loader is gone.
Legacy workspace/server/service/drop script paths and installer paths remain forwarding stubs for existing jobs.
The server uses `CONF/token`; the installer preserves it and writes vault, CONF and CLI into its plist, reporting
only the token file path. Existing default-CONF installations keep the same path. A custom-CONF server installation
must have its token in that CONF before switching; do not copy credentials from another installation.
The standalone HTTP drop service and its deploy script are bundled resources (`lifeos-panel drop serve|deploy`);
they need no vault. Deploy scripts are checked for syntax, never run by the checks.
The shell and Obsidian share `obsidian_plugin/main.js` and `styles.css`; no second UI implementation is kept.
Task fixtures and small core-helper copies retain development parity checks while both source trees are available.
The shell's public-key read uses `lifeos drop key --json`.

`src/lifeos_panel/shell/core.py` in the panel checkout is the panel's gateway: integration operations go through the CLI; local helpers are
panel-owned modules. No core source directory is added to the panel process (`docs/panel-extraction.md`).
`core_check.py` blocks core integration imports while importing the panel.
Paths are discovered once through `lifeos path --json`; the panel reads `config` itself with the core's flat-format
semantics. `LIFEOS_CLI` may name the executable or a JSON command prefix; otherwise discovery uses this checkout's
CLI while it is adjacent, then `lifeos` on PATH. The CLI-reported `cli_run` is authoritative after discovery.
`core_paths_check.py` checks the protocol and failure handling; `core_check.py` compares the parser and Git Bash
locator with the core and verifies configuration updates.

The settings object is a panel-owned `UserDict`; the legacy dictionary-sharing adapter has been removed. Integration
edits persist in the vault config before CLI calls read it. No core settings dictionary is imported or shared.

Small helpers live in `src/lifeos_panel/shell/panel_support/` in the panel checkout: agent discovery, CLI flags/output, task lines, privacy and linked
context (including AI callout filtering); `fakebin` is the panel checks' copy of the test helper. The bridge exports
these modules without importing core copies. `support_check.py` checks parity after the documented import rewrites,
and verifies their behaviour while core helper imports are blocked. The local `panel_env` reader has parity too.
Chat protection covers this helper package. The read-only post parser is local too, with copy parity.

Integration boundaries (`integrations_check.py`): `bot availability --json` only checks the local tg-tool executable;
`metrics refresh-if-stale --json` preserves the old cache policy and supports `--dry-run`; `vault-map` runs through
the CLI; `hub tunnel --dry-run --json` plans without SSH. YouGile uses `key --credentials-stdin --json`: login,
password and company travel only in stdin, the core stores the key atomically with private permissions, and stdout
contains saved-path/company metadata only. A company choice returns `needs_company` and `companies` without writing
or issuing a key. `--dry-run` reads no credentials and writes nothing.

Custom-view environments come from `core.view_environment()`: `LIFEOS_PANEL_CODE` points at the panel API, and
`PYTHONPATH` contains only the panel and its compatibility imports. Existing views using `LIFEOS_CODE` plus
`paths`, `private` or a bootstrap-only `_path` get panel-owned facades from `view_api/`, preserving the installed
views without editing the vault. New views import `core` via `LIFEOS_PANEL_CODE` and call core operations through
`LIFEOS_CLI`. Compatibility imports expose settings/privacy, not the core's script lookup.

Model recalculation, observe build/context and supervised services use the CLI prefix. Child service environments
preserve vault/CONF and select console Python on Windows. The unused model-skill path substitution was removed
from chat prompt assembly (the prompt contains no such placeholder). `detached_check.py` copies only panel code
and panel-owned static assets into a scratch tree, blocks core imports, and exercises old/new custom views.
Static plugin assets keep their sibling layout until their planned move; keep them available when shell moves.

Only the explicit missing hub command on a machine without hub settings or a vault lock permits single-machine
scheduling. Keep other errors and standby roles inactive. Exercise both paths in shell/scheduler_check.py.
Hub role reads use `lifeos hub status --offline --json`, with no fetch or writes. Scheduled checkpoint
commands use `--scheduled`: the core records the attempt before preflight, including a failure, and never records
it with `--dry-run`. The status fields `last_checkpoint` and `checkpoint_every` control the interval.

The panel is optional: core modules must not import it. `restore/hubrole.py` owns the tunnel settings reader shared
by hub and panel; `panel_optional_check.py` exercises core commands with panel files absent. Chat protection includes
`core.py`, the helper package and view API alongside the shell entry point and app folder.

## Команды

```bash
lifeos-panel workspace install <хранилище>   # оболочка в launchd (+ туннель на сервер, если задан workspace_tunnel); пароль извне — lifeos workspace password
lifeos-panel plugin install <хранилище>   # плагин в хранилище Obsidian (дальше синк везёт его на телефон)
open <plugin directory>/prototype.html      # пульт Obsidian в браузере: настоящий main.js на выдуманных данных и конфиге
```

Пульт — оболочка `lifeos workspace` (os), одна на все хранилища: в хранилище с делом компании (`settings.md`) её первые
страницы — Сегодня, Сделки, Деньги, Документы, Регламент, База (представление `model`). Удалены 04.11 (decisions-2026-11-04):
пульт `lifeos dash` и `dashsite/`, реестр `lifeos deal`, группы заметок с холстами, агент обсерватории и `lifeos space`,
опыт `walk_bench`, пробы `lifeos kinds` и `schema/` — код в истории git. Веб-версия (`lifeos/web/`), публичное демо, страница `lifeos walk` и расширение
VS Code — в архиве: тег `pre-panel-archive`.

Telegram is optional and lives in the separate `tg-tool`: its account reader, bot server/client, note writer and
schedulers are there. Life OS keeps only the `lifeos tg` / `lifeos bot` bridge, its `/tasks` program, the dictionary
exported by `lifeos bot strings`, and matching received people to vault notes. The core and panel work without
`tg-tool`; Integrations shows the repository and install command instead of a failed check.

## Что нельзя сломать

- **The bot stores no plain text and answers no stranger.** Received items are written only through `encrypt`; without a certificate
  бот не запускается. Владелец — один, привязывается одноразовым кодом; группы — только добавленные им. В журнал —
  номера, не текст. Наружу бот шлёт владельцу и только ему (`outbox/`), в группы — только ответы на команды и `bot send --yes` в чат из
  `bot_send_chats`; файлы — тем же путём (`--file`, документом), путь файла в задании — только имя внутри `outbox/`. Новое поведение — вместе с проверкой в
  `../tg-tool/tests/bot_end_to_end_check.py` and `lifeos/inbox/bot_command_check.py`.
- **Чат пишет только по прямой просьбе и только в разрешённые папки** (`WRITE_DIRS`, `WRITE_DENY`, `chat_deny`);
  то же правило — в `PLACE_TARGET` плагина и в `server/prompt.md`: менять все три вместе.
- **Чат сервера 8790 читает только хранилище и сайт.** `claude -p` из `/ask` получает `Read` по пути хранилища, а не
  голый `Read`/`Grep`/`Glob` (голый открывал любой файл Мака тому, у кого токен, 15.11); `SECRET_READS` запрещены поверх.
  `lifeos observe note` выводит путь только внутри хранилища. Токен — `hmac.compare_digest`.
- **«Интеграции» оболочки не отдают секретов и пишут только названное.** Новое подключение — запись в
  `settings.items()` с образцом для каждого значения `lifeos.yaml`; ключи, которые что-то включают или разрешают
  (`post_send`, `brief_send`, `workspace_permissions`), полями страницы не становятся. Проверка — в `workspace_check.py`.
- **Оболочка (`lifeos workspace`): страницы — заметки с представлениями, данные по запросу, модель оболочку не правит.**
  Страница — заметка `type: page` в `workspace/` хранилища с блоками ```` ```lifeos-view``` ````; представление — функция
  данных (общие — в `workspace.py`, свои — `workspace/views/<имя>.py` отдельным процессом с пределом времени) и
  отрисовка (`page/page.js` или `<имя>.js`). Данные отдаются на запрос страницы, общие — с кешем по отпечатку файлов;
  по дороге ищутся ошибки в заметках. Порт страниц — только чтение (закрытое и исключённое не видно, `workspace_app/vault.py`),
  наружу страница может лишь `postMessage`; единственная запись по запросу страницы — пересчёт `lifeos model` в
  представлении `model`, когда заметки новее подсчёта (вычисленные блоки и сводки — в `STATE/model/`, заметками только по `model_notes` — пишет только он). Чат —
  `workspace_app/chat.py` с `mode`/`cwd`: полная сессия Claude Code, но правка `workspace.py` и `workspace_app/` ей запрещена. У Codex запрета списком нет:
  `workspace_app/guard.py` снимает эти файлы до хода и возвращает после, версия Codex — в `WS/rejected/`; ход Codex идёт
  через ту же проверку страниц и версию (`after_turn`), песочница — `workspace-write` и при `resume`. Версия — коммит только папки страниц.
  `/api` — с `X-Workspace` и своим `Origin`, чужой `Host` — отказ. Настройки (расписание, версии, интеграции из
  `workspace_app/settings.py`) рисует сама оболочка, не страница. Режим «с подтверждением» — `manual` и мост
  `workspace_app/lib/approve_mcp.py` со своим ключом на каждый запуск: без ответа человека — отказ. Проверка — `workspace_check.py`.
- **Дайджест в оболочке — только после галочек.** Просьба о дайджесте в чате и кнопка «Дайджест» не зовут модель, а
  показывают разделы — подключённые источники `lifeos collect --list --json` (подпись своего источника — из
  `collectors: [имя = Подпись]`) — и «Запустить»; по расписанию — только если владелец включил его в оболочке
  (`WS/settings.json`, по умолчанию выключено), отдельным разговором. Сборщики после «Запустить» запускает сама
  оболочка, до модели (`lifeos collect … --json --progress --wait`, с `--match`, когда задан `people_keys`): ход по
  разделам — в статус чата, опоздавший раздел не держит остальные; JSON — файлом в `WS/digests/` (вне хранилища и
  git, 600), модели — путь к нему. Проверка — `workspace_check.py`.
- **Раздел «Хранилище» оболочки ничего не пишет и не выходит за хранилище.** У `/api/vault/*` нет записи; новый вид
  файла, который отдаётся как есть, — только в `vault.RAW` и только тот, что браузер не исполняет. Остальное (документы,
  архивы, svg) — только скачиванием: `vault.DOWNLOAD`, `application/octet-stream` с `attachment`, не больше `DOWNLOAD_MAX`.
  `[[файл.png]]` путём или по имени открывает файл (`resolve`), не только заметку. Проверка — `workspace_check.py`.
- **Заметки с пульта пишет только `workspace_app/edit.py`**, а не расширение чтения «Хранилища»: новая — во входящие,
  как мысль боту (`type: raw`, `source: workspace`), правка — только видного в «Хранилище» и не в папках со своим
  писателем (`workspace_edit_deny`), только если текст заметки не менялся с открытия (отпечаток, не время: Templater
  на Маке перезаписывает новый файл тем же текстом). Правка сохраняется сама — через паузу в наборе и при уходе со
  страницы; отказ останавливает автосохранение, текст остаётся в окне. Ещё три записи там же: файл к заметке — в
  `<папка заметки>/files/`, не `.md`, не поверх чужого (`attach`; ссылку вставляет редактор обычной правкой); пустой
  черновик поста в папке постов (`draft`); время и сети поста (`socialpage.set_post` через `save`: вышедший пост —
  отказ, `publish` ставит человек на пульте, не модель). Только порт оболочки после входа;
  страница лишь просит открыть редактор. Новое место записи — вместе с проверкой в `workspace_check.py`.
- **Без связи — обычный пульт, а не отдельный режим** (владелец, 08.11). В памяти телефона — вид оболочки и страниц,
  копия состояния оболочки без чатов (`shell.js`, `state`), последние данные страниц (`static/sw.js`, `page/sw.js`,
  копия в `page.js`: только ответы `/api/page` и `/api/data`) и то, что ждёт отправки: черновик новой заметки, очередь
  `queue` и правки `edits` (`shell.js`). Копии стираются страницей входа (`login.js`, `?forget`), ждущее — нет: это текст
  человека. Вход, билет, чат, заметки «Хранилища» и свои представления мимо кеша. Пульт открывается из копии и
  обновляется в фоне; заметки уходят сами, когда связь вернётся, с номером (повтор не создаёт вторую,
  `STATE/workspace-notes.json`) и временем написания; правка — с версией, от которой правили: заметка менялась — отказ.
  Что со связью — строкой в карточке «Сервер» (`workspace-link`, `page.js`). Сервер без Мака ничего не хранит и не
  синхронизирует (владелец, 04.11). Проверка поведения без связи — в настоящем браузере (оболочку остановить и открыть снова).
- **Снимок сервера — сервисом статистики (`stats_url`) или по SSH** (`server_ssh`, `server_key`, `server_units` в
  `lifeos.yaml`; `lib/pult.js`): по SSH только `systemctl show` и чтение `/proc`; сервер не ответил — прежний снимок с
  тревогой, а не молча старый. `proxy_check` — туннель к прокси строкой в службах (запрос к Anthropic через него);
  `server_refresh_min` — оболочка обновляет карточку сама. Проверка — `pult_check.js`.
- **Жизненные показатели — от сервиса статистики, оболочка спрашивает его сама** (`health` в ответе, `/stats?health=1`):
  `shell.js` (`pollStats`) раз в минуту — показатели, раз в пять — полный ответ, только пока пульт на экране, и шлёт
  страницам `workspace-stats` (только своему адресу страниц); `page.js` рисует пульт из копии с ними поверх — свежо и при
  спящем Маке. Адрес и токен — `stats_target()` в `/api/state` (после входа); CSP оболочки пускает `connect-src` ровно на
  адрес `stats_url`, у страниц — по-прежнему только `'self'`. Виджет «Сервер» при `health` — цвет, статус, счётчик; тап —
  страница `server_page` (`view: system`, `systemCard`). Приложения — строка на приложение. По расписанию Мак берёт
  `/stats` без `fresh=1` (`LIFEOS_PULT_AUTO`): свежий сбор — только по кнопке. Копию стирает страница входа. Проверка —
  `pult_check.js`, `workspace_check.py`.
- **Вход в пульт извне — пароль и код у каждого свой** (`workspace_auth.py`): входов может быть несколько с одними
  правами (владелец и технический), человек находится по паре «пароль + код», сессия помнит чей; смена пароля одного
  закрывает только его входы. `lifeos workspace password [--user Имя] [--remove]`. Проверка — `workspace_check.py`.
- **Новый вход — карточка, пуш и бот; пуш без содержимого** (`webpush.py`): удачный вход — запись `WS/auth/logins.json`,
  карточка «Новый вход» (`logins`, первой на «Сегодня»), пуш на другие устройства и `lifeos bot say` владельцу. Пуш уходит
  пустым и только на адреса служб пушей (`webpush.HOSTS`): текст сервис-воркер берёт у оболочки по cookie — через Apple
  и Google о входе не уходит ничего. Отмечает вход («это я» / «это не я» — закрыть сессию и проверить журнал) только
  оболочка (`/api/login/mark`), страница лишь просит. Ключ VAPID — `CONF/workspace/vapid.json`. Проверка — `workspace_check.py`.
- **Иконки приложения** — `workspace_app/static/icons/` (логотип Life OS, как у сайта): SVG для вкладки, 192/512 и
  маскируемая 512 для Android, 180 без скруглений для экрана «Домой» на iPhone.
- **Вход Claude Code токеном** — файлом `CONF/claude-token` (`claude setup-token`): оболочка отдаёт его запускам модели
  в `CLAUDE_CODE_OAUTH_TOKEN`; токен не печатается и не попадает в журнал.
- **Оболочка рисует карточки кодом плагина.** Страница оболочки зовёт `tasksCard`, `calendarCard`, `serverCard`,
  `siteCard`, `activityCard`, `deepseekCard`, `financeCard`, `renderDashboard`, `parseTaskLine`, `parseFinance` и берёт у
  них имена полей: правка любой из них меняет и оболочку — после неё `workspace_check.py` и взгляд на «Сегодня».
- **Плагин обновляется на телефоне сам** при синке, по хешу файлов: сломанный `main.js` уедет на телефон.
  После правки — `node --check`, снимок `prototype.html` до и после, установка в хранилище
  (`lifeos-panel plugin install`) и проверка в Obsidian.

Workspace versions must use a repository whose top-level directory equals the selected vault. Never stage a parent repository. The standalone first-launch check covers an ignored nested vault and an unchanged parent index; full workspace checks retain versioning for a vault with its own repository.
