"""Проверка защиты файлов оболочки: правка, новый и удалённый файл возвращаются, версия модели — в keep/.
Только временная папка. Запуск: python3 lifeos/shell/workspace_app/guard_check.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from workspace_app import guard  # noqa: E402

fails = []


def ok(cond, what):
    if not cond:
        fails.append(what)


with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    main = d / 'shell' / 'workspace.py'
    app = d / 'shell' / 'workspace_app'
    (app / 'static').mkdir(parents=True)
    (app / '__pycache__').mkdir()
    main.write_text('main\n', encoding='utf-8', newline='\n')
    (app / 'chat.py').write_text('chat\n', encoding='utf-8', newline='\n')
    (app / 'static' / 'shell.js').write_text('js\n', encoding='utf-8', newline='\n')
    (app / 'gone.py').write_text('gone\n', encoding='utf-8', newline='\n')
    (app / '__pycache__' / 'chat.cpython.pyc').write_bytes(b'x')
    other = d / 'vault' / 'page.md'
    other.parent.mkdir()
    other.write_text('page\n', encoding='utf-8', newline='\n')

    snap = guard.take([main, app])
    keep = d / 'keep'
    ok(guard.restore(snap, keep) == [], 'без правок — пусто, ничего не тронуто')
    ok(not keep.exists(), 'без правок keep не создаётся')

    main.write_text('main hacked\n', encoding='utf-8', newline='\n')                     # правка
    (app / 'static' / 'new.js').write_text('new\n', encoding='utf-8', newline='\n')      # новый файл
    (app / 'gone.py').unlink()                           # удаление
    (app / '__pycache__' / 'chat.cpython.pyc').write_bytes(b'yy')   # кэш — не правка
    other.write_text('page edited\n', encoding='utf-8', newline='\n')                    # заметка вне оболочки — не наше дело
    changed = guard.restore(snap, keep)
    ok(sorted(changed) == ['workspace.py', 'workspace_app/gone.py', 'workspace_app/static/new.js'], f'список правок: {changed}')
    ok(main.read_text(encoding='utf-8') == 'main\n', 'правка возвращена')
    ok(not (app / 'static' / 'new.js').exists(), 'новый файл убран')
    ok((app / 'gone.py').read_text(encoding='utf-8') == 'gone\n', 'удалённый восстановлен')
    ok((keep / 'workspace.py').read_text(encoding='utf-8') == 'main hacked\n', 'версия модели сохранена в keep/')
    ok((keep / 'workspace_app' / 'static' / 'new.js').read_text(encoding='utf-8') == 'new\n', 'новый файл модели сохранён в keep/')
    ok(other.read_text(encoding='utf-8') == 'page edited\n', 'файлы вне оболочки не трогаются')
    ok((app / '__pycache__' / 'chat.cpython.pyc').read_bytes() == b'yy', '__pycache__ не откатывается')
    ok(guard.restore(snap, keep) == [], 'после отката — снова чисто')
    ok(guard.keep_dir(d).parent == d, 'keep_dir — внутри базы')

if fails:
    print('\n'.join('✗ ' + f for f in fails))
    sys.exit(1)
print('guard: правка, новый и удалённый файл возвращаются, версия модели — в keep/')
