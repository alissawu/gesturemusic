// History page: lists the sessions played in this tab and replays their chords
// and melody with the same instrument as the play page.
import { clearSessions, loadSessions } from "./history-store.js";
import { prettyName } from "./music.js";
import { Piano } from "./piano.js";

const $ = (id) => document.getElementById(id);
const playback = $("playback");
const progress = $("progress");
const timeline = $("timeline");
const status = $("audio-error");

let sessions = loadSessions();
let selected = null;
let piano = null;
let position = 0; // seconds into the selected session
let nextEvent = 0; // index of the first event not played yet
let speed = 1;
let playing = false;
let frameId = 0;
let lastTick = 0;

function formatTime(seconds) {
  const whole = Math.floor(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}

function showSessionTime(element, session) {
  const date = new Date(session.startedAt);
  if (Number.isNaN(date.getTime())) {
    element.textContent = "Unknown time";
    return;
  }
  element.dateTime = session.startedAt;
  element.textContent = date.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
}

function keyLabel(session) {
  return `${prettyName(session.key)} ${session.scale}`;
}

// seconds each chord was held, across all sessions
function chordTimes() {
  const times = new Map();
  for (const { events, duration } of sessions) {
    const chords = events.filter((event) => event.kind === "chord");
    chords.forEach((event, i) => {
      if (event.chord === null) return;
      const until = chords[i + 1]?.at ?? duration;
      times.set(event.chord, (times.get(event.chord) ?? 0) + Math.max(0, until - event.at));
    });
  }
  return times;
}

function showStats() {
  const total = sessions.reduce((sum, session) => sum + session.duration, 0);
  $("total").textContent = formatTime(total);
  const [favorite] = [...chordTimes()].sort((a, b) => b[1] - a[1]);
  $("favorite").textContent = favorite ? prettyName(favorite[0]) : "—";
  $("melody-count").textContent = sessions
    .flatMap((session) => session.events)
    .filter((event) => event.kind === "melody" && event.note !== null).length;
}

// ---------- replay

function play(event) {
  if (event.kind === "chord") {
    if (event.notes.length > 0) {
      piano.playChord(event.notes);
    } else {
      piano.stop();
    }
  } else {
    piano.playNote(event.note);
  }
}

function highlightTimeline() {
  for (const row of timeline.children) {
    const index = Number(row.dataset.event);
    const following = Number(row.nextElementSibling?.dataset.event ?? Infinity);
    row.classList.toggle("active", index < nextEvent && following >= nextEvent);
  }
}

function updateProgress() {
  progress.value = position;
  $("elapsed").textContent = `${formatTime(position)} / ${formatTime(selected.duration)}`;
  highlightTimeline();
}

// jump to a time; if playing, sound whatever was playing at that moment
function seek(seconds) {
  position = Math.min(Math.max(seconds, 0), selected.duration);
  nextEvent = selected.events.findIndex((event) => event.at > position);
  if (nextEvent === -1) nextEvent = selected.events.length;
  if (piano) piano.silence();
  if (playing) {
    const before = selected.events.slice(0, nextEvent);
    const chord = before.findLast((event) => event.kind === "chord");
    const melody = before.findLast((event) => event.kind === "melody");
    if (chord) play(chord);
    if (melody) play(melody);
  }
  updateProgress();
}

function pause() {
  playing = false;
  cancelAnimationFrame(frameId);
  if (piano) piano.silence();
  playback.textContent = position >= selected.duration ? "Replay" : "Play replay";
}

function tick(now) {
  position = Math.min(selected.duration, position + ((now - lastTick) * speed) / 1000);
  lastTick = now;
  while (nextEvent < selected.events.length && selected.events[nextEvent].at <= position) {
    play(selected.events[nextEvent]);
    nextEvent += 1;
  }
  updateProgress();

  if (position >= selected.duration) {
    pause();
    return;
  }
  frameId = requestAnimationFrame(tick);
}

async function startPlayback() {
  playback.disabled = true;
  status.textContent = "";
  try {
    await Tone.start();
    if (!piano) {
      status.textContent = "Loading sounds…";
      piano = await Piano.create();
      status.textContent = "";
    }
    playing = true;
    playback.textContent = "Pause";
    seek(position >= selected.duration ? 0 : position);
    lastTick = performance.now();
    frameId = requestAnimationFrame(tick);
  } catch {
    playing = false;
    status.textContent = "Audio couldn't start. Try pressing Play again.";
  } finally {
    playback.disabled = false;
  }
}

// ---------- page

function showSession(session, button) {
  if (selected) pause();
  selected = session;
  progress.max = session.duration;
  showSessionTime($("session-title"), session);
  const hand = (session.chordHand ?? "Left").toLowerCase();
  const plural = session.dropouts === 1 ? "" : "s";
  $("session-meta").textContent =
    `${keyLabel(session)} · ${hand}-hand chords · ${formatTime(session.duration)} · ` +
    `${session.dropouts ?? 0} tracking dropout${plural}`;

  const rows = [];
  session.events.forEach((event, index) => {
    if (event.kind !== "chord") return;
    const row = document.createElement("li");
    const jump = document.createElement("button");
    const time = document.createElement("time");
    jump.type = "button";
    time.textContent = formatTime(event.at);
    jump.append(time, event.chord === null ? "Silence" : prettyName(event.chord));
    jump.addEventListener("click", () => seek(event.at));
    row.dataset.event = index;
    row.append(jump);
    rows.push(row);
  });
  timeline.replaceChildren(...rows);
  if (rows.length === 0) {
    const row = document.createElement("li");
    row.textContent = "No chords played.";
    timeline.append(row);
  }

  for (const item of $("sessions").querySelectorAll("button")) {
    item.setAttribute("aria-pressed", String(item === button));
  }
  seek(0);
  playback.textContent = "Play replay";
}

function render() {
  $("empty").hidden = sessions.length > 0;
  $("history-content").hidden = sessions.length === 0;
  if (sessions.length === 0) return;

  showStats();
  const buttons = sessions.map((session) => {
    const button = document.createElement("button");
    const time = document.createElement("time");
    const meta = document.createElement("span");
    button.type = "button";
    button.className = "session";
    showSessionTime(time, session);
    meta.textContent = `${keyLabel(session)} · ${formatTime(session.duration)}`;
    button.append(time, meta);
    button.addEventListener("click", () => showSession(session, button));
    const row = document.createElement("li");
    row.append(button);
    return row;
  });
  $("sessions").replaceChildren(...buttons);
  showSession(sessions[0], buttons[0].firstChild);
}

playback.addEventListener("click", () => (playing ? pause() : startPlayback()));
$("restart").addEventListener("click", () => {
  seek(0);
  if (!playing) playback.textContent = "Play replay";
});
$("speed").addEventListener("change", (event) => {
  speed = Number(event.target.value);
});
$("clear").addEventListener("click", () => {
  if (selected) pause();
  clearSessions();
  sessions = [];
  selected = null;
  render();
});
document.addEventListener("visibilitychange", () => {
  if (document.hidden && playing) pause();
});

render();
