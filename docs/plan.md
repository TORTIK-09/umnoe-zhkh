# «Домовой» Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Веб-панель, которая по синтетическим обращениям жителей ранжирует дома по риску системной проблемы, объясняет риск и доказуемо опережает простой подсчёт жалоб.

**Architecture:** Конвейер `sim → ingest → nlp → incidents → features → rank → eval` на pandas/numpy, результат складывается в SQLite; FastAPI отдаёт готовые снимки «на дату T»; React-панель только читает API. Всё, что влияет на метрики, считается причинно (только данные ≤ T).

**Tech Stack:** Python 3.12 (uv), numpy, pandas, scipy, scikit-learn, pymorphy3, rapidfuzz, FastAPI, uvicorn, SQLAlchemy Core + SQLite, pytest; React 18 + TypeScript + Vite.

**Spec:** `docs/design.md`

## Global Constraints

- Никаких LLM/нейросетей и сетевых вызовов во время работы.
- Git не используется: шагов commit нет.
- Срок — показ 2026-11-23, вживую. Вырезано: загрузчик CSV, отдельные экраны «Сети» и «Управляющие компании» (остаются блоками в карточке дома и на «Приоритетах»).
- Весь интерфейс и все тексты — на русском; данные вымышленные (город «Новоречинск»).
- `domovoy.sim` пишет входные файлы в `data/<name>/input/` и правду в `data/<name>/truth/`. Импортировать `domovoy.sim` и читать `truth/` может только `domovoy.eval` (проверяется тестом).
- Обращение учитывается с `registered_at`. Любая функция с параметром `as_of` не смотрит на строки позже него.
- Обучаемые части: классификатор — раз в квартал, норма/предвестники/веса — раз в месяц, строго на данных до начала периода. (Уточнение к спецификации: классификатор квартально, а не ежемесячно — ради времени пересчёта.)
- Полный пересчёт демо-города (1 500 домов, 540 дней) — не дольше 10 минут на ноутбуке.
- Имена тем (коды): `heating, hot_water, cold_water, sewer, roof, elevator, electric, gas, entrance, yard, facade, pests, neighbors, billing, other`. Не относятся к инспекции: `neighbors, billing, other`.
- Имена признаков риска: `excess, breadth, recurrence, reopen, duration, trend, severity, escalation, precursor` — каждый в диапазоне 0..1.
- Статусы пары по вероятности p: `<0.20` норма, `<0.45` наблюдение, `<0.70` риск, иначе системная. K = 20.
- Зёрна: настройка `1, 2`; отчёт `11, 12, 13`; демо-база — зерно `11`.

## Review Focus

1. Обращение без распознанного адреса или с адресом несуществующего дома — не падает, попадает в очередь неуверенных, в риск не идёт. (Task 4)
2. Пустой/очень короткий/целиком из мусора текст («!!!», «аааа», одна ссылка) — тема `other`, уверенность низкая, конвейер не падает. (Task 5)
3. Запрос API с датой вне диапазона, несуществующим домом, пустыми фильтрами — 4xx или пустой список, не 500; интерфейс показывает пустое состояние. (Task 10, 11)
4. Дом без единого обращения за всё время — есть в рейтинге с риском 0 и открывается его карточка. (Task 7, 10)
5. Отметка проверки и исправление темы, сделанные вживую на показе, переживают перезапуск API и не ломают повторный `refit`. (Task 8, 10)

## File Structure

