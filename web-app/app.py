"""Flask web app for Gesture Piano. Serves the pages and passes camera frames on
to the ML client. Nothing is stored on the server: the browser keeps the
session history for as long as the tab is open."""

import os
import uuid

import requests
from flask import Flask, jsonify, render_template, request

SUPPORTED_KEYS = ("C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")
SUPPORTED_SCALES = ("major", "minor")
SUPPORTED_CHORD_HANDS = ("Left", "Right")
ML_CLIENT_TIMEOUT = 10


def json_error(message, status):
    """Create a JSON error response."""
    return jsonify(error=message), status


def read_session_id(data):
    """Get a valid session_id (a UUID made by the browser) out of a JSON body."""
    if not isinstance(data, dict):
        return None, json_error("Request body must be a JSON object.", 400)

    session_id = data.get("session_id")
    if not isinstance(session_id, str) or not session_id.strip():
        return None, json_error("A nonempty session_id is required.", 400)
    try:
        session_id = str(uuid.UUID(session_id))
    except ValueError:
        return None, json_error("Invalid session_id.", 400)
    return session_id, None


def validate_frame_request(data):
    """Validate a frame request without decoding the image."""
    session_id, error = read_session_id(data)
    if error:
        return None, error

    image = data.get("image")
    if not isinstance(image, str) or not image:
        return None, json_error("A nonempty image is required.", 400)
    if data.get("key") not in SUPPORTED_KEYS:
        return None, json_error("Unsupported key.", 400)
    if data.get("scale") not in SUPPORTED_SCALES:
        return None, json_error("Unsupported scale.", 400)
    chord_hand = data.get("chord_hand", "Left")
    if chord_hand not in SUPPORTED_CHORD_HANDS:
        return None, json_error("Unsupported chord hand.", 400)

    return {
        "session_id": session_id,
        "image": image,
        "key": data["key"],
        "scale": data["scale"],
        "chord_hand": chord_hand,
    }, None


def parse_ml_response(response, operation, logger):
    """Validate an ML response and return its JSON object."""
    if response.status_code == 400:
        return None, json_error(f"ML client rejected the {operation}.", 400)
    if not response.ok:
        logger.error("ML client returned HTTP %s", response.status_code)
        return None, json_error("ML client request failed.", 502)

    try:
        result = response.json()
    except ValueError:
        logger.exception("ML client returned invalid JSON")
        return None, json_error("ML client returned an invalid response.", 502)

    if not isinstance(result, dict):
        logger.error("ML client returned an unexpected JSON response type")
        return None, json_error("ML client returned an invalid response.", 502)

    return result, None


def post_ml_request(base_url, endpoint, payload, operation, logger):
    """POST JSON to the ML client and validate its response."""
    try:
        response = requests.post(
            f"{base_url.rstrip('/')}{endpoint}",
            json=payload,
            timeout=ML_CLIENT_TIMEOUT,
        )
    except requests.Timeout:
        logger.exception("ML client timed out during %s", operation)
        return None, json_error("ML client timed out.", 504)
    except requests.ConnectionError:
        logger.exception("Could not connect to ML client during %s", operation)
        return None, json_error("ML client is unavailable.", 503)
    except requests.RequestException:
        logger.exception("ML client request failed during %s", operation)
        return None, json_error("ML client request failed.", 502)

    return parse_ml_response(response, operation, logger)


def create_app(config=None):
    """Builds the flask app. Pass a `config` to override the settings for the tests."""
    app = Flask(__name__)
    if config:
        app.config.update(config)
    app.config.setdefault(
        "ML_CLIENT_URL",
        os.environ.get("ML_CLIENT_URL", "http://localhost:5001"),
    )

    @app.route("/")
    def play():
        """Play page."""
        return render_template("play.html")

    @app.route("/history")
    def history():
        """History page. The sessions themselves come from the browser tab."""
        return render_template("history.html")

    @app.post("/api/frame")
    def frame():
        """Forward a session frame to the ML client."""
        frame_data, error = validate_frame_request(request.get_json(silent=True))
        if error:
            return error

        result, error = post_ml_request(
            app.config["ML_CLIENT_URL"], "/analyze", frame_data, "frame", app.logger
        )
        if error:
            return error
        return jsonify(result)

    @app.post("/api/session/stop")
    def stop_session():
        """Tell the ML client a session is over so it can drop its tracker."""
        session_id, error = read_session_id(request.get_json(silent=True))
        if error:
            return error

        result, error = post_ml_request(
            app.config["ML_CLIENT_URL"],
            "/session/stop",
            {"session_id": session_id},
            "session stop",
            app.logger,
        )
        if error:
            return error
        return jsonify(result)

    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=5000)
