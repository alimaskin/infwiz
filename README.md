# infwiz — deploy

Минимальное дерево для **выкладки через git**: пакет [`packages/ai-inference-wizard`](packages/ai-inference-wizard).

Папки `notes/`, `wiki/`, `proj/` в репозиторий не попадают (см. `.gitignore`); полная документация проекта остаётся в локальной копии у разработчика.

После `git clone` на сервере рабочий каталог пакета: `…/infwiz/packages/ai-inference-wizard` (или переименуйте каталог клона как удобно).

Установка: `uv venv` + `uv pip install -e .` из каталога пакета — см. [packages/ai-inference-wizard/README.md](packages/ai-inference-wizard/README.md).
