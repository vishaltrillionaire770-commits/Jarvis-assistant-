/* JARVIS, standalone on-device AGENT -- with its own voice.
 *
 * Layers:
 *  1. Instant, deterministic shortcuts (open app, battery/storage/RAM,
 *     vibrate) via the `Native` bridge -- no network, no Gemini call.
 *  2. A real tool-using agent loop: Gemini decides, turn by turn, which
 *     on-device action to take next -- including reading the actual
 *     screen and tapping/typing/scrolling via Android's Accessibility
 *     API -- executes it through `Native`, observes the result, and
 *     decides the next step, up to MAX_AGENT_STEPS, before giving a
 *     final answer.
 *  3. Real voice: JARVIS speaks its final replies out loud
 *     (TextToSpeech, native Android -- not the browser Web Speech API,
 *     which doesn't work inside a WebView) and the mic button listens
 *     for a spoken command (SpeechRecognizer, also native).
 *
 * Every network call to Gemini has a hard timeout (see withTimeout below)
 * so a slow/stalled connection shows a clear error instead of leaving
 * "JARVIS is thinking..." stuck forever.
 */

const STORAGE_KEY = "jarvis_history_v2";
const SPEAK_PREF_KEY = "jarvis_speak_enabled";
const GEMINI_MODEL = "gemini-3.8-flash"; // gemini-2.0-flash was retired; this is what the live API now reports as current.
const MAX_AGENT_STEPS = 8;
const GEMINI_TIMEOUT_MS = 25000;

const $messages = document.getElementById("messages");
const $input = document.getElementById("textInput");
const $send = document.getElementById("sendBtn");
const $mic = document.getElementById("micBtn");
const $typing = document.getElementById("typingIndicator");
const $a11yBanner = document.getElementById("a11yBanner");

let history = loadHistory();
let speakEnabled = localStorage.getItem(SPEAK_PREF_KEY) !== "off";
renderAll();
refreshAccessibilityBanner();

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
      "Hi, I'm JARVIS. I can chat, or actually control this phone: open/uninstall apps, tap/type/scroll on screen, check battery/storage/RAM, open settings panels. Tap the mic to talk to me. Try \"open settings and show the wifi panel\".",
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

/* ---------------------------------------------------------------------
 * Voice: speaking out loud + mic input.
 * ------------------------------------------------------------------- */
function speak(text) {
  if (!speakEnabled) return;
  try {
    Native.speak(text);
  } catch (e) {
    /* TTS not critical -- chat still works without it */
  }
}

window.onVoiceResult = function (text) {
  $mic.classList.remove("listening");
  if (!text) return;
  $input.value = text;
  send();
};
window.onVoiceError = function (message) {
  $mic.classList.remove("listening");
  addBubble(`🎤 ${message}`, "jarvis system");
};
window.onVoicePermission = function (granted) {
  if (granted) {
    Native.startListening();
  } else {
    addBubble("🎤 Microphone permission was denied, so voice input won't work. You can still type.", "jarvis system");
  }
};

$mic.addEventListener("click", () => {
  try {
    $mic.classList.add("listening");
    Native.startListening();
  } catch (e) {
    $mic.classList.remove("listening");
    addBubble(`Could not start listening: ${e.message}`, "jarvis system error");
  }
});

/* ---------------------------------------------------------------------
 * Fast path: instant on-device shortcuts, no Gemini call.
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
  "not just talk about it. You understand English, Hindi and Hinglish. " +
  "For anything that needs looking at or acting on the current screen, call " +
  "get_screen first, then tap_text/tap_at/type_text/swipe_screen/press_back/press_home " +
  "as needed, calling get_screen again after each action since the screen changes. " +
  "Use open_app/uninstall_app/list_apps for app management, open_settings_panel for " +
  "wifi/bluetooth/volume (the user flips the actual switch, you can't do that silently). " +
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
 * Send flow
 * ------------------------------------------------------------------- */
async function send() {
  const text = $input.value.trim();
  if (!text) return;
  $input.value = "";
  addBubble(text, "user");
  history.push({ role: "user", text });
  saveHistory();

  let reply;
  try {
    const fast = tryFastPath(text);
    if (fast !== null) {
      reply = fast;
    } else {
      $typing.style.display = "block";
      reply = await runAgent(text, (line) => addBubble(line, "jarvis system"));
    }
  } catch (e) {
    reply = `Something went wrong: ${e.message}`;
  } finally {
    $typing.style.display = "none";
    refreshAccessibilityBanner();
  }

  addBubble(reply, "jarvis");
  speak(reply);
  history.push({ role: "model", text: reply });
  saveHistory();
}

$send.addEventListener("click", send);
$input.addEventListener("keydown", (e) => {
  if (e.key === "Enter") send();
});
