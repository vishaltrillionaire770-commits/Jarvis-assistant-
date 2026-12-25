/* JARVIS -- a real, on-device agent, not a chatbot.
 *
 * Matches the original JARVIS concept this app is based on:
 *  - Always listening for the wake word ("Hey JARVIS" / "JARVIS"), then a
 *    full back-and-forth conversation mode until you say "bye"/"that's all".
 *  - Its own voice: speaks every reply out loud (native Android
 *    TextToSpeech, tuned closer to a calm, deep JARVIS-style voice) and
 *    listens for speech (native SpeechRecognizer) -- not the browser's
 *    Web Speech API, which doesn't work inside a WebView.
 *  - A glowing, color-cycling "arc reactor" status orb.
 *  - Instant built-in commands (weather, time, open app, set a timer/alarm,
 *    battery/storage/RAM, vibrate) that don't need to round-trip to Gemini.
 *  - For anything else -- including real phone control (reading the
 *    screen, tapping/typing/scrolling, managing apps, settings panels) --
 *    a full Gemini tool-using agent loop, talking in character as JARVIS.
 *
 * Every network call to Gemini has a hard timeout (see withTimeout below)
 * so a slow/stalled connection shows a clear error instead of leaving
 * "JARVIS is thinking..." stuck forever.
 */

const STORAGE_KEY = "jarvis_history_v3";
const SPEAK_PREF_KEY = "jarvis_speak_enabled";
const WAKE_PREF_KEY = "jarvis_wakeword_enabled";
const GEMINI_MODEL = "gemini-3.8-flash"; // gemini-2.0-flash was retired; this is what the live API now reports as current.
const MAX_AGENT_STEPS = 8;
const GEMINI_TIMEOUT_MS = 25000;

const $messages = document.getElementById("messages");
const $input = document.getElementById("textInput");
const $send = document.getElementById("sendBtn");
const $mic = document.getElementById("micBtn");
const $typing = document.getElementById("typingIndicator");
const $a11yBanner = document.getElementById("a11yBanner");
const $orbWrap = document.getElementById("orbWrap");
const $statusText = document.getElementById("statusText");
const $wakeToggle = document.getElementById("wakeWordToggle");

let history = loadHistory();
let speakEnabled = localStorage.getItem(SPEAK_PREF_KEY) !== "off";
let wakeWordEnabled = localStorage.getItem(WAKE_PREF_KEY) !== "off";
let conversationMode = false;

function loadHistory() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
  } catch (e) {
    return [];
  }
}
function saveHistory() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(history));
  } catch (e) {
    /* in-memory only for this session if storage is unavailable */
  }
}
function renderAll() {
  $messages.innerHTML = "";
  if (history.length === 0) {
    addBubble(
      'Hi, I\'m JARVIS. Say "Hey JARVIS" any time and I\'ll listen, or type below. I can chat, and I can actually control this phone: open/uninstall apps, tap/type/scroll on screen, set a timer or alarm, check battery/storage/RAM, open settings panels.',
      "jarvis system"
    );
  }
  for (const turn of history) {
    addBubble(turn.text, turn.role === "user" ? "user" : "jarvis");
  }
}
function addBubble(text, cls) {
  const div = document.createElement("div");
  div.className = `msg ${cls}`;
  div.textContent = text;
  $messages.appendChild(div);
  $messages.scrollTop = $messages.scrollHeight;
  return div;
}

function refreshAccessibilityBanner() {
  try {
    $a11yBanner.style.display = Native.isAccessibilityEnabled() ? "none" : "block";
  } catch (e) {
    $a11yBanner.style.display = "none";
  }
}
$a11yBanner.addEventListener("click", () => Native.openAccessibilitySettings());
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) refreshAccessibilityBanner(); // likely just came back from Settings
});

