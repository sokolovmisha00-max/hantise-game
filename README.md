# Зачарованные — Streamlit-версия

Одностраничная игра «Зачарованные», упакованная в Streamlit для деплоя на
[Streamlit Community Cloud](https://share.streamlit.io).

## Структура

```
hantise-game/
  app.py           # Streamlit-обёртка
  index.html       # сама игра
  requirements.txt # зависимости для Streamlit Cloud
```

## Локальный запуск

Из папки `hantise-game`:

```bash
python -m streamlit run app.py
```

Чтобы открыть игру с телефона в той же Wi-Fi-сети:

```bash
python -m streamlit run app.py --server.address 0.0.0.0 --server.port 8501
```

Адрес на телефоне: `http://<IP-компьютера>:8501`.

## Деплой на Streamlit Community Cloud

[![Deploy to Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://share.streamlit.io/deploy?repository=sokolovmisha00-max/hantise-game&branch=main&mainModule=app.py&subdomain=hantise-game)

Ссылка выше открывает форму деплоя с уже заполненными полями. Останется
войти через GitHub и нажать **Deploy**.

Либо вручную:

1. Запушьте эту папку в GitHub-репозиторий (файлы `app.py`, `index.html` и
   `requirements.txt` должны лежать в корне репозитория).
2. Откройте <https://share.streamlit.io> и нажмите **Create app**.
3. Укажите:
   - **Repository** — ваш репозиторий с игрой;
   - **Branch** — `main`;
   - **Main file path** — `app.py`;
   - **App URL** — желаемое имя, например `hantise-game`.
4. Нажмите **Deploy**.

Через 1–2 минуты приложение будет доступно по адресу вида
`https://hantise-game.streamlit.app`.

## QR-коды на Cloud

`app.py` берёт адрес у родительской страницы Streamlit, поэтому QR-коды
автоматически ведут на публичный адрес приложения:

```
https://hantise-game.streamlit.app/?room=...&player=...&role=...&card=...
```

Менять код при переезде на Cloud не нужно.

## Ограничение синхронизации

Состояние комнаты хранится в `localStorage` браузера. У каждого телефона свой
`localStorage`, поэтому таймер, события и статусы не синхронизируются между
устройствами. Игрок видит свою роль и задание, а ведущий объявляет события
вслух и вручную отмечает статусы. Для полноценной синхронизации состояние
нужно переносить на сервер (Python + общее хранилище).
