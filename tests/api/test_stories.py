"""The bedtime-story routes, for someone who is signed in."""
import pytest

MAYA = {"child_name": "Maya", "theme": "a sleepy dragon who lost his slippers", "length": "short"}


@pytest.fixture
def parent(google):
    return google.sign_in("parent@example.test", "A Parent")


def test_a_story_is_written_saved_and_returned(client, gemini, db, parent):
    response = client.post("/api/story", headers=parent, json=MAYA)

    assert response.status_code == 200
    body = response.json()
    assert body["story"] == gemini.reply
    assert len(body["history"]) == 1
    saved = body["history"][0]
    assert saved["child_name"] == "Maya"
    assert saved["theme"] == MAYA["theme"]
    assert saved["story"] == gemini.reply
    assert saved["model_name"] == "stand-in-model"
    # The statistics are worked out when the story is saved, not left blank.
    assert saved["word_count"] > 0
    assert saved["sentence_count"] > 0
    assert saved["genre"]
    assert db.count("stories") == 1


def test_the_request_to_gemini_carries_the_name_the_theme_and_the_key(client, gemini, parent):
    client.post("/api/story", headers=parent, json=MAYA)

    assert len(gemini.calls) == 1
    sent = gemini.calls[0]
    assert sent["method"] == "POST"
    assert sent["url"].endswith("/models/stand-in-model:generateContent")
    # The key travels in a header, never in the address, where it would be logged.
    assert sent["headers"] == {"x-goog-api-key": "stand-in-key"}
    assert "stand-in-key" not in sent["url"]
    message = sent["json"]["contents"][0]["parts"][0]["text"]
    assert '"Maya"' in message
    assert f'"{MAYA["theme"]}"' in message
    assert "about 120 words" in sent["json"]["systemInstruction"]["parts"][0]["text"]


@pytest.mark.parametrize("change, status, detail", [
    ({"child_name": "   "}, 400, "Please enter the child's name."),
    ({"theme": "   "}, 400, "Please say what the story is about."),
    ({"length": "epic"}, 400, "Unknown story length."),
])
def test_a_form_that_is_not_filled_in_properly_is_turned_back(client, gemini, db, parent, change, status, detail):
    response = client.post("/api/story", headers=parent, json={**MAYA, **change})

    assert response.status_code == status
    assert response.json() == {"detail": detail}
    assert gemini.calls == []
    assert db.count("stories") == 0


@pytest.mark.parametrize("change", [{"child_name": "M" * 61}, {"theme": "t" * 201}])
def test_overlong_input_is_refused_before_it_costs_anything(client, gemini, db, parent, change):
    response = client.post("/api/story", headers=parent, json={**MAYA, **change})

    assert response.status_code == 422
    assert gemini.calls == []
    assert db.count("stories") == 0


def test_one_person_cannot_read_another_persons_stories(client, google, parent):
    stranger = google.sign_in("stranger@example.test", "A Stranger")
    client.post("/api/story", headers=parent, json=MAYA)

    assert len(client.get("/api/stories", headers=parent).json()) == 1
    assert client.get("/api/stories", headers=stranger).json() == []
    assert client.get("/api/me/stats", headers=stranger).json()["stories"] == 0


def test_when_gemini_is_busy_the_reader_is_asked_to_wait_and_nothing_is_saved(client, gemini, db, parent):
    gemini.status = 429

    response = client.post("/api/story", headers=parent, json=MAYA)

    assert response.status_code == 429
    assert response.json() == {"detail": "Too many stories at once. Wait a moment and try again."}
    assert db.count("stories") == 0


def test_when_gemini_cannot_be_reached_it_is_a_502_and_nothing_is_saved(client, gemini, db, parent):
    gemini.down = True

    response = client.post("/api/story", headers=parent, json=MAYA)

    assert response.status_code == 502
    assert response.json() == {"detail": "Gemini is not reachable."}
    assert db.count("stories") == 0


def test_the_list_shows_the_last_ten_but_the_totals_count_them_all(client, parent):
    for night in range(11):
        client.post("/api/story", headers=parent, json={**MAYA, "theme": f"night {night}"})

    stories = client.get("/api/stories", headers=parent).json()
    stats = client.get("/api/me/stats", headers=parent).json()

    assert len(stories) == 10
    assert stories[0]["theme"] == "night 10"  # newest first
    assert stats["stories"] == 11
    assert stats["children"] == [{"child_name": "Maya", "stories": 11}]
    assert len(stats["series"]) == 11
    assert stats["series"][-1]["theme"] == "night 10"  # oldest first, for the chart


def test_someone_with_no_stories_yet_sees_zeros_not_an_error(client, parent):
    stats = client.get("/api/me/stats", headers=parent).json()

    assert stats["stories"] == 0
    assert stats["words"] == 0
    assert stats["avg_words"] is None
    assert stats["genres"] == []
    assert stats["is_admin"] is False