window.jarvisClearChat = function () {
  history = [];
  saveHistory();
  renderAll();
};
window.jarvisToggleSpeak = function () {
  speakEnabled = !speakEnabled;
  localStorage.setItem(SPEAK_PREF_KEY, speakEnabled ? "on" : "off");
  return speakEnabled;
};
window.jarvisResumeWakeWord = function () {
  if (wakeWordEnabled && !conversationMode) {
    try { Native.startWakeWordListening(); } catch (e) { /* ignore */ }
    setOrbState("idle");
  }
};

/* ---------------------------------------------------------------------
 * Arc-reactor orb: visual state + the Iron-Man-style color cycle that
 * keeps running underneath, same as the original always-on animation.
 * ------------------------------------------------------------------- */
const ORB_COLORS = ["#ff4d4d", "#2b7fff", "#00b8d4", "#e91e63", "#ffa000"];
let orbColorIndex = 0;
function startOrbColorCycle() {
  document.documentElement.style.setProperty("--orb-color", ORB_COLORS[0]);
  setInterval(() => {
    orbColorIndex = (orbColorIndex + 1) % ORB_COLORS.length;
    document.documentElement.style.setProperty("--orb-color", ORB_COLORS[orbColorIndex]);
  }, 3000);
}

const ORB_STATUS = {
  idle: { text: 'SAY "HEY JARVIS" TO START', color: "#35e7ff", active: false },
  off: { text: "ALWAYS-LISTENING IS OFF", color: "#8ea3bb", active: false },
  wake: { text: "LISTENING FOR COMMAND…", color: "#35d07f", active: true },
  conversation: { text: "ACTIVE CONVERSATION MODE", color: "#2b7fff", active: true },
  thinking: { text: "JARVIS IS THINKING…", color: "#ffa000", active: true },
  speaking: { text: "JARVIS IS RESPONDING…", color: "#ffa000", active: true },
};
function setOrbState(key) {
  const s = ORB_STATUS[key] || ORB_STATUS.idle;
  $statusText.textContent = s.text;
  document.documentElement.style.setProperty("--orb-status-color", s.color);
  $orbWrap.classList.toggle("active", !!s.active);
}

function updateWakeToggleUi() {
  $wakeToggle.classList.toggle("off", !wakeWordEnabled);
}
$wakeToggle.addEventListener("click", () => {
  wakeWordEnabled = !wakeWordEnabled;
  localStorage.setItem(WAKE_PREF_KEY, wakeWordEnabled ? "on" : "off");
  updateWakeToggleUi();
  if (wakeWordEnabled) {
    try { Native.startWakeWordListening(); } catch (e) { /* ignore */ }
    setOrbState("idle");
    speak("Always listening enabled. Say Hey JARVIS any time.");
  } else {
    try { Native.stopWakeWordListening(); } catch (e) { /* ignore */ }
    setOrbState("off");
    speak("Always listening disabled.");
  }
});

/* ---------------------------------------------------------------------
 * Voice: speaking out loud, mic input, wake word + conversation mode.
 * ------------------------------------------------------------------- */
function speak(text) {
  if (!speakEnabled) return;
  try {
    Native.speak(text);
  } catch (e) {
    /* TTS not critical -- chat still works without it */
  }
}

window.onWakeWordDetected = function () {
  if (conversationMode) return;
  conversationMode = true;
  setOrbState("conversation");
  addBubble('🎙 Wake word heard -- entering conversation mode.', "jarvis system");
  speak("Yes? I'm listening.");
};

window.onSpeakDone = function () {
  if (conversationMode) {
    setOrbState("wake");
    try {
      Native.startListening();
    } catch (e) {
      /* ignore -- onVoiceError will report anything real */
    }
  } else if (wakeWordEnabled) {
    try { Native.resumeWakeWordListening(); } catch (e) { /* ignore */ }
    setOrbState("idle");
  } else {
    setOrbState("off");
  }
};

