import pytest

import app as nutribot


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(nutribot, "INSTANCE_DIR", tmp_path)
    monkeypatch.setattr(nutribot, "DB_PATH", tmp_path / "nutribot.db")
    nutribot.initialize_database(force=True)
    nutribot.app.config.update(TESTING=True)
    with nutribot.app.test_client() as test_client:
        yield test_client


def test_all_eight_pages_render(client):
    paths = ["/", "/calorie-calculator", "/nutrition-checker", "/meal-suggestions", "/food-database", "/daily-tracker", "/chatbot", "/quiz"]
    for path in paths:
        response = client.get(path)
        assert response.status_code == 200, path
        assert b"NutriBot" in response.data


def test_food_search_and_missing_value_are_explicit(client):
    response = client.get("/api/foods?q=fish")
    assert response.status_code == 200
    fish = response.get_json()["foods"][0]
    assert fish["provenance_status"] == "missing"
    assert fish["calories_100g"] is None


def test_calculator_uses_real_portion_math(client):
    foods = client.get("/api/foods?q=banana").get_json()["foods"]
    banana = foods[0]
    response = client.post("/api/calculator", json={"items": [{"food_id": banana["id"], "amount": 118, "unit": "g"}]})
    assert response.status_code == 200
    assert response.get_json()["totals"]["calories"] == 105.02


def test_tracker_persists_entry_and_chatbot_reads_food(client):
    banana = client.get("/api/foods?q=banana").get_json()["foods"][0]
    saved = client.post("/api/tracker", json={"date": "2026-11-25", "food_id": banana["id"], "meal_type": "Breakfast", "amount": 1, "unit": "piece"})
    assert saved.status_code == 201
    tracker = client.get("/api/tracker?date=2026-11-25").get_json()
    assert tracker["entries"][0]["name"] == "Banana"
    chat = client.post("/api/chat", json={"message": "How many calories are in banana?"}).get_json()
    assert "Banana" in chat["reply"]
    assert chat["mode"] == "local"


def test_chat_config_saves_masks_and_clears_key(client):
    initial = client.get("/api/chat/config").get_json()
    assert initial["configured"] is False

    saved = client.post("/api/chat/config", json={"api_key": "AIzaSyTestKey123456", "model": "gemini-flash-latest"})
    assert saved.status_code == 200
    data = saved.get_json()
    assert data["configured"] is True
    assert data["masked_key"] == "AIza...3456"
    assert "AIzaSyTestKey123456" not in str(data)

    cleared = client.post("/api/chat/config", json={"clear_key": True})
    assert cleared.status_code == 200
    assert cleared.get_json()["configured"] is False


def test_hybrid_gemini_answers_any_food_and_grounds_local_db(client, monkeypatch):
    client.post("/api/chat/config", json={"api_key": "AIzaSyTestKey123456", "model": "gemini-flash-latest"})
    captured = {}

    def fake_gemini(message, history, api_key, model, local_context):
        captured["message"] = message
        captured["history"] = history
        captured["api_key"] = api_key
        captured["model"] = model
        captured["local_context"] = local_context
        return "Chicken shawarma wrap typically has around 450-600 kcal depending on portion and sauce."

    monkeypatch.setattr(nutribot, "_call_gemini_api", fake_gemini)

    res = client.post(
        "/api/chat",
        json={
            "message": "How many calories in chicken shawarma wrap and banana?",
            "history": [{"role": "user", "text": "Hi"}],
        },
    )
    assert res.status_code == 200
    payload = res.get_json()
    assert payload["mode"] == "gemini"
    assert "shawarma" in payload["reply"].lower()
    assert "Banana" in captured["local_context"]
    assert captured["history"] == [{"role": "user", "text": "Hi"}]


def test_hybrid_gemini_falls_back_cleanly_on_error(client, monkeypatch):
    client.post("/api/chat/config", json={"api_key": "AIzaSyTestKey123456"})

    def failing_gemini(*_args, **_kwargs):
        raise RuntimeError("Quota exceeded")

    monkeypatch.setattr(nutribot, "_call_gemini_api", failing_gemini)

    res = client.post("/api/chat", json={"message": "Tell me about banana"})
    assert res.status_code == 200
    payload = res.get_json()
    assert payload["mode"] == "local"
    assert "Banana" in payload["reply"]
    assert "Quota exceeded" in payload["warning"]


def test_local_veg_food_query_and_gemini_model_fallback(client, monkeypatch):
    veg_res = client.post("/api/chat", json={"message": "veg food"})
    assert veg_res.status_code == 200
    assert "Vegetarian" in veg_res.get_json()["reply"]

    client.post("/api/chat/config", json={"api_key": "AIzaSyTestKey123456", "model": "gemini-flash-latest"})
    attempts = []

    def flaky_single_model(_contents, _api_key, model):
        attempts.append(model)
        if model == "gemini-flash-latest":
            raise RuntimeError("This model is currently experiencing high demand.")
        return "Here are some great vegetarian Indian dishes like Dal Tadka, Rajma, and Paneer."

    monkeypatch.setattr(nutribot, "_call_gemini_single_model", flaky_single_model)
    monkeypatch.setattr(nutribot, "_discover_flash_models", lambda _key: [])

    res = client.post("/api/chat", json={"message": "veg food"})
    assert res.status_code == 200
    payload = res.get_json()
    assert payload["mode"] == "gemini"
    assert attempts == ["gemini-flash-latest", "gemini-flash-lite-latest"]
    assert "Dal Tadka" in payload["reply"]

