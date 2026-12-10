"""
Часть A: разбор записей дневника малыша (узбекский, латиница или кириллица).

Запуск:
    python parse_diary.py phrases.json parsed.json

Идея (без ML, только правила):
  1. Нормализуем текст: нижний регистр, кириллица -> латиница,
     все виды апострофов -> ', цифры отделяем от букв ("15daqiqa" -> "15 daqiqa").
  2. Разбиваем на слова (токены).
  3. По ключевым словам определяем тип события (event).
  4. Достаём числа (цифрами или словами: "yigirma besh" = 25, "bir yarim" = 1.5)
     и смотрим, какая единица идёт после числа (soat / daqiqa / ml).
  5. Собираем запись с 6 полями; неподходящие поля = None (в JSON это null).
"""

import json
import re
import sys

# ---------------------------------------------------------------------------
# 1. Нормализация
# ---------------------------------------------------------------------------

# Узбекская кириллица -> латиница (официальная схема).
CYR_TO_LAT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo",
    "ж": "j", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "x", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "'",
    "ь": "", "ы": "i", "э": "e", "ю": "yu", "я": "ya",
    "ў": "o'", "қ": "q", "ғ": "g'", "ҳ": "h",
}
VOWELS = set("аеёиоуэюяўы")

# Все «похожие на апостроф» символы приводим к обычному '
APOSTROPHES = "ʻʼ’‘`´ʹ′"


def cyr_to_latin(text):
    result = []
    for i, ch in enumerate(text):
        # "е" в начале слова или после гласной читается как "ye" (етти -> yetti)
        if ch == "е" and (i == 0 or not text[i - 1].isalpha() or text[i - 1] in VOWELS):
            result.append("ye")
        else:
            result.append(CYR_TO_LAT.get(ch, ch))
    return "".join(result)


def normalize(text):
    text = text.lower()
    text = cyr_to_latin(text)
    for a in APOSTROPHES:
        text = text.replace(a, "'")
    text = re.sub(r"(\d),(\d)", r"\1.\2", text)          # 37,8 -> 37.8
    text = re.sub(r"(\d)([a-z])", r"\1 \2", text)          # 15daqiqa -> 15 daqiqa
    text = re.sub(r"([a-z'])(\d)", r"\1 \2", text)         # min15 -> min 15
    return simplify(text)


def simplify(text):
    """
    Сводим похожие буквы к одной, чтобы разные написания совпадали.
    Мамы с русской клавиатурой пишут "кукрак", "дакика", "уйку", "хул"
    вместо "ko'krak", "daqiqa", "uyqu", "ho'l". После simplify всё это
    превращается в одинаковые строки: kokrak, dakika, oyko, hol.
      o' -> o,  u -> o,  g' -> g,  q -> k,  x -> h,  апострофы убираем.
    Ключевые слова ниже проходят через ту же функцию, так что
    в коде их можно писать в обычном виде.
    """
    text = text.replace("o'", "o").replace("g'", "g")
    text = text.replace("u", "o").replace("q", "k").replace("x", "h")
    return text.replace("'", "")


def tokenize(text):
    # слово = буквы и апострофы, или число (возможно дробное)
    return re.findall(r"\d+(?:\.\d+)?|[a-z]+", text)


# ---------------------------------------------------------------------------
# 2. Числа словами
# ---------------------------------------------------------------------------

_NUMBER_WORDS = {
    "bir": 1, "ikki": 2, "uch": 3, "to'rt": 4, "besh": 5, "olti": 6,
    "yetti": 7, "sakkiz": 8, "to'qqiz": 9, "o'n": 10, "yigirma": 20,
    "o'ttiz": 30, "qirq": 40, "ellik": 50, "oltmish": 60, "yetmish": 70,
    "sakson": 80, "to'qson": 90, "yuz": 100,
}
# ключи тоже упрощаем: "o'n" -> "on", "yuz" -> "yoz" и т.д.
NUMBER_WORDS = {normalize(k): v for k, v in _NUMBER_WORDS.items()}
HUNDRED = NUMBER_WORDS[normalize("yuz")]
YARIM = normalize("yarim")


