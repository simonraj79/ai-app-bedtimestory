"""Sign-in: who is let in, who is refused, and what is stored.

This is the part that cannot be tried on a Vercel preview, because Google
accepts sign-in only from the live address. The stand-in for Google lives in
conftest.py. Everything after Google's answer is the app's own code.
"""
import pytest

from tests.api.conftest import TEST_CLIENT_ID

PLEASE_SIGN_IN = "Please sign in with Google."
SIGN_IN_AGAIN = "Your sign-in has expired. Please sign in again."

# Every route that holds someone's data. A new route that is left open should
# be added here, and will then fail until it asks for a sign-in.
PROTECTED = [
    ("GET", "/api/history"),
    ("GET", "/api/stories"),
    ("GET", "/api/me/stats"),
    ("GET", "/api/admin/usage"),
    ("POST", "/api/ask"),
    ("POST", "/api/story"),
]
BODIES = {
    "/api/ask": {"question": "Why is the sky blue?"},
    "/api/story": {"child_name": "Maya", "theme": "a sleepy dragon"},
}


def call(client, method, path, headers=None):
    return client.request(method, path, headers=headers, json=BODIES.get(path))


@pytest.mark.parametrize("method, path", PROTECTED)
def test_a_call_with_no_sign_in_is_refused(client, google, gemini, db, method, path):
    response = call(client, method, path)

    assert response.status_code == 401
    assert response.json() == {"detail": PLEASE_SIGN_IN}
    # Refused at the door: Google was not asked, Gemini was not called, and
    # nothing was written.
    assert google.audiences == []
    assert gemini.calls == []
    assert db.count("users") == 0


@pytest.mark.parametrize("method, path", PROTECTED)
def test_a_token_google_did_not_issue_is_refused(client, gemini, db, method, path):
    response = call(client, method, path, {"Authorization": "Bearer made-up-by-a-stranger"})

    assert response.status_code == 401
    assert response.json() == {"detail": SIGN_IN_AGAIN}
    assert gemini.calls == []
    assert db.count("users") == 0


def test_a_header_that_is_not_a_bearer_token_is_refused(client, google):
    response = client.get("/api/stories", headers={"Authorization": "Basic c29tZW9uZTpzZWNyZXQ="})

    assert response.status_code == 401
    assert response.json() == {"detail": PLEASE_SIGN_IN}
    assert google.audiences == []


def test_an_address_google_has_not_verified_is_refused(client, google, db):
    headers = google.sign_in("someone@example.test", verified=False)

    response = client.get("/api/stories", headers=headers)

    assert response.status_code == 401
    assert response.json() == {"detail": SIGN_IN_AGAIN}
    assert db.count("users") == 0


def test_google_being_unreachable_is_not_reported_as_a_bad_sign_in(client, google):
    headers = google.sign_in("someone@example.test")
    google.unreachable = True

    response = client.get("/api/stories", headers=headers)

    # 502, not 401: telling someone with a good sign-in to sign in again would
    # send them round in a circle.
    assert response.status_code == 502
    assert "Could not reach Google" in response.json()["detail"]


def test_the_token_is_checked_against_this_apps_own_client_id(client, google):
    client.get("/api/stories", headers=google.sign_in("someone@example.test"))

    # A token issued for some other app must not open this one. Google enforces
    # that only if the app asks about the right client ID.
    assert google.audiences == [TEST_CLIENT_ID]


def test_a_good_sign_in_is_let_in_and_recorded(client, google, db):
    response = client.get("/api/stories", headers=google.sign_in("maya.parent@example.test", "Maya's Parent"))

    assert response.status_code == 200
    assert response.json() == []
    users = db.rows("SELECT email, name FROM users")
    assert users == [{"email": "maya.parent@example.test", "name": "Maya's Parent"}]
    assert db.count("sign_ins") == 1


def test_many_calls_with_one_token_are_one_person_and_one_sign_in(client, google, db):
    headers = google.sign_in("someone@example.test")

    for _ in range(3):
        assert client.get("/api/stories", headers=headers).status_code == 200

    assert db.count("users") == 1
    assert db.count("sign_ins") == 1


def test_signing_in_again_later_is_the_same_person_and_a_second_sign_in(client, google, db):
    first = google.sign_in("someone@example.test", iat=1_800_000_000)
    second = google.sign_in("someone@example.test", iat=1_800_003_600)

    client.get("/api/stories", headers=first)
    client.get("/api/stories", headers=second)

    assert db.count("users") == 1
    assert db.count("sign_ins") == 2


def test_a_changed_email_address_is_still_the_same_person(client, google, db):
    # Google's `sub` stays the same for the life of an account. The address can
    # change. Stories must follow the person, not the address.
    before = google.sign_in("old.name@example.test", sub="google-account-42")
    after = google.sign_in("new.name@example.test", sub="google-account-42", iat=1_800_003_600)

    client.post("/api/story", headers=before, json=BODIES["/api/story"])
    stories = client.get("/api/stories", headers=after).json()

    assert db.rows("SELECT email FROM users") == [{"email": "new.name@example.test"}]
    assert len(stories) == 1