```
pyproject.toml            зависимости, pytest pythonpath = ["core", "."]
run.ps1                   build | api | web | all
core/domovoy/
  config.py               все окна, пороги, стартовые веса — один файл
  topics.py               коды тем, русские названия, подтемы, чек-листы
  sim/city.py             город, дома, УК, сети, погода
  sim/world.py            дефекты, сценарии-ловушки, инциденты и «сырые» обращения
  sim/phrases.py          банк формулировок (в т.ч. отложенные)
  sim/text.py             сборка текста, стили, шум
  sim/channels.py         запись 5 каналов + справочники + truth
  sim/cli.py              python -m domovoy.sim.cli
  ingest/address.py       разбор и сопоставление адресов
  ingest/load.py          каналы → единая таблица, заявители, голоса
  nlp/normalize.py        очистка, леммы
  nlp/lexicon.py          словарь тем и подтем
  nlp/facts.py            срок, место, повторность, опасность, эскалация
  nlp/classify.py         TF-IDF + LR, обучение вперёд по кварталам
  nlp/novelty.py          поиск новых тем
  incidents/link.py       обращения → инциденты, возвраты
  scope/level.py          квартира/подъезд/дом/сеть; рейтинг УК
  signals/features.py     ежедневные признаки пары «дом × тема»
  signals/precursors.py   цепочки А → Б
  rank/score.py           вероятность пары, риск дома, статусы
  rank/explain.py         причины, чек-лист, план проверок
  learn/weights.py        дообучение весов с притяжением к стартовым
  eval/baselines.py       топ по числу жалоб, порог
  eval/inspector.py       виртуальный инспектор
  eval/metrics.py         точность, полнота, задержка, опережение
  eval/traps.py           таблица ловушек
  eval/report.py          сбор отчёта по зёрнам → proof.json
  store.py                запись/чтение SQLite
  pipeline.py             build(data_dir) — весь конвейер
api/app.py                FastAPI
web/                      React-панель
tests/                    pytest, маленький город (120 домов, 240 дней)
```

## API-контракт (общий для Task 10 и Task 11)

Все GET принимают `date=YYYY-MM-DD` (по умолчанию — последний день). Ошибки — `{"detail": "..."}`.

| Метод | Ответ |
|---|---|
| `GET /api/meta` | `{city, date_min, date_max, houses, appeals, k, districts:[str], uks:[{uk_id,name}], topics:[{code,name,inspectable}], features:[{code,label}]}` |
| `GET /api/ranking?date&district&uk_id&topic&status&mode=learned&limit=50&offset=0` | `{date, total, items:[RankItem]}` |
| `GET /api/plan?date&visits=20` | `{date, visits, groups:[{district, items:[RankItem]}]}` |
| `GET /api/map/static` | `{width, height, districts:[{name,x,y,w,h}], streets:[{name,x1,y1,x2,y2}], houses:[{house_id,x,y,w,h,address}]}` |
| `GET /api/map?date` | `{date, houses:[{house_id,risk,status,scope}], networks:[NetIncident]}` |
| `GET /api/houses/{id}?date` | `HouseCard` |
| `GET /api/houses/{id}/appeals?date&topic&limit=100` | `[Appeal]` |
| `GET /api/appeals?date&channel&topic&uncertain&limit=50&offset=0` | `{total, items:[Appeal]}` |
| `POST /api/appeals/{id}/correct` `{topic}` | `{ok:true}` |
| `GET /api/topics/new?date` | `[{cluster_id, size, growth30, first_seen, terms:[str], examples:[str], districts:[str], name}]` |
| `POST /api/topics/new/{cluster_id}/name` `{name}` | `{ok:true}` |
| `POST /api/houses/{id}/inspection` `{date, result, note}` (`result`: `confirmed/partial/rejected`) | `{ok:true}` |
| `GET /api/learn/weights?date` | `{month, items:[{feature,label,start,current}], n_marks}` |
| `POST /api/learn/refit` | `{n_marks, items:[{feature,label,before,after}]}` |
| `GET /api/uks?date` | `[{uk_id,name,houses,ratio,prob_worse,reopen_share,median_close_days,flag}]` |
| `GET /api/networks?date` | `[NetIncident]` |
| `GET /api/proof` | `ProofReport` |