def word_to_number(token):
    """'besh' -> 5, 'beshta' -> 5, 'yigirma' -> 20, иначе None."""
    if token in NUMBER_WORDS:
        return NUMBER_WORDS[token]
    if token.endswith("ta") and token[:-2] in NUMBER_WORDS:  # beshta, o'nta
        return NUMBER_WORDS[token[:-2]]
    return None


# ---------------------------------------------------------------------------
# 3. Единицы измерения
# ---------------------------------------------------------------------------

def unit_of(token):
    """Какая единица у токена: 'hour', 'min', 'ml' или None."""
    if token.startswith(("soat", "chas")):
        return "hour"
    if token.startswith(("dakika", "dak", "min")):     # daqiqa после simplify = dakika
        return "min"
    if token in ("ml", "mil", "millilitr", "gr", "gramm"):
        return "ml"
    return None


def extract_quantities(tokens):
    """
    Возвращает список пар (значение, единица).
    Примеры:
      ['bir', 'soat', '20', 'daqiqa']  -> [(1, 'hour'), (20, 'min')]
      ['bir', 'yarim', 'soat']         -> [(1.5, 'hour')]
      ['yarim', 'soat']                -> [(0.5, 'hour')]
      ['yigirma', 'besh', 'daqiqa']    -> [(25, 'min')]
      ['38.6']                         -> [(38.6, None)]
    """
    quantities = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        value = None

        if re.fullmatch(r"\d+(?:\.\d+)?", tok):          # число цифрами
            value = float(tok)
            i += 1
        elif word_to_number(tok) is not None or tok == YARIM:  # число словами
            value = 0
            while i < len(tokens):
                n = word_to_number(tokens[i])
                if tokens[i] == YARIM:
                    value += 0.5
                elif n == HUNDRED:
                    value = (value or 1) * 100           # ikki yuz = 200
                elif n is not None:
                    value += n                            # yigirma besh = 20 + 5
                else:
                    break
                i += 1
        elif unit_of(tok) == "hour" and not (i + 1 < len(tokens) and tokens[i + 1][0].isdigit()):
            value = 1          # "soat yarim" = 1.5 часа; но "soat 2 da" — это время, не трогаем
        else:
            i += 1
            continue

        # "2 da" = "в 2 часа" — это момент времени, а не количество: пропускаем
        if i < len(tokens) and tokens[i] == "da":
            i += 1
            continue

        # Смотрим на следующий токен: это единица?
        unit = None
        if i < len(tokens):
            unit = unit_of(tokens[i])
            if unit:
                i += 1
                # "bir soat yarim" -> yarim после 'soat' = ещё полчаса
                if unit == "hour" and i < len(tokens) and tokens[i] == YARIM:
                    value += 0.5
                    i += 1
        quantities.append((value, unit))
    return quantities


# ---------------------------------------------------------------------------
# 4. Тип события и дополнительные поля
# ---------------------------------------------------------------------------

def has_any(text, words):
    """Есть ли в тексте слово, НАЧИНАЮЩЕЕСЯ с одного из words.
    'ko'krak' найдёт и 'ko'krakdan', но 'nam' не найдёт внутри 'kunduzgi'."""
    return any(re.search(r"(?<![a-z'])" + re.escape(w), text) for w in words)


# Ключевые слова пишем как обычно, normalize() приводит их к упрощённой форме.
TEMPERATURE_WORDS = [normalize(w) for w in ["harorat", "termometr", "temperatura", "isitma", "gradus", "temp"]]
DIAPER_WORDS = [normalize(w) for w in ["tagli", "pampers", "podguznik", "pelyonka", "siydi", "hojat", "kaka"]]
BOTTLE_WORDS = [normalize(w) for w in ["aralashma", "shisha", "butilka", "smes", "sut", "formula"]]
BREAST_WORDS = [normalize(w) for w in ["ko'krak", "emiz", "emdi", "emish", "grud"]]
SLEEP_WORDS = [normalize(w) for w in ["uxla", "uyqu", "uhla", "spal"]]

