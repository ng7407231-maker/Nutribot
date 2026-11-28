# NutriBot AI — Offline Nutrition Knowledge System

NutriBot is a small, runnable full-stack Flask project for exploring food nutrition, calculating portions, tracking meals and asking questions through a local rule-based chatbot. It is designed for a college mini-project and works without paid APIs, API keys, or external AI services.

## Features

- Eight responsive pages: dashboard, calorie calculator, nutrition checker, meal suggestions, food database, daily tracker, chatbot and quiz.
- Flask + SQLite backend with JSON API endpoints.
- Seeded Indian, South Indian, regional, international, snack, dessert, dairy, nut, seed and non-vegetarian food records.
- Search, aliases, category filters, food comparison, custom-food entry and persistent tracker history.
- Offline rule matching for nutrition questions, comparisons, category lists, nutrient education and preparation guidance.
- Optional **Hybrid Gemini AI + Local DB** chatbot mode: keep working offline, or add a free Google AI Studio Gemini API key (via the Chatbot **AI settings** UI, `.env`, or `GEMINI_API_KEY`) to answer questions about *any* food or dish worldwide while still grounding answers in local SQLite records.
- Provenance status and notes on every food record. Missing nutrition values remain unavailable instead of being treated as zero.
- No runtime CDN, external image or network dependency. Food artwork is made with local CSS/emoji illustrations.

## Run on Windows

1. Install Python 3.11 or newer.
2. Open this folder in VS Code.
3. Double-click `setup.bat` once.
4. Double-click `run.bat`, or run `venv\\Scripts\\activate` followed by `python app.py`.
5. Open http://127.0.0.1:5000 in a browser.

## Run on macOS/Linux

```bash
chmod +x setup.sh run.sh
./setup.sh
./run.sh
```

Then open http://127.0.0.1:5000.

## Manual setup

```bash
python -m venv venv
# Windows: venv\\Scripts\\activate
# macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
python seed_db.py
python app.py
```

The SQLite file is created at `instance/nutribot.db`. Delete that file only if you intentionally want to reset local data; the next start will seed it again.

## Hybrid Gemini AI Chat (Optional)

By default, NutriBot runs completely offline using `instance/nutribot.db`. To let NutriBot answer **any** food, dish, or nutrition question worldwide:

1. Get a free API key from [Google AI Studio](https://aistudio.google.com/apikey).
2. Open **NutriBot chat** → click **AI settings** → paste your key and click **Save AI Settings** (stored locally in `instance/nutribot.db`), **or** create a `.env` file in the project root:

```env
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-flash-latest
```

When enabled, NutriBot still checks your local SQLite records first and passes matching nutrition facts & provenance to Gemini for grounded answers.

## Data and provenance

The included starter dataset is intended for education and application demonstration. Values are approximate reference values and are not a substitute for a product label, dietitian or a verified clinical nutrition source. The dataset intentionally distinguishes `starter_reference`, `recipe_estimate` and `missing` records. Each row includes a provenance note so the UI can show what is known and what still needs verification. Blank nutrients are rendered as “Not available”; they are never silently changed to zero.

To add data, edit `data/foods.csv` and run `python seed_db.py --reset`, or add a custom food from the Food Database page. Custom foods are stored persistently in SQLite.

## Test

```bash
pip install -r requirements.txt
pytest -q
```

## Safety note

NutriBot provides general food information only. It does not diagnose, treat or cure medical conditions. Users with allergies, medical conditions, or special dietary needs should ask a qualified health professional.

