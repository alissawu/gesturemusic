"""Tests for the frame and session-stop API. The ML client is faked."""

# pylint: disable=redefined-outer-name,too-few-public-methods

import uuid

import pytest
import requests

import app as web_app

SESSION_ID = str(uuid.uuid4())
FRAME = {
    "session_id": SESSION_ID,
    "image": "aGVsbG8=",
    "key": "C",
    "scale": "major",
    "chord_hand": "Left",
}


class FakeResponse:
    """Just enough of requests.Response for the app."""

    def __init__(self, status_code=200, body=None, bad_json=False):
        self.status_code = status_code
        self.ok = status_code < 400
        self.body = body
        self.bad_json = bad_json

    def json(self):
        """Return the body, or fail like requests does on invalid JSON."""
        if self.bad_json:
            raise ValueError("not json")
        return self.body


@pytest.fixture
def ml(monkeypatch):
    """Records ML client calls. Set ml.response or ml.error to control the reply."""

    class Fake:
        """The fake ML client."""

        response = FakeResponse(body={"left": {"degree": None}})
        error = None
        calls = []

    def fake_post(url, json, timeout):
        Fake.calls.append({"url": url, "json": json, "timeout": timeout})
        if Fake.error:
            raise Fake.error
        return Fake.response

    Fake.calls = []
    monkeypatch.setattr(web_app.requests, "post", fake_post)
    return Fake


def test_frame_is_forwarded(client, ml):
    """A valid frame goes to /analyze and the ML reply comes back."""
    response = client.post("/api/frame", json=FRAME)
    assert response.status_code == 200
    assert response.get_json() == {"left": {"degree": None}}
    (call,) = ml.calls
    assert call["url"] == "http://localhost:5001/analyze"
    assert call["json"] == FRAME
    assert call["timeout"] == web_app.ML_CLIENT_TIMEOUT


def test_chord_hand_defaults_to_left(client, ml):
    """Leaving out chord_hand means the left hand plays chords."""
    body = {k: v for k, v in FRAME.items() if k != "chord_hand"}
    client.post("/api/frame", json=body)
    assert ml.calls[0]["json"]["chord_hand"] == "Left"


def test_session_id_is_normalized(client, ml):
    """An uppercase UUID is passed on in the standard lowercase form."""
    client.post("/api/frame", json={**FRAME, "session_id": SESSION_ID.upper()})
    assert ml.calls[0]["json"]["session_id"] == SESSION_ID


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"session_id": None}, "A nonempty session_id is required."),
        ({"session_id": "  "}, "A nonempty session_id is required."),
        ({"session_id": "not-a-uuid"}, "Invalid session_id."),
        ({"image": ""}, "A nonempty image is required."),
        ({"image": 5}, "A nonempty image is required."),
        ({"key": "H"}, "Unsupported key."),
        ({"key": None}, "Unsupported key."),
        ({"scale": "lydian"}, "Unsupported scale."),
        ({"chord_hand": "Both"}, "Unsupported chord hand."),
    ],
)
def test_bad_frames_are_rejected(client, ml, overrides, message):
    """Bad frames get a 400 and never reach the ML client."""
    response = client.post("/api/frame", json={**FRAME, **overrides})
    assert response.status_code == 400
    assert response.get_json() == {"error": message}
    assert not ml.calls


@pytest.mark.parametrize("path", ["/api/frame", "/api/session/stop"])
@pytest.mark.parametrize("body", [None, [1, 2], "text"])
def test_body_must_be_an_object(client, ml, path, body):
    """Missing or non-object JSON bodies are rejected."""
    response = client.post(path, json=body)
    assert response.status_code == 400
    assert response.get_json() == {"error": "Request body must be a JSON object."}
    assert not ml.calls


@pytest.mark.parametrize(
    "error, status",
    [
        (requests.Timeout(), 504),
        (requests.ConnectionError(), 503),
        (requests.RequestException(), 502),
    ],
)
def test_ml_client_unreachable(client, ml, error, status):
    """Network problems with the ML client map to gateway errors."""
    ml.error = error
    assert client.post("/api/frame", json=FRAME).status_code == status


@pytest.mark.parametrize(
    "response, status",
    [
        (FakeResponse(400, {"error": "bad image"}), 400),
        (FakeResponse(500, {"error": "boom"}), 502),
        (FakeResponse(200, bad_json=True), 502),
        (FakeResponse(200, ["not", "an", "object"]), 502),
    ],
)
def test_bad_ml_responses(client, ml, response, status):
    """ML errors and malformed replies don't leak through as 200s."""
    ml.response = response
    assert client.post("/api/frame", json=FRAME).status_code == status


def test_stop_is_forwarded(client, ml):
    """Stopping tells the ML client to drop the session's tracker."""
    ml.response = FakeResponse(body={"dropouts": 2})
    response = client.post("/api/session/stop", json={"session_id": SESSION_ID})
    assert response.get_json() == {"dropouts": 2}
    (call,) = ml.calls
    assert call["url"] == "http://localhost:5001/session/stop"
    assert call["json"] == {"session_id": SESSION_ID}


def test_stop_needs_a_session_id(client, ml):
    """A stop without a valid session_id is rejected."""
    response = client.post("/api/session/stop", json={"session_id": "nope"})
    assert response.status_code == 400
    assert not ml.calls


def test_stop_reports_ml_errors(client, ml):
    """If the ML client is down, the stop fails with a gateway error."""
    ml.error = requests.ConnectionError()
    response = client.post("/api/session/stop", json={"session_id": SESSION_ID})
    assert response.status_code == 503


def test_ml_url_trailing_slash(ml):
    """A trailing slash on ML_CLIENT_URL doesn't double up."""
    app = web_app.create_app({"TESTING": True, "ML_CLIENT_URL": "http://ml:5001/"})
    app.test_client().post("/api/frame", json=FRAME)
    assert ml.calls[0]["url"] == "http://ml:5001/analyze"
