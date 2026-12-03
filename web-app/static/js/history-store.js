// Session history for this browser tab. It lives in sessionStorage, so it
// survives reloads and moving between Play and History, and is gone when the
// tab is closed. Nothing is sent to the server.
//
// A session looks like:
// {
//   id, startedAt (ISO string), key, scale, chordHand ("Left" | "Right"),
//   duration (seconds), dropouts,
//   events: [
//     { at: seconds, kind: "chord", chord: "Em" | null, notes: ["E4", "G4", "B4"] },
//     { at: seconds, kind: "melody", note: "G4" | null },
//   ]
// }
// chord: null (with no notes) means the chord hand went silent.

const STORAGE_KEY = "gesture-piano:sessions";

function isEvent(event) {
  if (!event || typeof event.at !== "number" || !(event.at >= 0)) return false;
  if (event.kind === "chord") {
    return (
      (event.chord === null || typeof event.chord === "string") &&
      Array.isArray(event.notes) &&
      event.notes.every((note) => typeof note === "string")
    );
  }
  if (event.kind === "melody") return event.note === null || typeof event.note === "string";
  return false;
}

function isSession(session) {
  return (
    session !== null &&
    typeof session === "object" &&
    typeof session.id === "string" &&
    typeof session.startedAt === "string" &&
    typeof session.key === "string" &&
    typeof session.scale === "string" &&
    typeof session.duration === "number" &&
    session.duration > 0 &&
    Array.isArray(session.events) &&
    session.events.every(isEvent)
  );
}

// newest first; anything unreadable is skipped rather than breaking the page
export function loadSessions() {
  try {
    const stored = JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? "[]");
    return Array.isArray(stored) ? stored.filter(isSession) : [];
  } catch {
    return [];
  }
}

// returns false if the browser refused (storage disabled or full)
export function saveSession(session) {
  if (!isSession(session)) return false;
  try {
    const sessions = [session, ...loadSessions().filter((s) => s.id !== session.id)];
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(sessions));
    return true;
  } catch {
    return false;
  }
}

export function clearSessions() {
  try {
    sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // storage disabled: there's nothing stored to clear
  }
}