```
RankItem   = {rank, house_id, address, district, uk_name, risk, delta7, status, scope,
              top_topic, top_topic_name, reason, spark:[number x30], baseline_rank, inspected}
NetIncident= {net_id, kind, node_id, topic, topic_name, started, last, houses:[house_id], appeals}
Appeal     = {appeal_id, registered_at, channel, text, raw_address, house_id, address, addr_confidence,
              topics:[{topic,name,conf}], terms:[{term,topic}], facts:{duration_days,place,repeat,danger,
              vulnerable,escalation,blames_uk}, incident_id, duplicate_of, relevant}
HouseCard  = {house_id, address, district, passport:{year,series,floors,entrances,apartments,roof,
              elevator,gas,heat_node,water_section}, uk:{uk_id,name,ratio,flag}, risk, status, scope,
              rank, inspected, reasons:[str], checklist:[str],
              pairs:[{topic,topic_name,p,status,scope,contributions:[{feature,label,value,text,contribution}]}],
              incidents:[{incident_id,topic,topic_name,started,last,appeals,voices,apartments,
                          entrances:[int],scope,reopened,closed_at}],
              history:[{date,risk,baseline_count}], precursors:[{from_name,to_name,lift,text}],
              first_flagged:{domovoy,baseline_top,baseline_threshold},
              inspections:[{date,result,note,source}]}
ProofReport= {seeds:[int], k, metrics:{domovoy,baseline_top,baseline_threshold:
              {p10,p20,p50,recall,median_delay_days}},
              lead:{median_days, histogram:[{bucket,count}], baseline_never:int, compared:int},
              traps:[{id,step,name,description,passed,detail}],
              text:{f1_all,f1_heldout,address_match,dedup_precision,incident_purity},
              learning_curve:[{month,fixed_p20,learned_p20}],
              timeline:[{date,domovoy_p20,baseline_p20}]}
```

---

### Task 1: Каркас и город

**Files:** Create `pyproject.toml`, `core/domovoy/__init__.py`, `core/domovoy/config.py`, `core/domovoy/topics.py`, `core/domovoy/sim/city.py`; Test `tests/test_city.py`

**Interfaces — Produces:**
- `config.SimConfig(seed:int, n_houses:int=1500, days:int=540, start:date=date(2025,5,1))`
- `city.build_city(cfg) -> City` с полями-таблицами `houses, uks, heat_nodes, water_sections, streets, districts, weather, street_aliases` (pandas).
- `houses`: `house_id, district, street, number, korpus, address, x, y, w, h, year, series, floors, entrances, apartments, roof, elevator, gas, uk_id, heat_node, water_section`.
- `uks`: `uk_id, name, quality` (0.2..0.95; `quality` во входные файлы не пишется). `weather`: `date, temp, precip`.
- `topics.TOPICS: dict[code, Topic(name, inspectable, subtopics, checklist)]`.

- [ ] Тесты: детерминизм по зерну; `len(houses)==n_houses`; уникальность `address`; у каждого теплового пункта 4–10 домов; `apartments == entrances*floors*4`; зимой средняя `temp` < 0, летом > 10; ровно 15 тем, из них 3 неинспектируемые.
- [ ] Реализовать; `uv sync`; `uv run pytest tests/test_city.py` — PASS.

### Task 2: Мир — дефекты, ловушки, сырые события

**Files:** Create `core/domovoy/sim/world.py`; Test `tests/test_world.py`

**Interfaces — Produces:** `world.simulate(city, cfg) -> World` с таблицами:
- `defects`: `defect_id, house_id, kind, level(house|entrance), onset, fixed_at|None, stages:[(topic, from_day)]`.
- `events` (скрытые инциденты): `event_id, house_id, topic, subtopic, start, source(defect|background|outage|network|warranty|serial|new_topic), defect_id|None, net_id|None, fixed_properly:bool, closed_at|None`.
- `raw_appeals`: `raw_id, event_id|None, person_id, house_id, apartment, entrance, topic, subtopic, extra_topic|None, registered_at, event_date, channel, kind(problem|thanks|question|neighbors|collective|duplicate), duplicate_of|None, closed_at|None`.
- `people`: `person_id, house_id, apartment, fio, phone, email, handle, style, verbosity`.
- `scenarios`: `scenario_id, step(1..8), kind, house_id|None, node_id|None, start, end, params` — по одному и более экземпляру каждого вида из лестницы спецификации (5.1).

