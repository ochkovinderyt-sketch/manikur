# 💅 Telegram-бот для мастера маникюра

## Установка и запуск

```bash
pip install python-telegram-bot==20.7 aiosqlite apscheduler
python bot.py
```

## Настройка (в начале bot.py)

| Параметр | Что изменить |
|---|---|
| `BOT_TOKEN` | Токен из @BotFather |
| `ADMIN_ID` | Ваш Telegram ID (узнать у @userinfobot) |
| `STUDIO_NAME` | Название студии |
| `STUDIO_ADDRESS` | Адрес |
| `STUDIO_MAP_URL` | Ссылка на карту |
| `WORK_HOURS` | Рабочие слоты (шаг 2 ч) |
| `PRICE_LIST` | Услуги и цены |
| `PORTFOLIO` | Список file_id фото (получить у @getidsbot) |

## Команды

- `/start` — приветствие и главное меню  
- `/menu` — главное меню  
- `/admin` — панель администратора  

## Ответ на тикет

Клиент пишет сообщение → вам приходит тикет с его ID.  
Сделайте **reply** на этот тикет — ответ автоматически придёт клиенту.

## База данных

Создаётся автоматически как `manicure.db` рядом с bot.py.
