/* JARVIS, standalone on-device AGENT.
 *
 * Two layers:
 *  1. A few instant, deterministic shortcuts (open app, battery, storage,
 *     vibrate) handled directly via the `Native` bridge -- no network, no
 *     Gemini call, for the most common one-shot asks.
 *  2. A real tool-using agent loop: Gemini decides, turn by turn, which
 *     on-device action to take next (including reading the actual screen
 *     contents and tapping/typing/scrolling via Android's Accessibility
 *     API), executes it through `Native`, sees the result, and decides
 *     the next step -- up to MAX_AGENT_STEPS -- before giving a final
 *     answer. This is what makes it an agent that can operate the phone,
 *     not a chatbot that only talks about it.
 *
 * Screen control (tap/type/scroll/read-screen) only works once the user
 * has turned on JARVIS's Accessibility service (Settings > Accessibility
 * -- there's a button for this on first launch, and a banner here if it's
 * still off). Without it, those tool calls return a clear message saying
 * so, which the agent reports back to the user instead of silently
 * failing or pretending to have done it.
 */

const STORAGE_KEY = "jarvis_history_v2";
const GEMINI_MODEL = "gemini-3.8-flash"; // gemini-2.0-flash was retired; this is what the live API now reports as current.
const MAX_AGENT_STEPS = 8;

const $messages = document.getElementById("messages");
const $input = document.getElementById("textInput");
const $send = document.getElementById("sendBtn");
const $typing = document.getElementById("typingIndicator");
const $a11yBanner = document.getElementById("a11yBanner");

/** history entries: {role:"user"|"model", text} -- the simple chat log
 * shown to the user and persisted. Agent tool-call scratch-work (the
 * get_screen/tap_text/etc. exchanges) is kept only for the duration of
 * one send() call, not stored here, so the saved history stays readable. */
let history = loadHistory();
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
      "Hi, I'm JARVIS. I can chat, or actually control this phone: open apps, tap/type/scroll on screen, check battery/storage. Try \"open settings and turn on wifi\".",
      "jarvis system"
    );
  }
  for (const turn of history) {
    addBubble(turn.text, turn.role === "user" ? "user" : "jarvis", turn.step);
  }
}
function addBubble(text, cls, isStep) {
  const div = document.createElement("div");
  div.className = `msg ${cls}${isStep ? " step" : ""}`;
  div.textContent = text;
  $messages.appendChild(div);
  $messages.scrollTop = $messages.scrollHeight;
  return div;
}

function refreshAccessibilityBanner() {
  try {
    const enabled = Native.isAccessibilityEnabled();
    $a11yBanner.style.display = enabled ? "none" : "block";
  } catch (e) {
    $a11yBanner.style.display = "none";
  }
}
$a11yBanner.addEventListener("click", () => Native.openAccessibilitySettings());
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) refreshAccessibilityBanner(); // user likely just came back from Settings
});

window.jarvisClearChat = function () {
  history = [];
  saveHistory();
  renderAll();
};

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
  // Simple single-step "open <app>" / "<app> open" (Hindi SOV order) only
  // -- anything with more than one step (e.g. "open X and tap Y") falls
  // through to the full agent loop below.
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
          "Get the visible, interactive elements currently on screen (buttons, links, text fields, switches), each with its label and tap coordinates. Call this first whenever you need to interact with whatever app/screen is currently open, and again after each tap/scroll since the screen will have changed.",
        parameters: { type: "object", properties: {} },
      },
      {
        name: "tap_text",
        description: "Tap the on-screen element whose visible label best matches this text.",
        parameters: { type: "object", properties: { target: { type: "string" } }, required: ["target"] },
      },
      {
        name: "tap_at",
        description: "Tap at exact screen coordinates (use x/y from get_screen).",
        parameters: { type: "object", properties: { x: { type: "integer" }, y: { type: "integer" } }, required: ["x", "y"] },
      },
      {
        name: "swipe_screen",
        description: "Swipe/scroll the screen. direction: up, down, left or right.",
        parameters: { type: "object", properties: { direction: { type: "string" } }, required: ["direction"] },
      },
      {
        name: "type_text",
        description: "Type text into whichever field is currently focused. Tap the field first (tap_text/tap_at) if nothing is focused yet.",
        parameters: { type: "object", properties: { text: { type: "string" } }, required: ["text"] },
      },
      { name: "press_back", description: "Press the Android back button.", parameters: { type: "object", properties: {} } },
      { name: "press_home", description: "Go to the home screen.", parameters: { type: "object", properties: {} } },
      {
        name: "open_app",
        description: "Launch an installed app by its name.",
        parameters: { type: "object", properties: { name: { type: "string" } }, required: ["name"] },
      },
      {
        name: "open_url",
        description: "Open a URL/website in the browser.",
        parameters: { type: "object", properties: { url: { type: "string" } }, required: ["url"] },
      },
      { name: "battery_status", description: "Get battery percentage and charging state.", parameters: { type: "object", properties: {} } },
      { name: "storage_status", description: "Get free/total device storage.", parameters: { type: "object", properties: {} } },
      { name: "vibrate", description: "Briefly vibrate the phone.", parameters: { type: "object", properties: {} } },
    ],
  },
];