WET_WORDS = [normalize(w) for w in ["ho'l", "xo'l", "siydi", "siyd", "mokr"]]
DIRTY_WORDS = [normalize(w) for w in ["katta hojat", "iflos", "kaka", "axlat", "ich ketdi", "najas", "gryaz"]]


def detect_event(text, quantities):
    has_ml = any(u == "ml" for _, u in quantities)
    looks_like_temp = any(u is None and 34 <= v <= 43 and v != int(v) for v, u in quantities)

    if has_any(text, TEMPERATURE_WORDS) or looks_like_temp:
        return "temperature"
    if has_any(text, DIAPER_WORDS) or has_any(text, WET_WORDS + DIRTY_WORDS):
        return "diaper"
    if has_ml or has_any(text, BOTTLE_WORDS):
        # "ko'krak suti 60 ml" = сцеженное молоко из бутылочки -> тоже bottle
        return "bottle"
    if has_any(text, BREAST_WORDS):
        return "breastfeeding"
    if has_any(text, SLEEP_WORDS):
        return "sleep"
    return None


def detect_side(tokens):
    for tok in tokens:
        if tok.startswith("chap"):
            return "left"
        if tok.startswith("ong"):      # o'ng после simplify; не путать с "on" (o'n = десять)
            return "right"
    return None


def detect_diaper(text):
    if has_any(text, DIRTY_WORDS):
        return "dirty"
    if has_any(text, WET_WORDS):
        return "wet"
    return None


def duration_minutes(quantities):
    total = 0
    found = False
    for value, unit in quantities:
        if unit == "hour":
            total += value * 60
            found = True
        elif unit == "min":
            total += value
            found = True
    if not found:
        # число без единицы ("uxladi 40") считаем минутами
        plain = [v for v, u in quantities if u is None]
        if plain:
            total = plain[0]
            found = True
    return int(round(total)) if found else None


def amount_ml(quantities):
    for value, unit in quantities:
        if unit == "ml":
            return int(round(value))
    plain = [v for v, u in quantities if u is None]
    return int(round(plain[0])) if plain else None


def temperature_value(quantities):
    for value, unit in quantities:
        if 34 <= value <= 43:
            return round(float(value), 1)
    return None


def parse_phrase(text):
    norm = normalize(text)
    tokens = tokenize(norm)
    quantities = extract_quantities(tokens)
    event = detect_event(norm, quantities)

    record = {"event": event, "side": None, "duration_min": None,
              "amount_ml": None, "temperature": None, "diaper": None}

    if event == "breastfeeding":
        record["side"] = detect_side(tokens)
        record["duration_min"] = duration_minutes(quantities)
    elif event == "sleep":
        record["duration_min"] = duration_minutes(quantities)
    elif event == "bottle":
        record["amount_ml"] = amount_ml(quantities)
    elif event == "temperature":
        record["temperature"] = temperature_value(quantities)
    elif event == "diaper":
        record["diaper"] = detect_diaper(norm)
    return record


# ---------------------------------------------------------------------------
# 5. Запуск
# ---------------------------------------------------------------------------

def main():
    if len(sys.argv) != 3:
        print("Использование: python parse_diary.py phrases.json parsed.json")
        sys.exit(1)
    in_path, out_path = sys.argv[1], sys.argv[2]

    with open(in_path, encoding="utf-8") as f:
        phrases = json.load(f)

    results = []
    for item in phrases:
        record = {"id": item["id"]}
        record.update(parse_phrase(item["text"]))
        results.append(record)

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    # Если во входном файле есть правильные ответы (label) — считаем точность
    labeled = [p for p in phrases if "label" in p]
    if labeled:
        by_id = {r["id"]: r for r in results}
        correct = 0
        for p in labeled:
            pred = {k: v for k, v in by_id[p["id"]].items() if k != "id"}
            if pred == p["label"]:
                correct += 1
            else:
                print(f"ОШИБКА {p['id']}: {p['text']!r}\n  ждали: {p['label']}\n  вышло: {pred}")
        print(f"Точность: {correct}/{len(labeled)} фраз полностью верно")


if __name__ == "__main__":
    main()
