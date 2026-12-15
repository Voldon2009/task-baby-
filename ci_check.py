"""
Быстрая проверка перед сборкой образа (её запускает GitHub Actions).
Падает с ошибкой (код 1), если что-то сломалось.
"""
import json
import sys

import pandas as pd

from app import app
from parse_diary import parse_phrase

errors = []

# 1. Часть A: все публичные фразы разбираются правильно
phrases = json.load(open("data/phrases_public.json", encoding="utf-8"))
wrong = [p["id"] for p in phrases if parse_phrase(p["text"]) != p["label"]]
print(f"parse_diary: {len(phrases) - len(wrong)}/{len(phrases)} верно")
if wrong:
    errors.append(f"неверно разобраны: {wrong}")

# 2. Часть B: сайт даёт те же прогнозы, что лежат в predictions.csv
client = app.test_client()
queries = pd.read_csv("data/test_queries.csv")
expected = pd.read_csv("predictions.csv").set_index("query_id").minutes_until_sleep
diff = 0
for q in queries.itertuples():
    answer = client.post("/predict", json={"baby_id": q.baby_id, "wake_time": q.wake_time}).get_json()
    if answer.get("minutes_until_sleep") != expected[q.query_id]:
        diff += 1
print(f"predict: расхождений с predictions.csv: {diff} из {len(queries)}")
if diff:
    errors.append("прогнозы не совпадают с predictions.csv")

# 3. Пустой и странный ввод не роняет сайт
for body in [{}, {"text": ""}, {"text": 123}, [1, 2], "abc"]:
    if client.post("/parse", json=body).status_code >= 500:
        errors.append(f"/parse упал на {body!r}")
for body in [{}, {"baby_id": "B99"}, {"baby_id": "B15", "wake_time": "abc"}]:
    if client.post("/predict", json=body).status_code >= 500:
        errors.append(f"/predict упал на {body!r}")
if client.get("/").status_code != 200:
    errors.append("главная страница не открывается")

if errors:
    print("ОШИБКИ:", *errors, sep="\n  ")
    sys.exit(1)
print("Все проверки пройдены")
