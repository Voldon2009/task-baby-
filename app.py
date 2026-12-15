"""
Веб-сайт для дневника малыша (роль 2).

Логика не новая: сайт вызывает те же функции, что и скрипты
  parse_diary.parse_phrase   — разбор фразы в запись из 6 полей
  predict_sleep.baby_profile / predict — прогноз «уснёт через N минут»

Страницы и API:
  GET  /          — страница с двумя формами
  POST /          — отправка формы (поле action = "parse" или "predict")
  POST /parse     — JSON API: {"text": "..."} -> запись из 6 полей
  POST /predict   — JSON API: {"baby_id": "B15", "wake_time": "2026-10-16T09:00"} -> минуты
  GET  /health    — проверка, что сайт жив (для хостинга)

Запуск локально:  python app.py   (порт берётся из переменной PORT, по умолчанию 8000)
"""

import os

import pandas as pd
from flask import Flask, jsonify, render_template_string, request

from parse_diary import parse_phrase
from predict_sleep import HISTORY_DAYS, START, baby_profile, load_sleeps, predict

app = Flask(__name__)
app.json.ensure_ascii = False    # кириллица в JSON как есть, а не \u0412...
app.json.sort_keys = False       # поля в порядке задания: event, side, duration_min, ...

MAX_TEXT_LEN = 500                                     # длиннее фразы не принимаем
FIRST_DAY = START + pd.Timedelta(days=HISTORY_DAYS)    # 16 октября 2026 (день 46)
LAST_DAY = START + pd.Timedelta(days=60)               # 31 октября 2026, 00:00 (конец дня 60)

# Историю сна читаем ОДИН раз при запуске сайта, а не при каждом запросе.
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
HISTORY = load_sleeps(os.path.join(DATA_DIR, "test_history.csv"))
BABIES = sorted(HISTORY.baby_id.unique())              # ['B15', ..., 'B20']
PROFILES = {b: baby_profile(HISTORY[HISTORY.baby_id == b], HISTORY_DAYS) for b in BABIES}


# ---------------------------------------------------------------------------
# Логика с проверкой ввода. Возвращают (результат, ошибка): одно из двух None.
# ---------------------------------------------------------------------------

def do_parse(text):
    if not isinstance(text, str) or not text.strip():
        return None, "Введите фразу из дневника, например: chap ko'krak 15 daqiqa"
    if len(text) > MAX_TEXT_LEN:
        return None, f"Слишком длинная фраза: максимум {MAX_TEXT_LEN} символов."
    record = parse_phrase(text.strip())
    if record["event"] is None:
        return record, "Не удалось понять, какое это событие. Все поля пустые (null)."
    return record, None


def do_predict(baby_id, wake_time):
    if not isinstance(baby_id, str) or baby_id not in PROFILES:
        return None, f"Выберите малыша из списка: {', '.join(BABIES)}."
    try:
        wake = pd.Timestamp(wake_time)
    except (ValueError, TypeError):
        return None, "Не получилось прочитать время. Формат: 2026-10-16T09:00."
    if pd.isna(wake):
        return None, "Укажите время пробуждения."
    if wake.tzinfo is not None:                       # "…Z" или "+05:00" — убираем зону
        wake = wake.tz_localize(None)
    if not (FIRST_DAY <= wake < LAST_DAY):
        return None, "Прогноз работает для дат с 16 по 30 октября 2026 (дни 46–60 из задания)."

    minutes = int(predict(PROFILES[baby_id], pd.Series([wake])).iloc[0])
    sleep_at = wake + pd.Timedelta(minutes=minutes)
    return {"baby_id": baby_id, "wake_time": wake.strftime("%Y-%m-%d %H:%M"),
            "minutes_until_sleep": minutes, "sleep_at": sleep_at.strftime("%H:%M")}, None


# ---------------------------------------------------------------------------
# JSON API
# ---------------------------------------------------------------------------

@app.post("/parse")
def api_parse():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):                     # пусто, не JSON или не объект
        data = {}
    record, error = do_parse(data.get("text"))
    if record is None:
        return jsonify({"error": error}), 400
    return jsonify(record)


@app.post("/predict")
def api_predict():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):                     # пусто, не JSON или не объект
        data = {}
    result, error = do_predict(data.get("baby_id"), data.get("wake_time"))
    if result is None:
        return jsonify({"error": error}), 400
    return jsonify(result)


