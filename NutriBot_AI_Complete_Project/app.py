from __future__ import annotations

import csv
import difflib
import json
import os
import re
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, g, render_template, request

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
DB_PATH = INSTANCE_DIR / "nutribot.db"
CSV_PATH = BASE_DIR / "data" / "foods.csv"
ENV_PATH = BASE_DIR / ".env"
DEFAULT_GEMINI_MODEL = "gemini-flash-latest"


def _load_env_file() -> None:
    """Load simple KEY=VALUE pairs from a local .env file if present."""
    if not ENV_PATH.exists():
        return
    for raw_line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_env_file()

app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False

NUTRIENTS = ("calories", "protein_g", "carbs_g", "fat_g", "fibre_g")
NUTRIENT_LABELS = {
    "calories": "Calories",
    "protein_g": "Protein",
    "carbs_g": "Carbohydrates",
    "fat_g": "Fat",
    "fibre_g": "Fibre",
}

MEALS = [
    {
        "name": "South Indian breakfast plate",
        "cuisine": "South Indian",
        "meal_type": "Breakfast",
        "diet": "Vegetarian",
        "description": "Steamed idli with sambar and coconut chutney.",
        "components": [("Idli", 120), ("Sambar", 150), ("Coconut chutney", 30)],
    },
    {
        "name": "Karnataka comfort bowl",
        "cuisine": "Karnataka",
        "meal_type": "Lunch",
        "diet": "Vegetarian",
        "description": "A balanced regional plate built around bisibelebath and vegetables.",
        "components": [("Bisibelebath", 250), ("Curd", 100)],
    },
    {
        "name": "Kerala breakfast",
        "cuisine": "Kerala",
        "meal_type": "Breakfast",
        "diet": "Vegetarian",
        "description": "Soft appam paired with kadala curry.",
        "components": [("Appam", 160), ("Kadala curry", 180)],
    },
    {
        "name": "Tamil-style lemon rice plate",
        "cuisine": "Tamil Nadu",
        "meal_type": "Lunch",
        "diet": "Vegetarian",
        "description": "Lemon rice, curd and a vegetable side.",
        "components": [("Lemon rice", 200), ("Curd", 100), ("Vegetable palya", 120)],
    },
    {
        "name": "Andhra-inspired dal plate",
        "cuisine": "Andhra Pradesh",
        "meal_type": "Lunch",
        "diet": "Vegetarian",
        "description": "Chapati with dal and a colourful vegetable side.",
        "components": [("Chapati", 80), ("Dal tadka", 180), ("Mixed sabzi", 150)],
    },
    {
        "name": "Simple grain and pulse bowl",
        "cuisine": "North Indian",
        "meal_type": "Lunch",
        "diet": "Vegetarian",
        "description": "Brown rice, rajma and cucumber for a filling meal.",
        "components": [("Brown rice cooked", 150), ("Rajma", 180), ("Cucumber", 80)],
    },
    {
        "name": "Protein-forward snack plate",
        "cuisine": "International",
        "meal_type": "Snack",
        "diet": "Vegetarian",
        "description": "Yogurt, fruit and a small nut serving.",
        "components": [("Yogurt", 170), ("Banana", 90), ("Almond", 15)],
    },
    {
        "name": "Everyday chicken rice bowl",
        "cuisine": "International",
        "meal_type": "Dinner",
        "diet": "Non-vegetarian",
        "description": "Chicken, cooked rice and vegetables with transparent estimates.",
        "components": [("Chicken breast", 120), ("Rice cooked", 150), ("Green beans", 100)],
    },
    {
        "name": "Light fruit and dairy bowl",
        "cuisine": "International",
        "meal_type": "Breakfast",
        "diet": "Vegetarian",
        "description": "Curd with apple and chia seed.",
        "components": [("Curd", 200), ("Apple", 100), ("Chia seed", 10)],
    },
]

QUIZ = [
    {"question": "Which food is a leafy green vegetable?", "options": ["Spinach", "Paneer", "Banana", "Rice cooked"], "answer": "Spinach", "explanation": "Spinach is a leafy green vegetable."},
    {"question": "Which nutrient is commonly associated with fibre-containing foods?", "options": ["Dietary fibre", "Only water", "Only sodium", "No nutrients"], "answer": "Dietary fibre", "explanation": "Fibre supports normal digestion and is found in many plant foods."},
    {"question": "Idli is usually prepared by which method?", "options": ["Steaming", "Deep frying", "Smoking", "Freezing"], "answer": "Steaming", "explanation": "Plain idli is a steamed fermented rice-and-lentil preparation."},
    {"question": "Which item is a pulse?", "options": ["Moong dal", "Orange", "Cucumber", "Milk"], "answer": "Moong dal", "explanation": "Moong dal is made from mung beans, a pulse."},
    {"question": "Which food is a dairy product?", "options": ["Curd", "Carrot", "Almond", "Ragi"], "answer": "Curd", "explanation": "Curd is a cultured milk product."},
    {"question": "What does a missing value in NutriBot mean?", "options": ["The value is unavailable", "The value is zero", "The food is unhealthy", "The app guessed it"], "answer": "The value is unavailable", "explanation": "NutriBot leaves missing values unavailable instead of inventing or converting them to zero."},
    {"question": "Which is a South Indian side dish?", "options": ["Sambar", "Apple", "Walnut", "Oats"], "answer": "Sambar", "explanation": "Sambar is a lentil and vegetable stew commonly served with South Indian meals."},
    {"question": "Why can packaged-food values vary?", "options": ["Brands and recipes differ", "Food never varies", "The database is random", "Calories disappear"], "answer": "Brands and recipes differ", "explanation": "For packaged foods, the product nutrition label is the best source for that brand."},
]