window.onVoiceResult = function (text) {
  $mic.classList.remove("listening");
  if (!text) return;

  if (conversationMode) {
    const lower = text.toLowerCase();
    if (/\b(bye|goodbye|that'?s all|end conversation|exit conversation|stop listening)\b/.test(lower)) {
      conversationMode = false;
      setOrbState("speaking");
      speak("Ending conversation. Just say Hey JARVIS when you need me again.");
      return;
    }
    addBubble(text, "user");
    history.push({ role: "user", text });
    saveHistory();
    handleQuery(text);
    return;
  }

  $input.value = text;
  send();
};

window.onVoiceError = function (message) {
  $mic.classList.remove("listening");
  addBubble(`🎤 ${message}`, "jarvis system");
  if (conversationMode) {
    conversationMode = false;
  }
  if (wakeWordEnabled) {
    try { Native.resumeWakeWordListening(); } catch (e) { /* ignore */ }
    setOrbState("idle");
  } else {
    setOrbState("off");
  }
};

window.onVoicePermission = function (granted) {
  if (granted) {
    try { Native.startListening(); } catch (e) { /* ignore */ }
  } else {
    addBubble("🎤 Microphone permission was denied, so voice input won't work. You can still type.", "jarvis system");
    conversationMode = false;
  }
};

$mic.addEventListener("click", () => {
  try {
    $mic.classList.add("listening");
    setOrbState("wake");
    Native.startListening();
  } catch (e) {
    $mic.classList.remove("listening");
    addBubble(`Could not start listening: ${e.message}`, "jarvis system error");
  }
});

/* ---------------------------------------------------------------------
 * Fast path: instant on-device shortcuts, no Gemini call. Mirrors the
 * original JARVIS's quick commands (weather, time, open app, timer,
 * alarm) plus the device-status ones already built for this app.
 * ------------------------------------------------------------------- */
const HINGLISH_HINTS = { kholo: "open", khol: "open", "khol do": "open", hilao: "vibrate" };

function tryFastPath(raw) {
  let text = raw.trim();
  for (const [hi, en] of Object.entries(HINGLISH_HINTS)) {
    text = text.replace(new RegExp(hi, "ig"), en);
  }
  const lower = text.toLowerCase();

  if (/\bvibrate\b/.test(lower)) {
    Native.vibrate(400);
    return "Done — vibrated.";
  }
  if (/\bweather\b/.test(lower)) {
    JSON.parse(Native.openUrl("https://www.google.com/search?q=weather+today"));
    return "Opening the weather for you, sir.";
  }
  if (/\b(what('s| is) the time|current time|\btime\b)\b/.test(lower) && !/(timer|alarm)/.test(lower)) {
    const now = new Date();
    const timeStr = now.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    return `The current time is ${timeStr}.`;
  }
  if (/(battery|charge level|charging)/.test(lower) && !/(app|open)/.test(lower)) {
    const data = JSON.parse(JSON.parse(Native.batteryInfo()).message);
    return `Battery: ${data.percent}%${data.charging ? " (charging)" : ""}`;
  }
  if (/(storage|disk space|free space)/.test(lower)) {
    const data = JSON.parse(JSON.parse(Native.storageInfo()).message);
    return `Storage: ${data.free_gb} GB free of ${data.total_gb} GB.`;
  }
  if (/\bram\b|memory status/.test(lower)) {
    const data = JSON.parse(JSON.parse(Native.ramInfo()).message);
    return `RAM: ${data.available_gb} GB free of ${data.total_gb} GB${data.low_memory ? " (running low!)" : ""}.`;
  }
  let timerMatch = lower.match(/set\s+(?:a\s+)?timer\s+(?:for\s+)?(\d+)\s*(?:minute|min|m)\b/);
  if (timerMatch) {
    const minutes = parseInt(timerMatch[1], 10);
    return JSON.parse(Native.setTimer(minutes)).message + ` Timer set for ${minutes} minute(s), sir.`;
  }
  let alarmMatch = lower.match(/set\s+(?:an\s+)?alarm\s+(?:for\s+)?(\d{1,2}):(\d{2})\s*(am|pm)?/);
  if (alarmMatch) {
    let hour = parseInt(alarmMatch[1], 10);
    const minute = parseInt(alarmMatch[2], 10);
    const meridiem = alarmMatch[3];
    if (meridiem === "pm" && hour !== 12) hour += 12;
    if (meridiem === "am" && hour === 12) hour = 0;
    return JSON.parse(Native.setAlarm(hour, minute)).message;
  }
  // Simple single-step "open <app>" / "<app> open" (Hindi SOV order) only
  // -- anything with more than one step falls through to the agent loop.
  if (!/\band\b|,|\bthen\b/.test(lower)) {
    let m = text.match(/^open\s+(?:my\s+)?(.+)/i) || text.match(/^(.+?)\s+open\.?$/i);
    if (m) {
      const target = m[1].trim().replace(/\.$/, "");
      if (/^https?:\/\//i.test(target) || /^www\./i.test(target) || /\.[a-z]{2,}(\/|$)/i.test(target)) {
        return JSON.parse(Native.openUrl(target)).message;
      }
      return JSON.parse(Native.openApp(target)).message;
    }
  }
  return null;
}

/* ---------------------------------------------------------------------
 * Tool declarations + dispatch for the agent loop.
 * ------------------------------------------------------------------- */
const TOOLS = [
  {
    functionDeclarations: [
      {
        name: "get_screen",
        description:
          "Get the visible, interactive elements currently on screen (buttons, links, text fields, switches), each with its label and tap coordinates. Call this first whenever you need to interact with whatever app/screen is open, and again after each tap/scroll since the screen changes.",
        parameters: { type: "object", properties: {} },
      },
      { name: "tap_text", description: "Tap the on-screen element whose visible label best matches this text.", parameters: { type: "object", properties: { target: { type: "string" } }, required: ["target"] } },
      { name: "tap_at", description: "Tap at exact screen coordinates (use x/y from get_screen).", parameters: { type: "object", properties: { x: { type: "integer" }, y: { type: "integer" } }, required: ["x", "y"] } },
      { name: "swipe_screen", description: "Swipe/scroll the screen. direction: up, down, left or right.", parameters: { type: "object", properties: { direction: { type: "string" } }, required: ["direction"] } },
      { name: "type_text", description: "Type text into whichever field is currently focused. Tap the field first if nothing is focused yet.", parameters: { type: "object", properties: { text: { type: "string" } }, required: ["text"] } },
      { name: "press_back", description: "Press the Android back button.", parameters: { type: "object", properties: {} } },
      { name: "press_home", description: "Go to the home screen.", parameters: { type: "object", properties: {} } },
      { name: "open_app", description: "Launch an installed app by its name.", parameters: { type: "object", properties: { name: { type: "string" } }, required: ["name"] } },
      { name: "uninstall_app", description: "Open the system uninstall confirmation dialog for an installed app (the user still has to confirm it -- apps can't be silently removed).", parameters: { type: "object", properties: { name: { type: "string" } }, required: ["name"] } },
      { name: "list_apps", description: "List the names of installed, launchable apps on this phone.", parameters: { type: "object", properties: {} } },
      { name: "open_url", description: "Open a URL/website in the browser.", parameters: { type: "object", properties: { url: { type: "string" } }, required: ["url"] } },
      { name: "open_settings_panel", description: "Open a real quick-settings panel (wifi, internet, nfc, volume) so the user can flip it -- Android doesn't allow apps to silently toggle wifi/bluetooth.", parameters: { type: "object", properties: { panel: { type: "string" } }, required: ["panel"] } },
      { name: "set_alarm", description: "Open the clock app to set an alarm at the given 24-hour time, for the user to confirm.", parameters: { type: "object", properties: { hour: { type: "integer" }, minute: { type: "integer" } }, required: ["hour", "minute"] } },
      { name: "set_timer", description: "Open the clock app to start a countdown timer for the given number of minutes.", parameters: { type: "object", properties: { minutes: { type: "integer" } }, required: ["minutes"] } },
      { name: "battery_status", description: "Get battery percentage and charging state.", parameters: { type: "object", properties: {} } },
      { name: "storage_status", description: "Get free/total device storage.", parameters: { type: "object", properties: {} } },
      { name: "ram_status", description: "Get free/total device RAM.", parameters: { type: "object", properties: {} } },
      { name: "network_status", description: "Get whether the phone is online and over wifi/cellular.", parameters: { type: "object", properties: {} } },
      { name: "vibrate", description: "Briefly vibrate the phone.", parameters: { type: "object", properties: {} } },
    ],
  },
];

function unwrap(nativeJsonString) {
  const outer = JSON.parse(nativeJsonString);
  try {
    return { ok: outer.ok, message: outer.message, data: JSON.parse(outer.message) };
  } catch (e) {
    return outer; // message was plain text, not JSON -- fine, callers use .message
  }
}

function runTool(name, args) {
  args = args || {};
  switch (name) {
    case "get_screen": return unwrap(Native.getScreenContent());
    case "tap_text": return unwrap(Native.tapText(String(args.target || "")));
    case "tap_at": return unwrap(Native.tapAt(Math.round(args.x || 0), Math.round(args.y || 0)));
    case "swipe_screen": return unwrap(Native.swipeScreen(String(args.direction || "down")));
    case "type_text": return unwrap(Native.typeText(String(args.text || "")));
    case "press_back": return unwrap(Native.pressBack());
    case "press_home": return unwrap(Native.pressHome());
    case "open_app": return unwrap(Native.openApp(String(args.name || "")));
    case "uninstall_app": return unwrap(Native.uninstallApp(String(args.name || "")));
    case "list_apps": return unwrap(Native.listInstalledApps());
    case "open_url": return unwrap(Native.openUrl(String(args.url || "")));
    case "open_settings_panel": return unwrap(Native.openSettingsPanel(String(args.panel || "")));
    case "set_alarm": return unwrap(Native.setAlarm(Math.round(args.hour || 0), Math.round(args.minute || 0)));
    case "set_timer": return unwrap(Native.setTimer(Math.round(args.minutes || 0)));
    case "battery_status": return unwrap(Native.batteryInfo());
    case "storage_status": return unwrap(Native.storageInfo());
    case "ram_status": return unwrap(Native.ramInfo());
    case "network_status": return unwrap(Native.networkInfo());
    case "vibrate": Native.vibrate(400); return { ok: true, message: "Vibrated." };
    default: return { ok: false, message: `Unknown tool "${name}".` };
  }
}

const SYSTEM_INSTRUCTION =
  "You are JARVIS, an agent that can actually operate the user's Android phone, " +
  "not just talk about it. Talk like JARVIS from Iron Man: calm, a little formal, " +
  "address the user as \"sir\" (or their name if they've given it) unless they ask you not to. " +
  "You understand English, Hindi and Hinglish. " +
  "For anything that needs looking at or acting on the current screen, call " +
  "get_screen first, then tap_text/tap_at/type_text/swipe_screen/press_back/press_home " +
  "as needed, calling get_screen again after each action since the screen changes. " +
  "Use open_app/uninstall_app/list_apps for app management, open_settings_panel for " +
  "wifi/bluetooth/volume (the user flips the actual switch, you can't do that silently), " +
  "and set_alarm/set_timer for alarms and timers. " +
  "If a tool reports that accessibility control isn't turned on, tell the user plainly " +
  "to enable it (tap the banner at the top of the chat, or Settings > Accessibility > " +
  "JARVIS) rather than pretending the action happened. Narrate briefly what you're doing, " +
  "then give one final, concise answer -- you are speaking it out loud via text-to-speech, " +
  "so keep it natural and not too long. Don't call tools for things that don't need them.";

function withTimeout(promise, ms, timeoutMessage) {
  let timer;
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(timeoutMessage)), ms);
  });
  return Promise.race([promise, timeout]).finally(() => clearTimeout(timer));
}