Правила мира (решения): дефекты у ~6 % домов, виды `roof_chain, heating_riser, sewer_basement, elevator_wear, wiring, water_pressure, structural`; тихий дефект — 1–2 обращения на событие с интервалом 10–25 дней и ускорением; плохая УК (`quality<0.4`) закрывает формально с вероятностью 0.7, событие возвращается через 5–15 дней; массовая авария — 20–60 обращений за 1–2 дня в доме без дефекта; сетевая авария — все дома узла, 3–15 обращений каждый, 10–15 аварий за зиму; серийный жалобщик — 25–50 обращений одного человека; сезонный всплеск — первые 10 дней отопительного сезона; новая тема — «умные домофоны» в двух районах с 12-го месяца (во входных данных тема `entrance` не подходит: отдельная лексика); смена УК и ремонт (`fixed_at`) — минимум по 3 дома.

- [ ] Тесты: есть экземпляры всех `kind` сценариев; у дома с массовой аварией нет дефекта; у серийного жалобщика ≥25 обращений одного `person_id`; у сетевой аварии затронуты ≥4 дома одного узла в окне 2 дня; после `fixed_at` у дефекта нет событий; 60–100 тыс. обращений при настройках по умолчанию (проверяется на пропорции в малом городе); детерминизм.
- [ ] Реализовать; pytest — PASS.

### Task 3: Тексты, каналы, правда

**Files:** Create `sim/phrases.py`, `sim/text.py`, `sim/channels.py`, `sim/cli.py`; Test `tests/test_sim_text.py`

**Interfaces — Produces:**
- `text.render(raw_row, person, house, rng) -> RenderedText(text, address_text, heldout:bool)` — сборка из частей (обращение, описание, место, срок, эмоция, требование), стили, шум (опечатки, капс, сокращения, варианты адреса, старое название улицы, адрес без дома).
- `channels.write_dataset(city, world, cfg, out_dir) -> None` пишет:
  - `input/portal.csv` `id,created_at,category,address,apartment,fio,phone,email,text,status,closed_at` (`category` выбрана жителем, неверна в ~25 %);
  - `input/dispatch.csv` `ticket,datetime(dd.mm.yyyy HH:MM),addr,kv,phone,note,state,closed`;
  - `input/email.jsonl` `message_id,date,from_name,from_email,subject,body` (адрес — внутри текста);
  - `input/social.jsonl` `post_id,ts(unix),handle,text`;
  - `input/uk_journal.csv` `uk_id,num,date,house_id,flat,uk_category,description,opened,closed,result`;
  - `input/houses.csv, uks.csv, networks.csv, weather.csv, street_aliases.csv`;
  - `truth/appeals.csv` `source_key(channel:id),raw_id,house_id,person_id,event_id,topic,subtopic,extra_topic,kind,heldout,duplicate_of`; `truth/defects.json, events.csv, scenarios.json`.
- CLI: `python -m domovoy.sim.cli --seed 11 --out data/demo [--houses N --days D]`.

Банк формулировок: на каждую подтему ≥8 обычных и ≥3 отложенных описаний, разговорных и канцелярских; отложенные используются только для обращений последних 25 % периода.

- [ ] Тесты: все 5 каналов непустые; в `input/` нет колонок `topic`, `event_id`, `quality`; доля обращений с опечатками 10–40 %; у ≥90 % обращений портала и диспетчерской в адресе есть номер дома; отложенные формулировки не встречаются в первых 75 % периода; у одной улицы есть обращения со старым названием.
- [ ] Реализовать; сгенерировать малый город в `data/test`; pytest — PASS.

### Task 4: Загрузка и сведение

**Files:** Create `ingest/address.py`, `ingest/load.py`; Test `tests/test_ingest.py`

