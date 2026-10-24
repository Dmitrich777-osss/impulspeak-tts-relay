# impulspeak-tts-relay

Небольшой FastAPI-релей для синтеза речи (edge-tts), который использует бэкенд [ImpulSpeak](https://impulspeak.com). Нужен для обхода блокировки прямых обращений к Microsoft Edge TTS из региона сервера.

## Зачем отдельный сервис
Сам сайт ImpulSpeak развёрнут на Hetzner, и прямые запросы к edge-tts API с того региона блокируются. Этот релей развёрнут на Render.com и просто пересылает запрос синтеза речи дальше, возвращая готовый звук.

## Стек
- FastAPI
- edge-tts (>=7.3.1 — более старые версии ловят 403 от Microsoft)

## Запуск локально
```bash
pip install -r requirements.txt
uvicorn main:app --reload
```

## Переменные окружения
- `RELAY_SECRET` — секретный ключ; запросы без верного заголовка `x-api-key` отклоняются.

## Деплой
Render.com, автодеплой из ветки `main`.
