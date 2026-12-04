# Отчёт: Реализация Part 2 «Письма» (Spec 4)

**Автор:** Анисим  
**Дата:** 2026-12-04  
**Репозиторий:** https://github.com/familydtaa-boop/zkh1.git  
**Ветка для следующей работы:** `spek4/pusma`

---

## Что реализовано

### Часть 2 спеки 4 — «Письма» (владелец: Анисим)

Полностью реализован функционал писем согласно [спеке 4-разделение](docs/specs/04-razdelenie.md):

### 1. Core модуль (`core/domovoy/real/letters.py`)

| Функция | Описание |
|---------|----------|
| `load_municipalities()` | Загрузка 22 муниципалитетов Калининградской области из JSON |
| `parse_reply(subject, body)` | Разбор ответа: приоритет `solved` > `not_solved` > `accepted`, поиск метки `[Домовой #ID mun\|uk]` |
| `compose_letter_task_created(task)` | Формирование письма муниципалитету при создании заявки, тема: `[Домовой #task_id mun] Обращение жителя` |
| `compose_letter_reply(task, reply)` | Уведомление заявителя после ответа (в зависимости от типа: solved/accepted/not_solved) |
| `on_task_created(con, task)` | Хук: создаёт запись в `t_letters` при создании заявки (вызывается из `api/real_tasks.py`) |
| `letters_to_for_demo()` | Email для демо-режима (`inspektor1@anisim-site.ru`) |
| `seed_demo_letters()` | Генерация демо-писем по фиксированному правилу от `appeal_id % 100` |

### 2. Справочник муниципалитетов (`core/domovoy/real/municipalities.json`)

22 муниципалитета с кодами, названиями и email (пока — демонстрационные `mun_*@anisim-site.ru`):
- 11 городов: Калининград, Советск, Черняховск, Балтийск, Гвардейск, Гусев, Зеленоградск, Краснознаменск, Мамоново, Неман, Озёрск, Пионерский, Полесск, Правдинск, Светлогорск, Светлый
- 6 районов: Багратионовский, Гурьевский, Гвардейский, Зеленоградский, Краснознаменский, Неманский

### 3. API маршруты (`api/real_letters.py`)

| Маршрут | Метод | Роли | Описание |
|---------|-------|------|----------|
| `/api/real/tasks/letters/reply` | POST | admin, administrator, worker | Отметить ответ на письмо (вызывает `apply_reply` из tasks.py) |
| `/api/real/tasks/my/letters` | GET | worker | Вкладка «Письма» инспектора: свои заявки с перепиской |
| `/api/real/tasks/review/letters` | GET | admin, administrator | Вкладка «Письма» администратора: все заявки на рассмотрении |

### 4. Интеграция с tasks (`api/real_tasks.py`)

- Добавлена переменная `letters_to()` для получения email получателя
- Хук `on_created(con, task)` вызывает `letters.on_task_created()` при создании заявки
- В `seed_demo()` передаётся `letters_to()` для генерации писем
- Экспорт `send_email` через `ctx` для будущей интеграции с SMTP

### 5. Frontend — вкладка «Письма» (`web/src/pages/tasks/Letters.tsx`)

React-компонент с таблицей:
- № заявки
- Кому (Муниципалитет / УК)
- Статус ответа (Решено / Принято / Не решено / Нет ответа)
- Дата ответа
- Источник (ручное / agent)
- Адрес
- Тема (group_code)

Интегрирован в `TasksPage.tsx` в `INSPECTOR_TABS`.

### 6. Документация (`README.md`)

Добавлено описание API маршрутов части 2, обновлена структура проекта.

---

## Демо-данные (фиксированное правило)

При генерации демо-базы (`seed_demo`):
- `h = (appeal_id * 2654435761) % 100`
- Если `h < 30` и ответ пришёл до `today`:
  - `h < 12` → `solved` (решено)
  - `h < 22` → `accepted` (принято)
  - иначе → `not_solved` (не решено)
- Если срок ответа прошёл (`answer_until < today`) → заявка переходит инспектору (`promote`)

---

## Как запустить и проверить

```bash
cd "/Users/anisim/Desktop/umnoe-zhkh-main 2"

# 1. Копируем демо-базу в real (сервер ищет именно её)
mkdir -p data/real
cp data/demo/domovoy.db data/real/domovoy.db

# 2. Запускаем с демо-режимом
DOMOVOY_DEMO=1 uv run uvicorn api.app:app_factory --factory --host 127.0.0.1 --port 8000 --log-level warning &

# 3. Открываем http://127.0.0.1:8000
# Логин: inspektor1@anisim-site.ru (до inspektor6)
# Пароль: worker123
# Вкладка: «Письма» (URL /tasks/letters)
```

---

## Git

Основные изменения запушены в:
- **Remote:** https://github.com/familydtaa-boop/zkh1.git
- **Branch:** `main`
- **Commit:** "Part 2: Письма (Spec 4) — letters module, API routes, frontend"

---

## Следующие части (не реализованы)

| Часть | Владелец | Ветка по спеке | Статус |
|-------|----------|----------------|--------|
| 3. «Не по теме» | Серго | `spek4/ne-po-teme` | ⏳ Готово к реализации |
| 4. «Нагрузка» | Миша | `spek4/nagruzka` | ⏳ Готово к реализации |

Файлы-заглушки уже есть:
- `core/domovoy/real/redirect.py` + `api/real_redirect.py` + `web/src/pages/tasks/OutOfScope.tsx`
- `core/domovoy/real/load.py` + `api/real_load.py` + `web/src/pages/tasks/Load.tsx`

---

## Изменённые/созданные файлы

### Новые файлы:
1. `core/domovoy/real/letters.py` — основной модуль
2. `core/domovoy/real/municipalities.json` — справочник
3. `api/real_letters.py` — API маршруты
4. `web/src/pages/tasks/Letters.tsx` — React вкладка
5. `anisim.md` — этот отчёт

### Изменённые файлы:
1. `api/real_tasks.py` — интеграция letters, hook on_created
2. `web/src/pages/tasks/TasksPage.tsx` — добавлена вкладка Letters в INSPECTOR_TABS
3. `core/domovoy/real/tasks.py` — добавлен экспорт `T = __import__(__name__)` для import в letters.py
4. `README.md` — документация API части 2

---

## Известные ограничения

- Письма в демо не отправляются реально (лог в консоль через `print`), интеграция с SMTP — через `ctx.send_email` в `api/real_tasks.py`
- Чтение почтового ящика агентом — следующий этап (по спеке)
- Нужно добавить `requires-python` в `pyproject.toml` для устранения warning'а uv