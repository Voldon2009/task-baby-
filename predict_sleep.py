"""
Часть B: через сколько минут малыш снова уснёт после пробуждения.

Запуск:
    python predict_sleep.py data predictions.csv

Идея (правило, без машинного обучения):
  1. У каждого малыша своё «обычное окно» — сколько он не спит днём между снами.
     Считаем его по последним 10 дням истории (медиана).
  2. Малыш растёт, и окно понемногу удлиняется. Считаем, на сколько минут
     в день оно растёт (тренд), и добавляем рост к прогнозу.
  3. У каждого малыша своё время ночного отбоя. Вечером он засыпает не позже
     отбоя, но не раньше чем через 30 минут после пробуждения.

  Прогноз = min(обычное окно, max(30, минут до отбоя))
"""

import os
import sys

import numpy as np
import pandas as pd

START = pd.Timestamp("2026-09-01")   # день 1 в данных
HISTORY_DAYS = 45                    # у тестовых малышей есть история за дни 1..45
RECENT_DAYS = 10                     # личные цифры считаем по последним 10 дням
NIGHT_MIN = 6 * 60                   # сон дольше 6 часов считаем ночным
MIN_WINDOW = 30                      # быстрее чем за 30 минут малыш не засыпает


def load_sleeps(path):
    """Читает лог сна и считает для каждого пробуждения окно до следующего сна."""
    s = pd.read_csv(path, parse_dates=["sleep_start", "sleep_end"])
    s = s.sort_values(["baby_id", "sleep_start"])
    s["duration"] = (s.sleep_end - s.sleep_start).dt.total_seconds() / 60
    s["day"] = (s.sleep_end.dt.normalize() - START).dt.days + 1

    by_baby = s.groupby("baby_id")
    s["next_start"] = by_baby.sleep_start.shift(-1)        # когда начался следующий сон
    s["next_is_night"] = by_baby.duration.shift(-1) > NIGHT_MIN
    s["window"] = (s.next_start - s.sleep_end).dt.total_seconds() / 60
    return s.dropna(subset=["window"])


def minutes_of_day(t):
    """10:30 -> 630 (минут с полуночи)."""
    return t.dt.hour * 60 + t.dt.minute


def baby_profile(history, last_day):
    """
    Личные цифры одного малыша по последним RECENT_DAYS дням до last_day:
      usual  — обычное дневное окно (медиана), минут
      trend  — на сколько минут в день растёт окно
      bed    — обычное время отбоя, минут с полуночи
    """
    h = history[(history.day <= last_day) & (history.day > last_day - RECENT_DAYS)]

    day_windows = h[~h.next_is_night]           # окна перед дневным сном
    usual = day_windows.window.median()

    daily = day_windows.groupby("day").window.median()
    trend = np.polyfit(daily.index, daily.values, 1)[0]   # наклон прямой = рост в день

    bed = minutes_of_day(h[h.next_is_night].next_start)
    bed = np.where(bed < 12 * 60, bed + 24 * 60, bed)       # 00:30 считаем как 24:30
    return {"usual": usual, "trend": trend, "bed": bed.mean(), "last_day": last_day}


def predict(profile, wake_times):
    """Прогноз для списка моментов пробуждения одного малыша."""
    day = (wake_times.dt.normalize() - START).dt.days + 1
    days_ahead = day - profile["last_day"] + RECENT_DAYS / 2   # от середины 10 дней истории
    usual = profile["usual"] + profile["trend"] * days_ahead    # окно с поправкой на рост

    to_bed = profile["bed"] - minutes_of_day(wake_times)        # минут до отбоя
    prediction = np.minimum(usual, np.maximum(MIN_WINDOW, to_bed))
    return prediction.round().astype(int)


def check_on_train(train):
    """
    Проверка: для 14 обучающих малышей берём историю за дни 1..45
    и предсказываем дни 46..60 — так же, как в тесте.
    """
    errors = []
    for baby_id, g in train.groupby("baby_id"):
        profile = baby_profile(g, HISTORY_DAYS)
        future = g[g.day > HISTORY_DAYS]
        pred = predict(profile, future.sleep_end)
        errors.extend(np.abs(pred.values - future.window.values))
    print(f"Проверка на обучающих малышах (дни 46–60): MAE = {np.mean(errors):.1f} мин")


def main():
    if len(sys.argv) != 3:
        print("Использование: python predict_sleep.py data predictions.csv")
        sys.exit(1)
    data_dir, out_path = sys.argv[1], sys.argv[2]

    train = load_sleeps(os.path.join(data_dir, "sleep_train.csv"))
    history = load_sleeps(os.path.join(data_dir, "test_history.csv"))
    queries = pd.read_csv(os.path.join(data_dir, "test_queries.csv"), parse_dates=["wake_time"])

    check_on_train(train)

    results = []
    for baby_id, q in queries.groupby("baby_id"):
        profile = baby_profile(history[history.baby_id == baby_id], HISTORY_DAYS)
        q = q.copy()
        q["minutes_until_sleep"] = predict(profile, q.wake_time)
        results.append(q)

    out = pd.concat(results).sort_values("query_id")[["query_id", "minutes_until_sleep"]]
    out.to_csv(out_path, index=False)
    print(f"Сохранено {len(out)} прогнозов в {out_path}")


if __name__ == "__main__":
    main()