function runTool(name, args) {
  args = args || {};
  switch (name) {
    case "get_screen":
      return JSON.parse(Native.getScreenContent());
    case "tap_text":
      return JSON.parse(Native.tapText(String(args.target || "")));
    case "tap_at":
      return JSON.parse(Native.tapAt(Math.round(args.x || 0), Math.round(args.y || 0)));
    case "swipe_screen":
      return JSON.parse(Native.swipeScreen(String(args.direction || "down")));
    case "type_text":
      return JSON.parse(Native.typeText(String(args.text || "")));
    case "press_back":
      return JSON.parse(Native.pressBack());
    case "press_home":
      return JSON.parse(Native.pressHome());
    case "open_app":
      return JSON.parse(Native.openApp(String(args.name || "")));
    case "open_url":
      return JSON.parse(Native.openUrl(String(args.url || "")));
    case "battery_status":
      return JSON.parse(JSON.parse(Native.batteryInfo()).message || "{}");
    case "storage_status":
      return JSON.parse(JSON.parse(Native.storageInfo()).message || "{}");
    case "vibrate":
      Native.vibrate(400);
      return { ok: true, message: "Vibrated." };
    default:
      return { ok: false, message: `Unknown tool "${name}".` };
  }
}

const SYSTEM_INSTRUCTION =
  "You are JARVIS, an agent that can actually operate the user's Android phone, " +
  "not just talk about it. You understand English, Hindi and Hinglish. " +
  "For anything that needs looking at or acting on the current screen, call " +
  "get_screen first, then tap_text/tap_at/type_text/swipe_screen/press_back/press_home " +
  "as needed, calling get_screen again after each action since the screen changes. " +
  "Use open_app to launch apps by name. If a tool reports that accessibility control " +
  "isn't turned on, tell the user plainly to enable it (tap the banner at the top of " +
  "the chat, or Settings > Accessibility > JARVIS) rather than pretending the action " +
  "happened. Narrate briefly what you're doing, then give one final, concise answer. " +
  "Don't call tools for things that don't need them -- just answer normally.";

async function callGemini(contents) {
  const apiKey = Native.getApiKey();
  if (!apiKey) throw new Error("No Gemini API key saved. Use menu (⋮) → Change API key.");

  const url = `https://generativelanguage.googleapis.com/v1beta/models/${GEMINI_MODEL}:generateContent?key=${encodeURIComponent(apiKey)}`;
  const resp = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      contents,
      tools: TOOLS,
      systemInstruction: { parts: [{ text: SYSTEM_INSTRUCTION }] },
    }),
  });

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

/** Runs the full think → act → observe loop for one user message. Returns
 * the final text reply. `onStep` is called with a short human-readable
 * line for each tool call, so the UI can show its work as it goes. */
async function runAgent(userText, onStep) {
  const contents = history
    .filter((t) => t.text && !t.step)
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
  history.push({ role: "model", text: reply });
  saveHistory();
}

$send.addEventListener("click", send);
$input.addEventListener("keydown", (e) => {
  if (e.key === "Enter") send();
});
