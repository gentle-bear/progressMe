# EnglishLab

Восстановленный снимок исходного кода на 04.12.2026: базовый проект v0.1, все 12 последующих патчей, согласованный Level UI и Autonomous Collector v6. Локальный персональный образовательный агент; FastAPI / React + TypeScript / PostgreSQL / Supabase gateway (GPT-5 mini).

## Запуск (Mac, Docker Desktop)

```bash
cd englishlab
if [ ! -f .env ]; then cp .env.example .env; fi
chmod 600 .env
mkdir -p inbox .private/progressme-collector .private/progressme-browser
docker compose up -d --build
```

UI: http://localhost:5173. API: http://localhost:8000/docs. Health: http://localhost:8000/health. Не публикуйте порты в интернет: пользовательской авторизации пока нет. Перед первым запуском после восстановления проверьте `docker volume ls`: при том же имени проекта `englishlab` Compose обычно использует `englishlab_pgdata`. Если прежний том сохранился, нужен прежний пароль PostgreSQL (не меняйте его вслепую). Не выполняйте `docker compose down -v`. Архив не содержит БД или истории занятий.

## Облачный AI и сборщик

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
python -m playwright install chromium
python tools/configure_gateway.py
# После ввода URL существующей функции и ключа шлюза:
docker compose up -d --build api
python tools/progressme_collector_v6.py --scan-homework
```

Используйте прежний шлюз EnglishLab (Supabase Edge Function `bright-task`), если он сохранился. Ключ вводится локально в интерактивном режиме, не отправляйте его в чат и не коммитьте `.env`. Если старый ключ потерян, установите новый секрет `ENGLISHLAB_GATEWAY_KEY` в существующей функции, затем настройте локальный `.env` тем же ключом. Не меняйте ключи других функций. Исходник шлюза v4 сохранён в `supabase/functions/bright-task/index.ts`. Для нового шлюза нужны `OPENAI_API_KEY`, `ENGLISHLAB_GATEWAY_KEY`, `ENGLISHLAB_OPENAI_MODEL=gpt-5-mini`. Прежняя конфигурация авторизации функции должна соответствовать проверке пользовательского заголовка в исходнике. Не разворачивайте заново работающий шлюз без необходимости.

Collector работает с локальным браузерным профилем. При потере профиля создайте каталог указанной выше командой, авторизуйтесь сами в открытом Chromium и перейдите в домашнюю работу. `--scan-homework` обходит распознанные задания; запуск без аргументов — пассивный режим; `--summary` — локальная статистика. Не нажимает отправку/выставление оценок. Данные попадают в `.private/progressme-collector`, который подключён к API в read-only режиме. Backend импортирует доступные снимки и статусы. Автоматический AI-анализ всех новых ДЗ ещё не реализован; собранные материалы не равнозначны подтверждённому усвоению.

## Проверка

```bash
pytest -q
cd frontend
npm install
npm run build
```

61 тест прошёл при восстановлении, включая Collector v6 на локальной имитации ProgressMe в Chromium. Реальный ProgressMe, облачный шлюз, Docker/PostgreSQL и полная сборка React в среде восстановления не проверены (нет Docker, npm-реестр недоступен). CI проверяет backend и frontend. Пример `examples/lessons.json` — демонстрационный; не импортируйте его при обычном обучении. Для остановки `docker compose down` без `-v`.

## Репозиторий

Рекомендуется приватный репозиторий. `.gitignore` исключает `.env`, `.private`, inbox, локальные базы, ключи и зависимости. Перед публикацией проверьте `git status --short`, `git diff --cached --stat` и `git diff --cached`. Репозиторий содержит исходный код, тесты, спецификации, пример конфигурации, но не данные учащегося, пароли, cookies, ключи, историю Git или том PostgreSQL. Храните резервные копии БД и конфигурации отдельно от Git.

## Текущее состояние

- Personal English Agent: ежедневный план, учёт статусов ДЗ и локального прогресса.
- Adaptive Learning: повторение по истории независимых попыток, граница усвоения строго выше 80%, исключение технических попыток.
- Autonomous Collector: v6, автоматический обход и пассивный сбор; живой сценарий нуждается в проверке.
- Assessment Engine: генерация проверок через облачный шлюз, структурная валидация, ручные результаты.
- Knowledge Base: извлечение и хранение тем, нормализация и иерархия ещё требуют развития.
- AI Reliability: расширенная семантическая проверка и мониторинг расходов ещё не реализованы.

Утверждённый дизайн Level UI сохранён. История спецификаций — `openspec/`.
