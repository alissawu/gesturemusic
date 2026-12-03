"""ML client API. The web app sends camera frames here; this finds the hands and
works out the chord and melody note. Nothing is stored: each session only keeps
its pose tracker in memory, and the browser keeps the session history.

Routes:
- POST /analyze       {session_id, image (base64 JPEG), key, scale, chord_hand}
- POST /session/stop  {session_id} -> {dropouts}
- GET  /health
"""

import base64
import time

from flask import Flask, jsonify, request

import hands
import logic
import music

STOP = {"degree": None, "chord": None, "notes": []}
CHORD_HANDS = ("Left", "Right")
# a session nobody has sent a frame for in this long is dropped (tab closed
# without saying goodbye), so trackers can't pile up on a long-running server
SESSION_IDLE_MS = 5 * 60 * 1000
MAX_SESSION_ID_LENGTH = 64


def monotonic_ms():
    """Current time in ms. Only the differences matter, for the hold/dropout timers."""
    return time.monotonic() * 1000


def read_session_id(data):
    """The session_id from a request body. Raises ValueError if it's missing or odd."""
    session_id = data.get("session_id")
    if (
        not isinstance(session_id, str)
        or not session_id
        or len(session_id) > MAX_SESSION_ID_LENGTH
    ):
        raise ValueError("session_id is required")
    return session_id


def read_frame(data):
    """Check an /analyze request body.

    Returns (session_id, jpeg, key, scale, chord_hand). chord_hand is the hand
    that plays chords, "Left" (the default) or "Right".
    Raises ValueError with a message for the response if something is wrong.
    """
    session_id = read_session_id(data)
    image = data.get("image")
    key = data.get("key", "C")
    scale = data.get("scale", "major")
    chord_hand = data.get("chord_hand", "Left")
    if not isinstance(image, str) or not image:
        raise ValueError("image is required")
    if key not in music.KEYS or scale not in music.SCALE_STEPS:
        raise ValueError("unknown key or scale")
    if chord_hand not in CHORD_HANDS:
        raise ValueError("chord_hand must be Left or Right")
    # binascii.Error is a ValueError, so bad base64 becomes a 400 too
    jpeg = base64.b64decode(image, validate=True)
    return session_id, jpeg, key, scale, chord_hand


def chord_result(tracker, key, scale):
    """The "left" part of the response (the chord hand), for whatever the
    tracker says is playing."""
    if tracker.degree is None:
        return {**STOP, "stable": tracker.stable}
    chord = music.chord_for(key, scale, tracker.degree)
    return {
        "degree": tracker.degree,
        "chord": chord["name"],
        "notes": chord["notes"],
        "stable": tracker.stable,
    }


def find_hand(found, label):
    """The first hand with this label, or None."""
    return next((h for h in found if h["label"] == label), None)


def create_app(clock=monotonic_ms):
    """Build the Flask app. Tests pass in a fake clock."""
    app = Flask(__name__)
    sessions = {}  # session_id -> {"tracker": PoseTracker, "seen": last frame time}

    def track(session_id, fingers):
        """Feed one frame to the session's tracker, dropping idle sessions first."""
        now = clock()
        idle = [sid for sid, s in sessions.items() if now - s["seen"] > SESSION_IDLE_MS]
        for sid in idle:
            del sessions[sid]
        state = sessions.setdefault(session_id, {"tracker": logic.PoseTracker()})
        state["seen"] = now
        state["tracker"].update(fingers, now)
        return state["tracker"]

    @app.post("/analyze")
    def analyze():
        """Run hand tracking on one frame and return what should be playing."""
        try:
            session_id, jpeg, key, scale, chord_hand = read_frame(
                request.get_json(silent=True) or {}
            )
            found, aspect = hands.find_hands(jpeg)
        except ValueError as err:
            return jsonify(error=str(err)), 400

        melody_hand = "Right" if chord_hand == "Left" else "Left"
        chord_points = find_hand(found, chord_hand)
        fingers = (
            logic.fingers_up(chord_points["points"], aspect) if chord_points else None
        )

        tracker = track(session_id, fingers)
        melody_points = find_hand(found, melody_hand)
        right = logic.detect_right_hand(
            melody_points["points"] if melody_points else None,
            aspect,
        )
        right["note"] = (
            music.note_for(key, scale, right["lane"]) if right["pinching"] else None
        )

        return jsonify(
            hand_found=chord_points is not None,
            fingers=fingers,
            left=chord_result(tracker, key, scale),
            right=right,
            hands=found,
            dropouts=tracker.dropouts,
        )

    @app.post("/session/stop")
    def stop_session():
        """End a session: forget its tracker and return the dropout count."""
        try:
            session_id = read_session_id(request.get_json(silent=True) or {})
        except ValueError as err:
            return jsonify(error=str(err)), 400
        state = sessions.pop(session_id, None)
        return jsonify(dropouts=state["tracker"].dropouts if state else 0)

    @app.get("/health")
    def health():
        """Lets Docker Compose check the service is up."""
        return jsonify(ok=True)

    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=5001)
