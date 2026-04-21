# ai-inference-wizard

Библиотека загрузки и валидации YAML-артефактов (framework schema, preset, profile, imported_profile) и **CLI**: предпросмотр, dry-run (фаза 3), **создание и редактирование профилей** без ручного YAML (фаза 4), **импорт вставленной команды** в `imported_profile` (фаза 5), **генерация systemd unit и EnvironmentFile** и управление сервисами (фаза 6, Linux), **полировка UX** (фаза 7): карточка профиля, проверки окружения (порт / GPU / `nvcc`) перед установкой unit с запуском, подсказка по `tensor_parallel_size`, админ-режим для переноса полей между `basic_fields` / `advanced_fields`.

## Дерево конфигов

Корень задаётся переменной окружения **`AI_INFERENCE_WIZARD_CONFIG_ROOT`** или опцией **`--config-root`**. Если не задано — используется **`./configs`** относительно текущего каталога процесса.

Для путей установки systemd (по умолчанию `/etc/ai-inference` и `/etc/systemd/system`): **`AI_INFERENCE_WIZARD_AI_ETC`**, **`AI_INFERENCE_WIZARD_SYSTEMD_DIR`**.

Для показа в меню расширенного пункта «управление схемой» (после списка preset-ов): **`AI_INFERENCE_WIZARD_ADMIN=1`**. Подробности проверок и границ админ-режима — ADR 004 в полной документации проекта (при deploy из git-only репозитория см. вики/заметки у разработчика).

**Локаль UTF-8:** для интерактивного меню по SSH на Linux задайте в сессии служебного пользователя **`LANG=C.UTF-8`** и **`LC_ALL=C.UTF-8`** (см. раздел «Локаль UTF-8» в `notes/deploy-wizard-server.md` в корне репозитория). CLI подстраховывает сессию `C`/`POSIX` внутри процесса; сгенерированные systemd unit задают UTF-8 в `[Service]`.

Ожидаемая структура каталогов:

```text
<config_root>/
  frameworks/
    vllm.yaml
    sglang.yaml
  presets/
    vllm/*.yaml
    sglang/*.yaml
  profiles/
    vllm/*.yaml
    sglang/*.yaml
```

## CLI

После `uv sync` доступна команда **`ai-inference-wizard`**:

```bash
# Справка
uv run ai-inference-wizard --help

# Предпросмотр команды и env для профиля или imported_profile (stem файла без .yaml)
uv run ai-inference-wizard preview vllm my-profile --config-root /path/to/configs

# То же (синоним)
uv run ai-inference-wizard dry-run vllm my-profile --config-root /path/to/configs

# Интерактивное меню: карточка профиля, проверки, создание, редактирование, импорт, preset-ы, systemd
uv run ai-inference-wizard
# или явно:
uv run ai-inference-wizard menu

# Админ: перенос полей между basic/advanced в frameworks/<fw>.yaml (резервная копия .bak)
uv run ai-inference-wizard admin schema --config-root /path/to/configs
uv run ai-inference-wizard admin schema -f vllm --config-root /path/to/configs

# Создание профиля (с нуля / из preset / копия / импорт из команды) — интерактивно
uv run ai-inference-wizard create --config-root /path/to/configs

# Импорт вставленной строки запуска в imported_profile — интерактивно
uv run ai-inference-wizard import-cmd --config-root /path/to/configs

# Редактирование существующего профиля — интерактивно
uv run ai-inference-wizard edit --config-root /path/to/configs

# Фаза 6 — systemd (Linux): сгенерировать unit и .env (в stdout или в каталог)
uv run ai-inference-wizard systemd render vllm my-profile --config-root /path/to/configs
uv run ai-inference-wizard systemd render vllm my-profile --config-root /path/to/configs --output-dir ./out/systemd

# Записать в /etc (нужен sudo; имя unit — runtime.systemd_unit_name или --unit-name)
uv run ai-inference-wizard systemd install vllm my-profile --config-root /path/to/configs --enable --now
```

Реального запуска бинарников vLLM/SGLang по умолчанию нет: `preview` / `dry-run` только печатают команду; `create` / `edit` / `import-cmd` сохраняют YAML. Команда **`systemd install`** вызывает `systemctl` и требует соответствующих прав; на не-Linux используйте **`systemd render`** и перенос файлов вручную или через оркестратор.

В интерактивном меню: **работа с профилем** (карточка, предпросмотр команды, preflight, правка, установка unit), **управление шаблонами** (список preset-ов; при `AI_INFERENCE_WIZARD_ADMIN=1` — переход к админ-схеме), **установка systemd unit** и **состояние сервисов** (статус, журнал, start/stop/restart для unit-ов из `runtime.systemd_unit_name`). Перед записью в `/etc` с `start` выполняется **preflight**; при замечаниях запрашивается подтверждение.

Примеры preset-ов «память» для vLLM лежат в **корне репозитория**: `sample-configs/presets/vllm/` (`memory-economy.yaml`, `memory-balanced.yaml`) — каталог в git; на сервере после `git pull` скопируйте в `<config_root>/presets/vllm/` (см. `sample-configs/README.md`).

Для импорта в каталоге `frameworks/` должны быть **оба** файла схемы: `vllm.yaml` и `sglang.yaml` (нужны для автоопределения и разбора).

## Установка через uv

Разработка и выкладка на сервер используют **[uv](https://docs.astral.sh/uv/)** одинаково: зависимости задаются в `pyproject.toml`, воспроизводимость — через lock-файл.

Из корня пакета:

```bash
uv sync
```

Установка только runtime-зависимостей (без dev):

```bash
uv sync --no-dev
```

Запуск тестов (не требуют GPU, драйверов NVIDIA и доступа к `/srv/ai`):

```bash
uv run pytest
```

Проверка конкретного файла из Python:

```python
from pathlib import Path
from ai_inference_wizard import load_yaml_file, validate_document

data = load_yaml_file(Path("profile.yaml"))
result = validate_document(data)
assert result.ok, result.errors
```

Сборка команды и env по схеме фреймворка и `values` профиля (без запуска процессов):

```python
from pathlib import Path
from ai_inference_wizard import load_yaml_file
from ai_inference_wizard.models import FrameworkSchemaDocument
from ai_inference_wizard import build_launch_spec, format_preview_text

schema = FrameworkSchemaDocument.model_validate(load_yaml_file(Path("frameworks/vllm.yaml")))
profile = load_yaml_file(Path("profiles/vllm/my.yaml"))
spec = build_launch_spec(schema, profile["values"])
print(format_preview_text(spec))
```

## Тестирование без «боевой» среды

Тесты — **валидация YAML** и **сборка строки запуска** (golden): не вызываются бинарники vLLM/SGLang, не проверяется наличие GPU. Их можно гонять на ноутбуке без NVIDIA и в CI без CUDA.

Интеграция с **systemd** в тестах: `pytest.mark.integration` (например `systemctl --version` на Linux); по умолчанию прогон не требует root и не пишет в `/etc`.

Тесты с реальным железом или демонами (если появятся позже) помечайте маркером `@pytest.mark.gpu` или `@pytest.mark.integration` и исключайте при необходимости:

```bash
uv run pytest -m "not gpu and not integration"
```

## Контракты артефактов

Канонические JSON Schema и `manifest-v1.yaml` могут храниться в отдельном репозитории с документацией проекта; в минимальный git-only клон для сервера они не входят.