**Interfaces — Produces:**
- `address.AddressResolver(houses, street_aliases)`; `.resolve(text:str) -> Resolved(house_id|None, apartment|None, confidence:float)`.
- `load.load_inputs(input_dir) -> Inputs(appeals, houses, uks, networks, weather)`; `appeals`: `appeal_id(int), source_key, channel, registered_at, event_date, text, raw_address, house_id|None, addr_confidence, apartment|None, entrance|None, person_key, voice_id, duplicate_of|None, closed_at|None, source_category|None`.
- Правило голоса: один `person_key`, один дом, ≤3 дней и сходство текста по символьным n-граммам ≥0.5 → общий `voice_id`.

- [ ] Тесты: `"ул. Ленина д.5 к.2"`, `"Ленина 5/2"`, `"Ленина, пятый дом, 2 корпус"`, `"ленена 5к2"` → один дом; старое название улицы → тот же дом; строка без номера дома → `house_id is None`, `confidence < 0.5`; несуществующий дом → `None`; пустая строка не падает; на `data/test` доля верно сопоставленных адресов ≥0.95 (сверка с `truth` — только в тесте через `eval`).
- [ ] Реализовать; pytest — PASS.

### Task 5: Понимание текста

**Files:** Create `nlp/normalize.py`, `nlp/lexicon.py`, `nlp/facts.py`, `nlp/classify.py`, `nlp/novelty.py`; Test `tests/test_nlp.py`

**Interfaces — Produces:**
- `normalize.lemmas(text) -> list[str]` (кэш по слову).
- `lexicon.match(lemmas) -> list[Hit(topic, subtopic, term, weight)]`.
- `facts.extract(text, lemmas) -> Facts(duration_days|None, place|None, repeat:bool, danger:bool, vulnerable:bool, escalation:bool, blames_uk:bool)`.
- `classify.understand(appeals, period_months=3) -> DataFrame` добавляет: `topics:list[(topic, conf)]` (до 2), `topic`(главная), `subtopic`, `conf`, `terms:list[(term, topic)]`, поля фактов, `relevant:bool`, `uncertain:bool`. Первый квартал — только словарь; далее модель, обученная на данных до начала квартала (метки: словарь при уверенном совпадении + `source_category` портала).
- `novelty.discover(appeals, as_of) -> list[Cluster(cluster_id, appeal_ids, terms, first_seen)]` — группировка неуверенных обращений (TF-IDF → SVD → агломеративная), группа ≥15 обращений.

Словарь пишется независимо от `sim/phrases.py` (не импортирует его).

- [ ] Тесты: «третий день нет отопления, в квартире ребёнок» → `heating`, `duration_days==3`, `vulnerable`; «пахнет газом в подъезде» → `gas`, `danger`; «течёт крыша и не работает лифт» → две темы; «соседи сверху сверлят ночью» → `relevant False`; «уже в третий раз пишу, буду жаловаться в прокуратуру» → `repeat`, `escalation`; «оТОПЛЕНИЯ нееет!!!» → `heating`; `""`, `"!!!"`, `"http://x"` → `other`, `uncertain`, без исключения; на `data/test` macro-F1 ≥0.85 в целом и ≥0.70 на отложенных; группа «умные домофоны» найдена и содержит ≥60 % таких обращений.
- [ ] Реализовать; pytest — PASS.

### Task 6: Инциденты и уровень причины

**Files:** Create `incidents/link.py`, `scope/level.py`; Test `tests/test_incidents.py`

**Interfaces — Produces:**
- `link.link(appeals) -> (appeals с incident_id, incidents)`; последовательная по времени склейка «дом + тема + окно» (окна по темам — в `config.INCIDENT_WINDOW_DAYS`). `incidents`: `incident_id, house_id, topic, started, last, closed_at|None, reopened_from|None`. Возврат: новый инцидент той же пары в течение 21 дня после `closed_at` предыдущего.
- `level.incident_stats(appeals, incidents, as_of) -> DataFrame` `incident_id, appeals, voices, apartments, entrances, scope_local(apartment|entrance|house)`.
- `level.network_incidents(incidents, networks, as_of) -> DataFrame` `net_id, kind(heat|water), node_id, topic, started, last, house_ids, appeals`; правило: ≥3 дома узла (или ≥40 %) начали инцидент по сетевой теме (`heating, hot_water, cold_water`) в окне 2 дня.
- `level.uk_stats(pair_obs_exp, houses, as_of) -> DataFrame` `uk_id, ratio, prob_worse, flag`.