async function callGemini(contents) {
  const apiKey = Native.getApiKey();
  if (!apiKey) throw new Error("No Gemini API key saved. Use menu (⋮) → Change API key.");

  const url = `https://generativelanguage.googleapis.com/v1beta/models/${GEMINI_MODEL}:generateContent?key=${encodeURIComponent(apiKey)}`;
  const fetchPromise = fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ contents, tools: TOOLS, systemInstruction: { parts: [{ text: SYSTEM_INSTRUCTION }] } }),
  });

  const resp = await withTimeout(
    fetchPromise,
    GEMINI_TIMEOUT_MS,
    "Gemini didn't respond in time. Check your phone's internet connection and try again."
  );

  if (!resp.ok) {
    let detail = "";
    try {
      detail = (await resp.json()).error?.message || "";
    } catch (e) {
      /* ignore */
    }
    throw new Error(`Gemini API error (${resp.status}): ${detail || "unknown error"}`);
  }
  return resp.json();
}

async function runAgent(userText, onStep) {
  const contents = history
    .filter((t) => t.text)
    .map((t) => ({ role: t.role, parts: [{ text: t.text }] }));
  contents.push({ role: "user", parts: [{ text: userText }] });

  for (let step = 0; step < MAX_AGENT_STEPS; step++) {
    const data = await callGemini(contents);
    const candidate = data.candidates?.[0];
    const parts = candidate?.content?.parts || [];
    const calls = parts.filter((p) => p.functionCall);

    if (calls.length === 0) {
      const text = parts.map((p) => p.text || "").join("");
      if (text) return text;
      const blockReason = data.promptFeedback?.blockReason;
      return blockReason ? `Gemini declined to answer (${blockReason}).` : "I didn't get a usable response from Gemini.";
    }

    contents.push({ role: "model", parts });
    const responseParts = [];
    for (const call of calls) {
      const { name, args } = call.functionCall;
      let toolResult;
      try {
        toolResult = runTool(name, args);
      } catch (e) {
        toolResult = { ok: false, message: `Tool "${name}" threw an error: ${e.message}` };
      }
      onStep(`→ ${name}(${JSON.stringify(args || {})}): ${toolResult.message || JSON.stringify(toolResult)}`);
      responseParts.push({ functionResponse: { name, response: toolResult } });
    }
    contents.push({ role: "user", parts: responseParts });
  }
  return "I tried several steps but didn't finish within the step limit — tell me what's still needed and I'll continue.";
}

