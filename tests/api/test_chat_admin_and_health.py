"""The chat routes, the owner's usage page, and the open routes."""
from tests.api.conftest import ADMIN_EMAIL


# --- Chat --------------------------------------------------------------------

def test_a_question_is_answered_saved_and_returned(client, google, gemini, db):
    gemini.reply = "Because air scatters blue light more than red."
    headers = google.sign_in("asker@example.test")

    response = client.post("/api/ask", headers=headers, json={"question": "  Why is the sky blue?  "})

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == gemini.reply
    assert [(row["question"], row["answer"]) for row in body["history"]] == [
        ("Why is the sky blue?", gemini.reply)
    ]
    assert db.count("interactions") == 1


def test_an_empty_question_is_turned_back(client, google, gemini, db):
    response = client.post("/api/ask", headers=google.sign_in("asker@example.test"), json={"question": "   "})

    assert response.status_code == 400
    assert response.json() == {"detail": "Please enter a question."}
    assert gemini.calls == []
    assert db.count("interactions") == 0


def test_one_person_cannot_read_another_persons_questions(client, google):
    asker = google.sign_in("asker@example.test")
    stranger = google.sign_in("stranger@example.test")
    client.post("/api/ask", headers=asker, json={"question": "Why is the sky blue?"})

    assert len(client.get("/api/history", headers=asker).json()) == 1
    assert client.get("/api/history", headers=stranger).json() == []


# --- The owner's usage page --------------------------------------------------

def test_the_usage_page_is_closed_to_everyone_but_the_owner(client, google):
    response = client.get("/api/admin/usage", headers=google.sign_in("someone@example.test"))

    assert response.status_code == 403
    assert response.json() == {"detail": "Not authorised."}


def test_the_owner_sees_everyones_usage(client, google):
    parent = google.sign_in("parent@example.test", "A Parent")
    client.post("/api/story", headers=parent, json={"child_name": "Maya", "theme": "a sleepy dragon"})
    client.post("/api/ask", headers=parent, json={"question": "Why is the sky blue?"})

    response = client.get("/api/admin/usage", headers=google.sign_in(ADMIN_EMAIL, "The Owner"))

    assert response.status_code == 200
    usage = response.json()
    assert usage["totals"] == {"users": 2, "sign_ins": 2, "stories": 1, "questions": 1}
    by_email = {user["email"]: user for user in usage["users"]}
    assert by_email["parent@example.test"]["stories"] == 1
    assert by_email["parent@example.test"]["questions"] == 1
    assert by_email[ADMIN_EMAIL]["stories"] == 0
    assert len(usage["daily"]) == 14
    assert {action["kind"] for action in usage["recent"]} == {"story", "question"}


def test_only_the_owner_is_told_they_are_the_owner(client, google):
    someone = client.get("/api/me/stats", headers=google.sign_in("someone@example.test")).json()
    owner = client.get("/api/me/stats", headers=google.sign_in(ADMIN_EMAIL)).json()

    assert someone["is_admin"] is False
    assert owner["is_admin"] is True


# --- Open routes -------------------------------------------------------------

def test_the_root_says_it_is_up_and_nothing_more(client):
    response = client.get("/api/")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_the_health_check_reports_both_services(client, gemini):
    assert client.get("/api/healthz").json() == {"gemini": True, "postgres": True}
    # It needs no sign-in, so the answer is kept for a minute. A second call
    # must not become a second call to Gemini.
    client.get("/api/healthz")
    assert len(gemini.calls) == 1


def test_the_health_check_says_so_when_gemini_is_down(client, gemini):
    gemini.down = True

    assert client.get("/api/healthz").json() == {"gemini": False, "postgres": True}


def test_routes_exist_only_under_api_as_on_vercel(client, google):
    headers = google.sign_in("someone@example.test")

    assert client.get("/stories", headers=headers).status_code == 404
    assert client.get("/api/nothing-here", headers=headers).status_code == 404


def test_no_route_catalogue_is_published(client):
    for path in ("/api/docs", "/api/redoc", "/api/openapi.json", "/docs", "/openapi.json"):
        assert client.get(path).status_code == 404, path