@app.errorhandler(Exception)
def unexpected_error(e):
    """Любая неожиданная ошибка: сайт не падает, а отвечает понятным сообщением."""
    code = getattr(e, "code", 500)
    if not isinstance(code, int):
        code = 500
    message = "Страница не найдена." if code == 404 else "Что-то пошло не так. Проверьте ввод и попробуйте ещё раз."
    if request.path in ("/parse", "/predict"):
        return jsonify({"error": message}), code
    return f"<p>{message}</p><p><a href='/'>На главную</a></p>", code


@app.get("/health")
def health():
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Страница с формами
# ---------------------------------------------------------------------------

@app.route("/", methods=["GET", "POST"])
def index():
    form = request.form
    ctx = {"babies": BABIES, "text": "", "baby": BABIES[0], "wake": "2026-10-16T09:00",
           "parsed": None, "parse_error": None, "pred": None, "pred_error": None}

    if request.method == "POST" and form.get("action") == "parse":
        ctx["text"] = form.get("text", "")
        ctx["parsed"], ctx["parse_error"] = do_parse(ctx["text"])
    elif request.method == "POST" and form.get("action") == "predict":
        ctx["baby"] = form.get("baby_id", "")
        ctx["wake"] = form.get("wake_time", "")
        ctx["pred"], ctx["pred_error"] = do_predict(ctx["baby"], ctx["wake"])

    return render_template_string(PAGE, **ctx)


PAGE = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Дневник малыша</title>
<style>
  body { font-family: system-ui, sans-serif; max-width: 640px; margin: 24px auto; padding: 0 16px; color: #222; }
  h1 { font-size: 24px; } h2 { font-size: 18px; margin-top: 0; }
  .card { border: 1px solid #ddd; border-radius: 12px; padding: 16px; margin-bottom: 20px; }
  input, select, button { font-size: 16px; padding: 8px; border-radius: 8px; border: 1px solid #bbb; }
  input[type=text] { width: 100%; box-sizing: border-box; }
  button { background: #2f6fde; color: white; border: none; margin-top: 10px; cursor: pointer; }
  .row { display: flex; gap: 10px; flex-wrap: wrap; }
  .error { color: #b00020; margin-top: 10px; }
  .big { font-size: 22px; font-weight: bold; margin-top: 12px; }
  table { border-collapse: collapse; margin-top: 12px; }
  td { padding: 4px 12px 4px 0; } td:first-child { color: #666; }
  .hint { color: #666; font-size: 14px; }
</style>
</head>
<body>
<h1>Дневник малыша</h1>

<div class="card">
  <h2>1. Разбор записи</h2>
  <form method="post">
    <input type="hidden" name="action" value="parse">
    <input type="text" name="text" value="{{ text }}" placeholder="chap ko'krak 15 daqiqa / Бир ярим соат ухлади">
    <div class="hint">Узбекский, латиница или кириллица.</div>
    <button type="submit">Разобрать</button>
  </form>
  {% if parse_error %}<div class="error">{{ parse_error }}</div>{% endif %}
  {% if parsed %}
  <table>
    {% for key, value in parsed.items() %}
    <tr><td>{{ key }}</td><td>{{ "null" if value is none else value }}</td></tr>
    {% endfor %}
  </table>
  {% endif %}
</div>

<div class="card">
  <h2>2. Когда малыш уснёт</h2>
  <form method="post">
    <input type="hidden" name="action" value="predict">
    <div class="row">
      <select name="baby_id">
        {% for b in babies %}<option value="{{ b }}" {% if b == baby %}selected{% endif %}>{{ b }}</option>{% endfor %}
      </select>
      <input type="datetime-local" name="wake_time" value="{{ wake }}"
             min="2026-10-16T00:00" max="2026-10-30T23:59">
    </div>
    <div class="hint">Время пробуждения: с 16 по 30 октября 2026.</div>
    <button type="submit">Прогноз</button>
  </form>
  {% if pred_error %}<div class="error">{{ pred_error }}</div>{% endif %}
  {% if pred %}
  <div class="big">Уснёт через {{ pred.minutes_until_sleep }} мин (около {{ pred.sleep_at }})</div>
  {% endif %}
</div>

<p class="hint">API: POST /parse {"text": "..."} · POST /predict {"baby_id": "B15", "wake_time": "2026-10-16T09:00"}</p>
</body>
</html>
"""


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