GENERAL_KNOWLEDGE = {
    "protein": "Protein is a nutrient used for growth, repair and many body functions. Dal, beans, dairy, eggs, fish, meat, nuts and seeds can contribute protein.",
    "carbohydrate": "Carbohydrates are a major energy-providing nutrient. Grains, fruits, pulses and starchy vegetables commonly contain them.",
    "fat": "Dietary fat helps provide energy and supports absorption of some vitamins. Amounts and types vary between foods and preparations.",
    "fibre": "Dietary fibre is found in plant foods such as fruits, vegetables, pulses, whole grains, nuts and seeds. Drink enough fluids with a fibre-rich eating pattern.",
    "vitamin": "Vitamins are micronutrients needed for normal body functions. Different foods provide different vitamins, so variety is useful.",
    "mineral": "Minerals such as calcium, iron, magnesium and potassium support normal body functions. Food sources vary by nutrient.",
    "balanced": "A balanced meal can include a grain or other carbohydrate source, a protein food, vegetables or fruit, and an appropriate amount of fat. Needs differ by person.",
    "calorie": "Calories measure the energy provided by food and drinks. Daily energy needs vary by age, body size, and activity level.",
    "hydration": "Water supports digestion, temperature regulation, and nutrient transport. Plain water, buttermilk, and water-rich fruits and vegetables all contribute fluids.",
}

MEDICAL_GUARDRAIL_WORDS = {"cure", "diagnose", "medicine", "prescription", "treat"}

