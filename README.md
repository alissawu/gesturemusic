# Gesture Piano

[![ML client CI](https://github.com/alissawu/gesturemusic/actions/workflows/ml-client.yml/badge.svg)](https://github.com/alissawu/gesturemusic/actions/workflows/ml-client.yml)
[![Web app CI](https://github.com/alissawu/gesturemusic/actions/workflows/web-app.yml/badge.svg)](https://github.com/alissawu/gesturemusic/actions/workflows/web-app.yml)

Gesture Piano is a browser-based musical instrument that turns webcam-tracked hand gestures into chords and melody notes. The browser captures camera frames, a Python machine-learning service analyzes hand landmarks with [MediaPipe Hand Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/hand_landmarker) and OpenCV, and the browser plays the resulting chords and melody notes using Tone.js. Each session is recorded in the browser tab so you can replay it from the History page.

The project runs as two containers: a Flask web app and a Flask machine-learning client. The camera remains in the browser; it is not attached to a container. Nothing is stored on the server.

## Team

- [Alissa Wu](https://github.com/alissawu)
- [Pope Cruz](https://github.com/pope-cruz)
- [Khidir Ahmed](https://github.com/khidirahmed)
- [Adil Inayat](https://github.com/ai2652-png)

## Current features

- Capture webcam frames in the browser and send them to the backend for analysis.
- Select a supported key and a major or minor scale.
- Play scale-based chords by holding a left-hand finger pose. A pose must remain stable briefly before it changes the chord.
- See hand-tracking information in the play-page overlay. A fist or a sufficiently long loss of the left hand silences the chord.
- Play melody notes by pinching the right thumb and index finger.
- Move the right hand across eight labeled musical lanes to select notes.
- Play left-hand chords and right-hand melodies simultaneously.
- Start and stop a session. Each session records its key, scale, chord hand, length, tracking dropouts, and every chord and melody change.
- Switch to the History page to see this tab's sessions, jump around a chord timeline, and replay chords and melody with the same instrument.
- History lives in the tab's `sessionStorage`: it survives reloads and switching pages, and is gone when the tab is closed.

The supported keys are `C`, `Db`, `D`, `Eb`, `E`, `F`, `F#`, `G`, `Ab`, `A`, `Bb`, and `B`. The supported scales are `major` and `minor`.

### Left-hand chord poses

The following table shows the mapping in C major. Other keys and scales use the corresponding chord for the selected scale degree.

| Fingers raised | Scale degree | Chord in C major |
| --- | ---: | --- |
| Index | 1 | C |
| Index and middle | 2 | Dm |
| Index, middle, and ring | 3 | Em |
| Index, middle, ring, and pinky | 4 | F |
| All five | 5 | G |
| Thumb | 6 | Am |
| Thumb and index | 7 | Bdim |
| Thumb, index, and middle | 8 | C (higher octave) |
| Fist | — | Silence |

### Right-hand melody controls

| Gesture | Action |
| --- | --- |
| Move across the eight lanes | Select a scale degree |
| Pinch thumb and index finger | Play the selected note |
| Move while pinching | Change the melody note |
| Release pinch | Stop the melody note |
| Fist | Silence |

The eight lanes correspond to the selected key and scale.
In C major, they represent C, D, E, F, G, A, B, and the higher C.

## How to play

1. Open <http://localhost:8000> and allow webcam access.
2. Open **Settings** and choose a key, a major or minor scale, and which hand plays chords (left by default).
3. Press **Start** to begin a session.
4. Hold one of the supported left-hand poses until the chord appears and plays.
5. Move your right hand across the musical lanes and pinch to play melody notes.
6. Release the pinch to silence the melody, or make a left-hand fist to silence the chord.
7. Press **Stop** to end the session. Leaving or reloading the page ends it too.
8. Open **History** to replay it. Click a chord in the timeline to jump there.

## Architecture and data flow

1. The play page requests webcam access and captures a JPEG frame in the browser.
2. The browser sends the frame, a random session ID, and the session's key, scale, and chord hand to the Flask web app.
3. The web app validates the request and forwards it to the ML client at `http://ml-client:5001/analyze`.
4. The ML client uses MediaPipe hand landmarks and OpenCV image handling to identify left-hand poses, right-hand pinch gestures, and musical lanes.
5. The web app returns the ML response to the browser, which updates the overlay, plays chords and melody notes, and records each change for the replay.
6. The ML client keeps only a small pose tracker per session in memory. It is dropped when the session stops, or after five idle minutes if the tab closes without saying so.

Docker Compose starts these services:

- **`web-app`** — Flask pages and the frame API. It is the only service published to the host, on port `8000`.
- **`ml-client`** — Internal Flask API on port `5001`. It runs MediaPipe/OpenCV analysis.

The web app reaches the ML client by its Compose service name, `ml-client`. These names resolve inside the Compose network; `localhost` inside a container would refer to that same container, not its peers.

## Run with Docker Compose

### Prerequisites

- Docker Desktop with Docker Compose on Windows or macOS, or Docker Engine with the Compose plugin on Linux.
- Git.
- A webcam and a modern browser that supports webcam access.
- Internet access for the initial image/model build and browser audio assets.

The Docker setup is intended to provide a consistent way to run the services. It has not been verified on every operating system, CPU architecture, or Docker installation.

The ML client depends on MediaPipe and OpenCV, so native installation can vary by operating system and CPU architecture. On Intel Macs, check current MediaPipe wheel support before relying on a native Pipenv installation. The Dockerfile installs the required Linux libraries, but Docker Desktop may use host-native or emulated architectures; verify that the image builds on your machine rather than assuming compatibility.

### Setup and start

1. Clone the repository and enter its root directory:

   ```shell
   git clone https://github.com/alissawu/gesturemusic.git
   cd gesturemusic
   ```

2. Build and start the services:

   ```shell
   docker compose up --build
   ```

   The first build downloads the MediaPipe model and may take longer than subsequent starts.
3. Open <http://localhost:8000> and allow the browser to use the webcam. Use `localhost` rather than a machine IP address: browsers generally restrict webcam access to secure contexts such as `localhost` or HTTPS.

The web app uses host port `8000` to avoid conflicts with macOS AirPlay Receiver, which may occupy port `5000`.

### Stop, restart, and view logs

Press `Ctrl+C` in the Compose terminal, then stop and remove the containers:

```shell
docker compose down
```

To start again in the background, or follow the logs:

```shell
docker compose up -d
docker compose logs -f web-app ml-client
```

The only setting is `ML_CLIENT_URL`, the address the web app uses to reach the ML client. Compose sets it to `http://ml-client:5001`; outside Docker it defaults to `http://localhost:5001`.

## Development and tests

Each Python subsystem has its own `Pipfile` and lock file. Install Python 3.12 and [Pipenv](https://pipenv.pypa.io/en/latest/installation.html). The commands below are run separately from each subsystem directory.

### Web app

```shell
cd web-app
pipenv sync --dev
pipenv run pytest --cov=app --cov-report=term-missing --cov-fail-under=80
pipenv run black --check .
pipenv run pylint *.py tests/*.py
```

### Machine-learning client

```shell
cd machine-learning-client
pipenv sync --dev
pipenv run pytest --cov=app --cov=hands --cov=logic --cov=music --cov-report=term-missing --cov-fail-under=80
pipenv run black --check .
pipenv run pylint *.py tests/*.py
```

The coverage commands measure the named production modules rather than test files and enforce an 80% minimum for each subsystem. The tests fake MediaPipe and the ML client, so they don't need a webcam or a running service.

## Continuous integration

- **ML client:** [`.github/workflows/ml-client.yml`](.github/workflows/ml-client.yml) runs the ML-client tests with an 80% coverage threshold and then builds its Docker image.
- **Web app:** [`.github/workflows/web-app.yml`](.github/workflows/web-app.yml) runs the web-app tests with an 80% coverage threshold and then builds its Docker image.
- **Formatting and linting:** [`.github/workflows/lint.yml`](.github/workflows/lint.yml) runs Black and Pylint for both Python subsystems.