- [ ] Тесты: 30 обращений одного дома за вечер → 1 инцидент; два обращения с разрывом больше окна → 2 инцидента; закрыт и повтор через 7 дней → `reopened_from` заполнен; все обращения из одной квартиры → `scope_local=='apartment'`; 5 домов одного узла за сутки → один сетевой инцидент, а на `as_of` до второго дома его ещё нет.
- [ ] Реализовать; pytest — PASS.

### Task 7: Признаки и предвестники

**Files:** Create `signals/features.py`, `signals/precursors.py`; Test `tests/test_features.py`

**Interfaces — Produces:**
- `features.daily_features(appeals, incidents, inputs, days) -> Iterator[(date, DataFrame)]`; строка: `house_id, topic, scope, excess, breadth, recurrence, reopen, duration, trend, severity, escalation, precursor` + сырые числа для текста (`n_inc90, expected90, n_reopen, apartments90, entrances90, open_days, n_inc365`). Пары без инцидентов за 365 дней не выдаются.
- Норма: частота инцидентов темы на квартиру за те же 90 дней по страте возраста дома по всему городу; сглаживание гамма-пуассоном; `excess = P(частота дома > 2 × нормы)`. Сетевые и квартирные инциденты в наблюдаемое число идут с весами `config.SCOPE_WEIGHT = {network: 0.15, apartment: 0.25, entrance: 1.0, house: 1.0}`; обращения одного `voice_id` считаются один раз, один `person_key` даёт не больше 1 инцидента в 30 дней на тему.
- `precursors.mine(incidents, as_of) -> DataFrame(a, b, lift, support, median_lag)` — пары с `lift ≥ 2`, `support ≥ 15`, окно 60 дней.

- [ ] Тесты: большой и малый дом с одинаковой долей жалующихся квартир → близкий `excess` (разница <0.15); массовая авария → `recurrence` низкий; серийный жалобщик → `breadth < 0.05` и `excess < 0.5`; в неделю пуска отопления `excess` по `heating` у дома без дефекта < 0.5; дом с 4 инцидентами за 60 дней при норме <1 → `excess > 0.9`; дом без обращений не падает и не выдаёт пар; `mine` на `data/test` находит `roof → electric` или `roof → facade`; значение на дату T не меняется, если дописать обращения после T.
- [ ] Реализовать; pytest — PASS.

### Task 8: Риск, объяснение, обучение весов

**Files:** Create `rank/score.py`, `rank/explain.py`, `learn/weights.py`; Test `tests/test_rank.py`

**Interfaces — Produces:**
- `score.pair_prob(features_df, weights:dict) -> Series`; `score.house_risk(pairs_df) -> DataFrame(house_id, risk(0..100), status, top_topic, scope, rank)`; риск дома `100 × (1 − ∏(1 − p))` по инспектируемым темам; все дома города присутствуют (без пар — риск 0).
- `explain.contributions(row, weights) -> list[(feature, label, value, text, contribution)]`; `explain.reasons(row, ...) -> list[str]` (3 строки с числами); `explain.plan(ranking, visits) -> groups`.
- `weights.fit(marks_df, start:dict, lam=config.LEARN_LAMBDA) -> dict` — логистическая регрессия с штрафом `lam × ‖w − w_start‖²`; при <10 отметках возвращает `start`.
- `config.START_WEIGHTS`, `config.BIAS`.

- [ ] Тесты: сумма вкладов + смещение = логит вероятности; причины содержат числа из строки; 5 отметок → веса не изменились; 200 отметок, где решает только `reopen` → вес `reopen` вырос, остальные сдвинулись меньше; дом без пар → риск 0, статус «норма»; `plan(visits=20)` возвращает ровно 20 домов.
- [ ] Реализовать; pytest — PASS.