GEMINI_SYSTEM_PROMPT = (
    "You are NutriBot AI, a helpful, clear, and accurate food and nutrition assistant. "
    "You can answer questions about ANY food, dish, ingredient, cuisine, recipe, portion size, "
    "cooking method, nutrient, or meal comparison worldwide—not only items in the local database.\n\n"
    "Guidelines:\n"
    "1. When 'Local Database Context' is provided in the prompt, treat those numbers and provenance "
    "notes as the authoritative local values for those specific foods. If a nutrient is marked "
    "'Not available' in a local record, explicitly state that the local record omits it rather than "
    "pretending it came from the local database.\n"
    "2. For foods NOT in the local database, answer helpfully using general nutrition knowledge and "
    "clearly note that approximate nutrient values vary by recipe, preparation, and brand.\n"
    "3. Keep answers well-structured, concise, and easy to read.\n"
    "4. Safety: Provide general food and nutrition education only. Never diagnose, treat, cure, or "
    "prescribe for any medical condition; advise consulting a qualified health professional for "
    "medical or clinical dietary advice."
)


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        INSTANCE_DIR.mkdir(exist_ok=True)
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_error: BaseException | None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def initialize_database(force: bool = False) -> None:
    INSTANCE_DIR.mkdir(exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS foods (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE COLLATE NOCASE,
            aliases TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL,
            cuisine TEXT NOT NULL DEFAULT 'Indian',
            description TEXT NOT NULL DEFAULT '',
            calories_100g REAL,
            protein_g_100g REAL,
            carbs_g_100g REAL,
            fat_g_100g REAL,
            fibre_g_100g REAL,
            vitamins TEXT NOT NULL DEFAULT '',
            minerals TEXT NOT NULL DEFAULT '',
            benefits TEXT NOT NULL DEFAULT '',
            serving_grams REAL,
            default_unit TEXT NOT NULL DEFAULT '100 g',
            provenance_status TEXT NOT NULL DEFAULT 'missing',
            provenance_note TEXT NOT NULL DEFAULT '',
            is_custom INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS tracked_foods (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tracked_date TEXT NOT NULL,
            meal_type TEXT NOT NULL,
            food_id INTEGER NOT NULL REFERENCES foods(id) ON DELETE CASCADE,
            amount REAL NOT NULL,
            unit TEXT NOT NULL,
            grams REAL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_foods_category ON foods(category);
        CREATE INDEX IF NOT EXISTS idx_tracker_date ON tracked_foods(tracked_date);
        """
    )
    count = db.execute("SELECT COUNT(*) FROM foods").fetchone()[0]
    if force:
        db.execute("DELETE FROM tracked_foods")
        db.execute("DELETE FROM foods")
        count = 0
    if count == 0:
        with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, delimiter="|")
            for row in reader:
                db.execute(
                    """INSERT OR IGNORE INTO foods
                    (name, aliases, category, cuisine, description, calories_100g,
                     protein_g_100g, carbs_g_100g, fat_g_100g, fibre_g_100g, vitamins,
                     minerals, benefits, serving_grams, default_unit, provenance_status,
                     provenance_note, is_custom)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
                    (
                        row["name"].strip(), row["aliases"].strip(), row["category"].strip(),
                        row["cuisine"].strip(), row["description"].strip(),
                        _float_or_none(row["calories_100g"]), _float_or_none(row["protein_g_100g"]),
                        _float_or_none(row["carbs_g_100g"]), _float_or_none(row["fat_g_100g"]),
                        _float_or_none(row["fibre_g_100g"]), row["vitamins"].strip(),
                        row["minerals"].strip(), row["benefits"].strip(),
                        _float_or_none(row["serving_grams"]), row["default_unit"].strip(),
                        row["provenance_status"].strip(), row["provenance_note"].strip(),
                    ),
                )
    db.commit()
    db.close()


def _float_or_none(value: Any) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def ensure_database() -> None:
    if not DB_PATH.exists():
        initialize_database()
    else:
        initialize_database()


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", (text or "").lower())).strip()


def row_to_food(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    item = dict(row)
    for key in ("calories_100g", "protein_g_100g", "carbs_g_100g", "fat_g_100g", "fibre_g_100g", "serving_grams"):
        if item.get(key) is not None:
            item[key] = round(float(item[key]), 2)
    item["aliases_list"] = [x.strip() for x in item.get("aliases", "").split(",") if x.strip()]
    item["is_custom"] = bool(item.get("is_custom"))
    return item


def fetch_food(food_id: int) -> dict[str, Any] | None:
    row = get_db().execute("SELECT * FROM foods WHERE id = ?", (food_id,)).fetchone()
    return row_to_food(row) if row else None


def convert_to_grams(food: dict[str, Any], amount: float, unit: str) -> float | None:
    if amount <= 0:
        return None
    unit = normalize(unit)
    if unit in {"g", "gram", "grams", "100 g"}:
        return amount
    # A millilitre conversion would require a food-specific density. NutriBot
    # deliberately refuses to invent one.
    if unit in {"ml", "millilitre", "millilitres", "milliliter", "milliliters"}:
        return None
    if food.get("serving_grams") is None:
        return None
    return amount * float(food["serving_grams"])


def calculate_for_food(food: dict[str, Any], amount: float, unit: str) -> dict[str, Any]:
    grams = convert_to_grams(food, amount, unit)
    result: dict[str, Any] = {"grams": round(grams, 2) if grams is not None else None, "amount": amount, "unit": unit}
    for nutrient in NUTRIENTS:
        source_key = f"{nutrient}_100g"
        result[nutrient] = round(float(food[source_key]) * grams / 100, 2) if grams is not None and food.get(source_key) is not None else None
    result["conversion_note"] = "Converted using the recorded serving weight." if grams is not None and normalize(unit) not in {"g", "gram", "grams", "100 g"} else "Calculated from grams." if grams is not None else "A safe gram conversion is not available for this unit."
    return result


def total_nutrients(items: list[dict[str, Any]]) -> dict[str, float | None]:
    totals: dict[str, float | None] = {}
    for nutrient in NUTRIENTS:
        values = [item.get(nutrient) for item in items]
        totals[nutrient] = None if any(value is None for value in values) else round(sum(values), 2)
    return totals


def category_label(category: str) -> str:
    return category.replace("_", " ").title()


def match_foods(text: str, limit: int = 5) -> list[dict[str, Any]]:
    query = normalize(text)
    if not query:
        return []
    rows = get_db().execute("SELECT * FROM foods ORDER BY LENGTH(name) DESC").fetchall()
    direct: list[dict[str, Any]] = []
    for row in rows:
        food = row_to_food(row)
        options = [food["name"], *food["aliases_list"]]
        if any(re.search(rf"\b{re.escape(normalize(option))}\b", query) for option in options if normalize(option)):
            direct.append(food)
    if direct:
        return direct[:limit]
    names = {normalize(row["name"]): row for row in rows}
    tokens = [token for token in query.split() if len(token) > 3]
    guesses: list[dict[str, Any]] = []
    for token in tokens:
        closest = difflib.get_close_matches(token, list(names), n=1, cutoff=0.78)
        if closest:
            guesses.append(row_to_food(names[closest[0]]))
    unique: dict[int, dict[str, Any]] = {food["id"]: food for food in guesses}
    return list(unique.values())[:limit]


def parse_quantity(text: str) -> tuple[float, str]:
    match = re.search(r"\b(\d+(?:\.\d+)?)\s*(kg|g|grams?|ml|millilit(?:re|er)s?)\b", text.lower())
    if not match:
        return 100.0, "g"
    amount = float(match.group(1))
    unit = match.group(2)
    if unit == "kg":
        return amount * 1000, "g"
    if unit.startswith("mill") or unit == "ml":
        return amount, "ml"
    return amount, "g"


def pretty_number(value: float | None, suffix: str = "") -> str:
    return "Not available" if value is None else f"{value:g}{suffix}"


def food_snapshot(food: dict[str, Any], amount: float = 100, unit: str = "g") -> dict[str, Any]:
    calc = calculate_for_food(food, amount, unit)
    return {"food": food["name"], **calc}


def get_setting(key: str, default: str = "") -> str:
    row = get_db().execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    get_db().execute(
        """INSERT INTO app_settings (key, value, updated_at)
        VALUES (?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP""",
        (key, value),
    )
    get_db().commit()


def mask_api_key(api_key: str) -> str:
    if len(api_key) <= 8:
        return "****"
    return f"{api_key[:4]}...{api_key[-4:]}"


def resolve_ai_config() -> tuple[str, str, str]:
    """Return (api_key, model, source) for Gemini chat."""
    model = get_setting("gemini_model") or os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL
    if get_setting("ai_disabled") == "1":
        return "", model, "none"
    saved_key = get_setting("gemini_api_key").strip()
    if saved_key:
        return saved_key, model, "saved_settings"
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key, model, "environment"
    return "", model, "none"


def get_ai_status() -> dict[str, Any]:
    api_key, model, source = resolve_ai_config()
    return {
        "configured": bool(api_key),
        "model": model,
        "source": source,
        "masked_key": mask_api_key(api_key) if api_key else "",
    }


def _find_requested_category(lower: str) -> tuple[str | None, list[str]]:
    tokens = set(lower.split())
    if "non veg" in lower or "non vegetarian" in lower or "nonveg" in tokens:
        rows = get_db().execute("SELECT name FROM foods WHERE category = 'non_vegetarian' ORDER BY name LIMIT 20").fetchall()
        return "non_vegetarian", [row["name"] for row in rows]
    if "vegetarian" in tokens or "veg" in tokens:
        rows = get_db().execute(
            "SELECT name FROM foods WHERE category != 'non_vegetarian' ORDER BY CASE WHEN category IN ('indian_lunch', 'south_indian_lunch', 'south_indian_breakfast', 'vegetable') THEN 0 ELSE 1 END, name LIMIT 20"
        ).fetchall()
        return "vegetarian", [row["name"] for row in rows]

    category_terms = {
        "fruit": "fruit", "fruits": "fruit", "vegetable": "vegetable", "vegetables": "vegetable",
        "nuts": "nuts_dry_fruits", "seeds": "seeds_sprouts", "sprouts": "seeds_sprouts", "dairy": "dairy",
        "breakfast": "south_indian_breakfast", "lunch": "indian_lunch", "dessert": "sweets_desserts",
        "sweets": "sweets_desserts", "snacks": "snacks_packaged", "snack": "snacks_packaged",
    }
    requested_category = next((category for term, category in category_terms.items() if term in lower), None)
    if requested_category and (any(word in lower for word in ("list", "show", "available", "which", "foods", "food", "ideas", "options")) or len(tokens) <= 2):
        rows = get_db().execute("SELECT name FROM foods WHERE category = ? ORDER BY name LIMIT 20", (requested_category,)).fetchall()
        return requested_category, [row["name"] for row in rows]
    return None, []


def _format_local_context(matches: list[dict[str, Any]], requested_category: str | None, category_names: list[str], amount: float, unit: str) -> str:
    sections: list[str] = []
    if requested_category:
        sections.append(f"Category '{category_label(requested_category)}' items in local DB: {', '.join(category_names) or 'None'}.")
    for food in matches:
        calc = calculate_for_food(food, amount, unit)
        sections.append(
            f"- {food['name']} (aliases: {food['aliases'] or 'none'}; category: {category_label(food['category'])}; "
            f"cuisine: {food['cuisine']}): "
            f"per {pretty_number(amount, ' ' + unit)} (grams: {pretty_number(calc['grams'], ' g')}) -> "
            f"Calories {pretty_number(calc['calories'], ' kcal')}, Protein {pretty_number(calc['protein_g'], ' g')}, "
            f"Carbs {pretty_number(calc['carbs_g'], ' g')}, Fat {pretty_number(calc['fat_g'], ' g')}, "
            f"Fibre {pretty_number(calc['fibre_g'], ' g')}. "
            f"Vitamins: {food['vitamins'] or 'Not available'}. Minerals: {food['minerals'] or 'Not available'}. "
            f"Provenance: {category_label(food['provenance_status'])} ({food['provenance_note']})."
        )
    return "\n".join(sections)


def _discover_flash_models(api_key: str) -> list[str]:
    """Query Gemini ListModels to find available generateContent Flash models."""
    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models",
        headers={"x-goog-api-key": api_key},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, ValueError):
        return []
    discovered: list[str] = []
    for item in data.get("models") or []:
        methods = item.get("supportedGenerationMethods") or []
        name = str(item.get("name", "")).removeprefix("models/")
        if "generateContent" in methods and "flash" in name.lower():
            discovered.append(name)
    # Prefer lite/stable flash models when primary is busy
    discovered.sort(key=lambda m: (0 if "lite" in m.lower() else 1, m))
    return discovered


def _call_gemini_single_model(
    contents: list[dict[str, Any]],
    api_key: str,
    model: str,
) -> str:
    safe_model = urllib.parse.quote(model or DEFAULT_GEMINI_MODEL, safe="")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{safe_model}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": GEMINI_SYSTEM_PROMPT}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 800},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        detail = ""
        try:
            detail = json.loads(body).get("error", {}).get("message", "")
        except ValueError:
            detail = body[:180]
        raise RuntimeError(detail or f"Gemini API returned HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error reaching Gemini API: {exc.reason}") from exc

    candidates = data.get("candidates") or []
    parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
    reply_text = "\n".join(str(part.get("text", "")).strip() for part in parts if part.get("text")).strip()
    if not reply_text:
        raise RuntimeError("Gemini API returned an empty response.")
    return reply_text


def _call_gemini_api(
    message: str,
    history: list[dict[str, Any]] | None,
    api_key: str,
    model: str,
    local_context: str,
) -> str:
    """Call Google Gemini generateContent REST API with automatic Flash fallback on transient errors."""
    contents: list[dict[str, Any]] = []
    for turn in (history or [])[-10:]:
        role = "model" if turn.get("role") in {"model", "assistant", "bot"} else "user"
        text = str(turn.get("text", "")).strip()
        if text:
            contents.append({"role": role, "parts": [{"text": text}]})

    user_prompt = message
    if local_context:
        user_prompt = f"Local Database Context (authoritative for matching local foods):\n{local_context}\n\nUser Question: {message}"
    contents.append({"role": "user", "parts": [{"text": user_prompt}]})

    candidates = []
    for m in [model or DEFAULT_GEMINI_MODEL, "gemini-flash-lite-latest", "gemini-2.5-flash", "gemini-2.5-flash-lite"]:
        if m and m not in candidates:
            candidates.append(m)

    last_error: RuntimeError | None = None
    tried: set[str] = set()
    for idx, candidate in enumerate(candidates):
        tried.add(candidate)
        try:
            return _call_gemini_single_model(contents, api_key, candidate)
        except RuntimeError as exc:
            last_error = exc
            msg_lower = str(exc).lower()
            is_auth_error = any(term in msg_lower for term in ("api key not valid", "permission denied", "unauthorized", "invalid argument"))
            if is_auth_error:
                raise
            if idx == 0:
                for discovered in _discover_flash_models(api_key):
                    if discovered not in tried and discovered not in candidates:
                        candidates.append(discovered)
                candidates = candidates[:6]

    assert last_error is not None
    raise last_error


def _local_chatbot_reply(
    text: str,
    lower: str,
    matches: list[dict[str, Any]],
    requested_category: str | None,
    category_names: list[str],
    amount: float,
    unit: str,
    ai_configured: bool = False,
) -> dict[str, Any]:
    if requested_category:
        names = ", ".join(category_names)
        return {"reply": f"Here are foods in {category_label(requested_category)}: {names or 'No foods are stored in this category yet.'}", "matches": [], "mode": "local"}

    if not matches:
        for key, explanation in GENERAL_KNOWLEDGE.items():
            if key in lower or (key == "balanced" and "meal" in lower):
                return {"reply": explanation, "matches": [], "mode": "local"}
        if any(word in lower for word in ("raw", "boiled", "steamed", "roasted", "fried")):
            return {"reply": "Cooking can change water content, texture and the amount of added oil. I can compare exact values only when the database has matching preparation records; I will not invent a calorie change.", "matches": [], "mode": "local"}
        hint = (
            "Live Gemini AI could not respond right now, and I could not match that to a specific food in the local database. "
            "Try asking again in a moment, or search a local food name, alias, or nutrient (protein, carbohydrates, fat, fibre, vitamins, minerals)."
            if ai_configured
            else "I could not match that to a food stored in the local database. "
            "You can add a free Gemini API key in AI settings to ask about any food or dish worldwide, "
            "or try a local food name, alias, or nutrient (protein, carbohydrates, fat, fibre, vitamins, minerals)."
        )
        return {"reply": hint, "matches": [], "mode": "local"}

    wants_compare = "compare" in lower or "versus" in lower or " vs " in f" {lower} " or ("which" in lower and len(matches) > 1)
    if wants_compare and len(matches) >= 2:
        metric = "protein_g" if "protein" in lower else "fat_g" if "fat" in lower else "carbs_g" if any(word in lower for word in ("carb", "carbohydrate")) else "calories"
        values = [(food["name"], calculate_for_food(food, amount, unit).get(metric)) for food in matches[:3]]
        available = [(name, value) for name, value in values if value is not None]
        if not available:
            result = "That comparison cannot be calculated because the requested nutrient is unavailable for these records."
        else:
            best = max(available, key=lambda pair: pair[1])
            details = "; ".join(f"{name}: {pretty_number(value, ' g' if metric != 'calories' else ' kcal')}" for name, value in values)
            result = f"For {pretty_number(amount, ' ' + unit)}, {NUTRIENT_LABELS[metric]} comparison: {details}. {best[0]} has the highest available value in this comparison."
        return {"reply": result, "matches": [food["id"] for food in matches], "mode": "local"}

    food = matches[0]
    calc = calculate_for_food(food, amount, unit)
    lines = [f"{food['name']} — {food['description']}", f"For {pretty_number(amount, ' ' + unit)} (about {pretty_number(calc['grams'], ' g')} when conversion is known):"]
    lines.append(f"Calories {pretty_number(calc['calories'], ' kcal')} · Protein {pretty_number(calc['protein_g'], ' g')} · Carbohydrates {pretty_number(calc['carbs_g'], ' g')} · Fat {pretty_number(calc['fat_g'], ' g')} · Fibre {pretty_number(calc['fibre_g'], ' g')}")
    if food["vitamins"] or food["minerals"]:
        lines.append(f"Vitamins: {food['vitamins'] or 'Not available'} · Minerals: {food['minerals'] or 'Not available'}.")
    if food["benefits"]:
        lines.append(f"General note: {food['benefits']}")
    lines.append(f"Data note: {category_label(food['provenance_status'])}. {food['provenance_note']}")
    if any(word in lower for word in ("raw", "boiled", "steamed", "roasted", "fried")):
        lines.append("Preparation note: preparation changes water content, texture and added fat. Exact preparation-specific numbers are shown only when stored.")
    return {"reply": "\n".join(lines), "matches": [food["id"]], "mode": "local"}


def chatbot_reply(message: str, history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    text = (message or "").strip()
    lower = normalize(text)
    if not lower:
        return {"reply": "Ask me about any food, dish, nutrient, category, or comparison. For example: ‘How much protein is in 100 g almonds?’", "matches": [], "mode": "local"}
    if any(word in lower.split() for word in MEDICAL_GUARDRAIL_WORDS):
        return {"reply": "I can share general food information, but I cannot diagnose, treat or cure a medical condition. For personal health advice, please ask a qualified health professional.", "matches": [], "mode": "local"}

    matches = match_foods(text, limit=5)
    requested_category, category_names = _find_requested_category(lower)
    amount, unit = parse_quantity(text)

    api_key, model, _source = resolve_ai_config()
    if api_key:
        local_context = _format_local_context(matches, requested_category, category_names, amount, unit)
        try:
            ai_reply = _call_gemini_api(text, history, api_key, model, local_context)
            return {
                "reply": ai_reply,
                "matches": [food["id"] for food in matches],
                "mode": "gemini",
                "ai_configured": True,
            }
        except RuntimeError as exc:
            fallback = _local_chatbot_reply(text, lower, matches, requested_category, category_names, amount, unit, ai_configured=True)
            fallback["warning"] = f"Live Gemini AI was unavailable ({exc}); showing local fallback."
            fallback["ai_configured"] = True
            return fallback

    local_result = _local_chatbot_reply(text, lower, matches, requested_category, category_names, amount, unit, ai_configured=False)
    local_result["ai_configured"] = False
    return local_result


def meal_to_json(meal: dict[str, Any]) -> dict[str, Any]:
    components = []
    component_calcs = []
    for name, grams in meal["components"]:
        row = get_db().execute("SELECT * FROM foods WHERE name = ? COLLATE NOCASE", (name,)).fetchone()
        if not row:
            components.append({"name": name, "grams": grams, "available": False})
            continue
        food = row_to_food(row)
        calc = calculate_for_food(food, grams, "g")
        components.append({"name": food["name"], "grams": grams, "available": True})
        component_calcs.append(calc)
    return {**{k: meal[k] for k in ("name", "cuisine", "meal_type", "diet", "description")}, "components": components, "nutrition": total_nutrients(component_calcs) if component_calcs else {nutrient: None for nutrient in NUTRIENTS}, "complete": len(component_calcs) == len(components) and all(all(calc.get(nutrient) is not None for nutrient in NUTRIENTS) for calc in component_calcs)}


@app.before_request
def before_request() -> None:
    ensure_database()


@app.context_processor
def inject_globals() -> dict[str, Any]:
    return {"category_label": category_label, "ai_status": get_ai_status()}


@app.get("/")
def dashboard():
    db = get_db()
    food_count = db.execute("SELECT COUNT(*) AS n FROM foods").fetchone()["n"]
    category_count = db.execute("SELECT COUNT(DISTINCT category) AS n FROM foods").fetchone()["n"]
    today = date.today().isoformat()
    tracked_count = db.execute("SELECT COUNT(*) AS n FROM tracked_foods WHERE tracked_date = ?", (today,)).fetchone()["n"]
    recent = db.execute("""SELECT t.*, f.name FROM tracked_foods t JOIN foods f ON f.id=t.food_id WHERE t.tracked_date=? ORDER BY t.id DESC LIMIT 5""", (today,)).fetchall()
    return render_template("dashboard.html", active="dashboard", food_count=food_count, category_count=category_count, tracked_count=tracked_count, recent=[dict(row) for row in recent])


@app.get("/calorie-calculator")
def calorie_calculator():
    return render_template("calorie_calculator.html", active="calculator")


@app.get("/nutrition-checker")
def nutrition_checker():
    return render_template("nutrition_checker.html", active="checker")


@app.get("/meal-suggestions")
def meal_suggestions():
    return render_template("meal_suggestions.html", active="meals")


@app.get("/food-database")
def food_database():
    categories = [row["category"] for row in get_db().execute("SELECT DISTINCT category FROM foods ORDER BY category").fetchall()]
    return render_template("food_database.html", active="database", categories=categories)


@app.get("/daily-tracker")
def daily_tracker():
    return render_template("daily_tracker.html", active="tracker", today=date.today().isoformat())


@app.get("/chatbot")
def chatbot():
    return render_template("chatbot.html", active="chatbot")


@app.get("/quiz")
def quiz():
    return render_template("quiz.html", active="quiz")


@app.get("/api/foods")
def api_foods():
    query = normalize(request.args.get("q", ""))
    category = request.args.get("category", "").strip()
    limit = min(max(int(request.args.get("limit", 100)), 1), 300)
    clauses, params = [], []
    if query:
        pattern = f"%{query}%"
        clauses.append("(LOWER(name) LIKE ? OR LOWER(aliases) LIKE ? OR LOWER(description) LIKE ?)")
        params.extend([pattern, pattern, pattern])
    if category:
        clauses.append("category = ?")
        params.append(category)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = get_db().execute(f"SELECT * FROM foods {where} ORDER BY name LIMIT ?", (*params, limit)).fetchall()
    return jsonify({"foods": [row_to_food(row) for row in rows], "count": len(rows)})


@app.get("/api/foods/<int:food_id>")
def api_food(food_id: int):
    food = fetch_food(food_id)
    return (jsonify(food), 200) if food else (jsonify({"error": "Food not found"}), 404)


def validate_food_payload(payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    name = str(payload.get("name", "")).strip()
    category = str(payload.get("category", "custom")).strip() or "custom"
    if len(name) < 2:
        return None, "Food name must contain at least two characters."
    values = {}
    for key in ("calories_100g", "protein_g_100g", "carbs_g_100g", "fat_g_100g", "fibre_g_100g", "serving_grams"):
        if payload.get(key) in (None, ""):
            values[key] = None
        else:
            values[key] = _float_or_none(payload.get(key))
            if values[key] is None or values[key] < 0:
                return None, f"{key} must be a non-negative number or blank."
    return {
        "name": name, "aliases": str(payload.get("aliases", "")).strip(), "category": category,
        "cuisine": str(payload.get("cuisine", "User added")).strip() or "User added",
        "description": str(payload.get("description", "User-added food record.")).strip(),
        **values,
        "vitamins": str(payload.get("vitamins", "")).strip(), "minerals": str(payload.get("minerals", "")).strip(),
        "benefits": str(payload.get("benefits", "")).strip(), "default_unit": str(payload.get("default_unit", "100 g")).strip() or "100 g",
    }, None


@app.post("/api/foods")
def api_create_food():
    payload, error = validate_food_payload(request.get_json(silent=True) or {})
    if error:
        return jsonify({"error": error}), 400
    try:
        cursor = get_db().execute(
            """INSERT INTO foods (name, aliases, category, cuisine, description, calories_100g, protein_g_100g, carbs_g_100g, fat_g_100g, fibre_g_100g, vitamins, minerals, benefits, serving_grams, default_unit, provenance_status, provenance_note, is_custom) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'user_added', 'Entered by the user; verify values with the product label or a trusted reference.', 1)""",
            (payload["name"], payload["aliases"], payload["category"], payload["cuisine"], payload["description"], payload["calories_100g"], payload["protein_g_100g"], payload["carbs_g_100g"], payload["fat_g_100g"], payload["fibre_g_100g"], payload["vitamins"], payload["minerals"], payload["benefits"], payload["serving_grams"], payload["default_unit"]),
        )
        get_db().commit()
        return jsonify(fetch_food(cursor.lastrowid)), 201
    except sqlite3.IntegrityError:
        return jsonify({"error": "A food with that name already exists."}), 409


@app.put("/api/foods/<int:food_id>")
def api_update_food(food_id: int):
    current = fetch_food(food_id)
    if not current or not current["is_custom"]:
        return jsonify({"error": "Only user-added foods can be edited."}), 403
    payload, error = validate_food_payload(request.get_json(silent=True) or {})
    if error:
        return jsonify({"error": error}), 400
    get_db().execute(
        """UPDATE foods SET name=?, aliases=?, category=?, cuisine=?, description=?, calories_100g=?, protein_g_100g=?, carbs_g_100g=?, fat_g_100g=?, fibre_g_100g=?, vitamins=?, minerals=?, benefits=?, serving_grams=?, default_unit=? WHERE id=?""",
        (payload["name"], payload["aliases"], payload["category"], payload["cuisine"], payload["description"], payload["calories_100g"], payload["protein_g_100g"], payload["carbs_g_100g"], payload["fat_g_100g"], payload["fibre_g_100g"], payload["vitamins"], payload["minerals"], payload["benefits"], payload["serving_grams"], payload["default_unit"], food_id),
    )
    get_db().commit()
    return jsonify(fetch_food(food_id))


@app.post("/api/calculator")
def api_calculator():
    payload = request.get_json(silent=True) or {}
    calculations = []
    for item in payload.get("items", []):
        food = fetch_food(int(item.get("food_id", 0)))
        if not food:
            continue
        amount = _float_or_none(item.get("amount")) or 0
        unit = str(item.get("unit", "g"))
        calculations.append({"food": food, "calculation": calculate_for_food(food, amount, unit)})
    return jsonify({"items": calculations, "totals": total_nutrients([item["calculation"] for item in calculations])})


@app.get("/api/meals")
def api_meals():
    meals = [meal_to_json(meal) for meal in MEALS]
    cuisine = request.args.get("cuisine", "").strip().lower()
    meal_type = request.args.get("meal_type", "").strip().lower()
    if cuisine:
        meals = [meal for meal in meals if meal["cuisine"].lower() == cuisine]
    if meal_type:
        meals = [meal for meal in meals if meal["meal_type"].lower() == meal_type]
    return jsonify({"meals": meals})


@app.get("/api/tracker")
def api_tracker_get():
    tracked_date = request.args.get("date", date.today().isoformat())
    rows = get_db().execute("""SELECT t.*, f.name, f.calories_100g, f.protein_g_100g, f.carbs_g_100g, f.fat_g_100g, f.fibre_g_100g, f.serving_grams FROM tracked_foods t JOIN foods f ON f.id=t.food_id WHERE tracked_date=? ORDER BY t.id""", (tracked_date,)).fetchall()
    entries = []
    for row in rows:
        item = dict(row)
        food = fetch_food(item["food_id"])
        item["calculation"] = calculate_for_food(food, item["amount"], item["unit"]) if food else {nutrient: None for nutrient in NUTRIENTS}
        entries.append(item)
    totals = total_nutrients([entry["calculation"] for entry in entries])
    return jsonify({"date": tracked_date, "entries": entries, "totals": totals})


@app.post("/api/tracker")
def api_tracker_add():
    payload = request.get_json(silent=True) or {}
    food = fetch_food(int(payload.get("food_id", 0)))
    amount = _float_or_none(payload.get("amount"))
    unit = str(payload.get("unit", "g"))
    meal_type = str(payload.get("meal_type", "Breakfast"))
    tracked_date = str(payload.get("date", date.today().isoformat()))
    if not food or amount is None or amount <= 0:
        return jsonify({"error": "Choose a food and enter a positive quantity."}), 400
    if meal_type not in {"Breakfast", "Lunch", "Snack", "Dinner"}:
        return jsonify({"error": "Meal type is not supported."}), 400
    grams = convert_to_grams(food, amount, unit)
    cursor = get_db().execute("INSERT INTO tracked_foods (tracked_date, meal_type, food_id, amount, unit, grams) VALUES (?, ?, ?, ?, ?, ?)", (tracked_date, meal_type, food["id"], amount, unit, grams))
    get_db().commit()
    return jsonify({"id": cursor.lastrowid}), 201


@app.delete("/api/tracker/<int:entry_id>")
def api_tracker_delete(entry_id: int):
    cursor = get_db().execute("DELETE FROM tracked_foods WHERE id=?", (entry_id,))
    get_db().commit()
    return jsonify({"deleted": cursor.rowcount == 1})


@app.post("/api/chat")
def api_chat():
    payload = request.get_json(silent=True) or {}
    history = payload.get("history") if isinstance(payload.get("history"), list) else None
    return jsonify(chatbot_reply(str(payload.get("message", "")), history=history))


@app.get("/api/chat/config")
def api_chat_config_get():
    return jsonify(get_ai_status())


@app.post("/api/chat/config")
def api_chat_config_post():
    payload = request.get_json(silent=True) or {}
    model = str(payload.get("model", "")).strip() or DEFAULT_GEMINI_MODEL
    if not re.fullmatch(r"[A-Za-z0-9._-]+", model):
        return jsonify({"error": "Invalid Gemini model name."}), 400
    set_setting("gemini_model", model)

    if payload.get("clear_key"):
        set_setting("gemini_api_key", "")
        set_setting("ai_disabled", "1")
    elif "api_key" in payload:
        api_key = str(payload.get("api_key", "")).strip()
        if len(api_key) < 10:
            return jsonify({"error": "Please enter a valid Gemini API key."}), 400
        set_setting("gemini_api_key", api_key)
        set_setting("ai_disabled", "0")

    return jsonify(get_ai_status())


@app.get("/api/quiz")
def api_quiz():
    safe_questions = [{key: value for key, value in question.items() if key != "answer"} for question in QUIZ]
    return jsonify({"questions": safe_questions})


@app.post("/api/quiz/check")
def api_quiz_check():
    payload = request.get_json(silent=True) or {}
    answers = payload.get("answers", [])
    score = 0
    results = []
    for index, question in enumerate(QUIZ):
        answer = answers[index] if index < len(answers) else None
        correct = answer == question["answer"]
        score += int(correct)
        results.append({"correct": correct, "answer": question["answer"], "explanation": question["explanation"]})
    return jsonify({"score": score, "total": len(QUIZ), "results": results})


if __name__ == "__main__":
    initialize_database()
    app.run(host="127.0.0.1", port=5000, debug=True)