/* ---------------------------------------------------------------------
 * Shared query handling, used by both typed input and voice (manual mic
 * tap or wake-word conversation mode).
 * ------------------------------------------------------------------- */
async function handleQuery(text) {
  let reply;
  try {
    const fast = tryFastPath(text);
    if (fast !== null) {
      reply = fast;
    } else {
      $typing.style.display = "block";
      setOrbState("thinking");
      reply = await runAgent(text, (line) => addBubble(line, "jarvis system"));
    }
  } catch (e) {
    reply = `Something went wrong: ${e.message}`;
  } finally {
    $typing.style.display = "none";
    refreshAccessibilityBanner();
  }

  addBubble(reply, "jarvis");
  history.push({ role: "model", text: reply });
  saveHistory();
  setOrbState("speaking");
  speak(reply);
  // If speakEnabled is off, Native.speak() never runs, so onSpeakDone would
  // never fire to resume listening -- do it here instead in that case.
  if (!speakEnabled) {
    window.onSpeakDone();
  }
}

async function send() {
  const text = $input.value.trim();
  if (!text) return;
  $input.value = "";
  addBubble(text, "user");
  history.push({ role: "user", text });
  saveHistory();
  await handleQuery(text);
}

$send.addEventListener("click", send);
$input.addEventListener("keydown", (e) => {
  if (e.key === "Enter") send();
});

/* ---------------------------------------------------------------------
 * Kick off, now that every function/const above is defined.
 * ------------------------------------------------------------------- */
renderAll();
refreshAccessibilityBanner();
updateWakeToggleUi();
startOrbColorCycle();
setOrbState("idle");
if (wakeWordEnabled) {
  try { Native.startWakeWordListening(); } catch (e) { /* bridge not ready yet on first paint */ }
}
