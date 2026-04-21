# Примеры конфигов для деплоя

Каталог **входит в git** вместе с репозиторием: после `git pull` на сервере файлы уже на диске.

## Preset-ы vLLM (память)

Скопируйте в рабочий `AI_INFERENCE_WIZARD_CONFIG_ROOT`:

```bash
# INFUZ — корень клона (например /srv/ai/service/apps/infwiz)
cp -n sample-configs/presets/vllm/*.yaml "$AI_INFERENCE_WIZARD_CONFIG_ROOT/presets/vllm/"
```

Флаг `-n` не перезаписывает существующие файлы; без него — обновление при обновлении примеров из репозитория.

Структура соответствует визарду: `presets/<framework>/*.yaml`.