### Task 9: Доказательство

**Files:** Create `eval/baselines.py`, `eval/inspector.py`, `eval/metrics.py`, `eval/traps.py`, `eval/report.py`; Test `tests/test_eval.py`, `tests/test_boundaries.py`

**Interfaces — Produces:**
- `baselines.count30(appeals, days) -> DataFrame(date, house_id, count30, rank)`; порог — `config.BASELINE_THRESHOLD = 10`.
- `inspector.VirtualInspector(truth, visits_per_week=20, noise=0.05).marks(date, ranking) -> list[Mark(house_id, date, result)]`.
- `metrics.evaluate(risk_daily, baseline_daily, truth, k) -> dict` по определениям раздела 5.9 спецификации.
- `traps.check(run) -> list[Trap(id, step, name, description, passed, detail)]` — по строке на вид сценария.
- `report.build(seeds, out_path) -> ProofReport` (JSON по контракту).

- [ ] Тесты: `tests/test_boundaries.py` — ни один модуль вне `domovoy.eval` не импортирует `domovoy.sim` и не содержит строки `truth`; на игрушечных данных метрики совпадают с посчитанными вручную; дом, не замеченный базовым подходом, попадает в `baseline_never`, а не в медиану.
- [ ] Реализовать; pytest — PASS.

### Task 10: Хранилище, конвейер, API

**Files:** Create `store.py`, `pipeline.py`, `api/app.py`, `run.ps1`; Test `tests/test_api.py`

**Interfaces — Produces:**
- `pipeline.build(data_dir, with_inspector=True) -> None` → `data_dir/domovoy.db` + `data_dir/proof.json`; печатает длительность этапов. Два режима ранжирования: `fixed` (стартовые веса) и `learned`.
- Таблицы: `houses, uks, networks, appeals, incidents, net_incidents, pair_daily(date, house_id, topic, p, признаки…, mode)` (только `p ≥ 0.05`), `house_daily(date, house_id, risk, status, top_topic, scope, rank, count30, baseline_rank, mode)`, `weights, precursors, uk_daily, new_topics, inspections, corrections, meta`.
- API по контракту выше. `POST`-ручки пишут в `inspections/corrections/new_topics`; `refit` переобучает веса на всех отметках и пересчитывает `learned` за последние 30 дней.
- `run.ps1 build|api|web|all`.

- [ ] Тесты (TestClient на `data/test`): каждая ручка контракта отдаёт 200 и поля контракта; дата вне диапазона → 422; несуществующий дом → 404; дом без обращений → 200, риск 0; отметка проверки видна после пересоздания приложения; `refit` дважды подряд → 200.
- [ ] Реализовать; pytest — PASS; `run.ps1 build` на демо-городе ≤ 10 минут.

### Task 11: Интерфейс

**Files:** Create `web/` (Vite + React + TS)

**Interfaces — Consumes:** API-контракт. Прокси `/api` → `http://127.0.0.1:8000`.

Экраны: Приоритеты (+ план на неделю, блок «Управляющие компании», блок «Сетевые аварии»), Карта, Дом, Обращения, Новые темы, Доказательство. Во всех — ползунок даты с кнопкой «проиграть». Собственная SVG/Canvas-отрисовка карты и графиков, светлая/тёмная тема, пустые и ошибочные состояния на каждом экране.

- [ ] Собрать; `npm run build` без ошибок типов.
- [ ] Проверить вживую в браузере каждый экран на демо-базе; консоль без ошибок.

### Task 12: Настройка и показ

- [ ] Подобрать `START_WEIGHTS`, `BIAS`, окна на зёрнах `1, 2`; зафиксировать.
- [ ] `report.build([11, 12, 13])`; записать реальные числа, какие есть.
- [ ] Прогнать сценарий показа из раздела 6 спецификации; написать `docs/demo.md` (шаги показа с конкретными домами и датами) и `README.md` (запуск одной командой).
