/* JARVIS, standalone on-device version.
 *
 * No server, no LAN address. Two things power this chat:
 *  1. A small set of deterministic on-device actions (open an app, open a
 *     URL, battery/storage status, vibrate) handled directly via the
 *     `Native` bridge injected by MainActivity.kt -- instant, free, no
 *     network call, and these are REAL actions on the phone, not a demo.
 *  2. Everything else goes to the Gemini API directly from this page,
 *     using the key you pasted on the setup screen, for real
 *     conversational understanding (English/Hindi/Hinglish).
 *
 * Chat history is kept in localStorage (this page runs on its own
 * https://appassets.androidplatform.net origin via WebViewAssetLoader, so
 * storage behaves normally, unlike a bare file:// page).
 */

const STORAGE_KEY = "jarvis_history_v1";
const GEMINI_MODEL = "gemini-2.0-flash";

const $messages = document.getElementById("messages");
const $input = document.getElementById("textInput");
const $send = document.getElementById("sendBtn");
const $typing = document.getElementById("typingIndicator");

/** history entries: {role:"user"|"model", text} -- kept simple (text-only
 * turns) since Gemini's chat endpoint only needs {role, parts:[{text}]}. */
let history = loadHistory();
renderAll();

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
    /* storage can be unavailable in some webview states -- chat still
     * works in-memory for the session, it just won't persist. */
  }
}

function renderAll() {
  $messages.innerHTML = "";
  if (history.length === 0) {
    addBubble(
      "Hi, I'm JARVIS. Ask me to open an app, check your battery/storage, open a website, or just chat.",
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

window.jarvisClearChat = function () {
  history = [];
  saveHistory();
  renderAll();
};

/* ---------------------------------------------------------------------
 * On-device actions. Tried first, before ever calling Gemini, so the
 * common commands are instant and work even with no mobile data/Wi-Fi.
 * ------------------------------------------------------------------- */
const HINGLISH_HINTS = {
  kholo: "open",
  khol: "open",
  "khol do": "open",
  dikhao: "show",
  hilao: "vibrate",
};

function tryNativeAction(raw) {
  let text = raw.trim();
  for (const [hi, en] of Object.entries(HINGLISH_HINTS)) {
    text = text.replace(new RegExp(hi, "ig"), en);
  }
  const lower = text.toLowerCase();

  if (/\bvibrate\b/.test(lower)) {
    Native.vibrate(400);
    return "Done — vibrated.";
  }

  if (/(battery|charge level|charging)/.test(lower)) {
    const res = JSON.parse(Native.batteryInfo());
    const data = JSON.parse(res.message);
    return `Battery: ${data.percent}%${data.charging ? " (charging)" : ""}`;
  }

  if (/(storage|disk space|free space)/.test(lower)) {
    const res = JSON.parse(Native.storageInfo());
    const data = JSON.parse(res.message);
    return `Storage: ${data.free_gb} GB free of ${data.total_gb} GB.`;
  }

  let m = text.match(/\bopen\s+(?:my\s+)?(.+)/i);
  if (!m) m = text.match(/^(.+?)\s+open\.?$/i); // Hindi SOV order, e.g. "chrome open" from "chrome kholo"
  if (m) {
    const target = m[1].trim().replace(/\.$/, "");
    if (/^https?:\/\//i.test(target) || /^www\./i.test(target) || /\.[a-z]{2,}(\/|$)/i.test(target)) {
      const res = JSON.parse(Native.openUrl(target));
      return res.message;
    }
    const res = JSON.parse(Native.openApp(target));
    return res.message;
  }

  return null; // no on-device action matched -- fall through to Gemini
}

/* ---------------------------------------------------------------------
 * Gemini chat completion for everything else.
 * ------------------------------------------------------------------- */
async function askGemini(userText) {
  const apiKey = Native.getApiKey();
  if (!apiKey) {
    return "No Gemini API key is saved. Use the menu (⋮) → Change API key.";
  }

  const contents = history
    .filter((t) => t.text) // skip any malformed entries
    .map((t) => ({ role: t.role, parts: [{ text: t.text }] }));
  contents.push({ role: "user", parts: [{ text: userText }] });

  const url = `https://generativelanguage.googleapis.com/v1beta/models/${GEMINI_MODEL}:generateContent?key=${encodeURIComponent(apiKey)}`;
  const body = {
    contents,
    systemInstruction: {
      parts: [
        {
          text:
            "You are JARVIS, a concise, helpful personal assistant running " +
            "directly on the user's Android phone. You understand English, " +
            "Hindi and Hinglish. You have no tools of your own here (a few " +
            "commands like 'open <app>', battery/storage and vibrate are " +
            "handled before reaching you) -- for everything else, just " +
            "have a helpful, natural conversation. Keep answers brief " +
            "unless asked for detail.",
        },
      ],
    },
  };

  let resp;
  try {
    resp = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch (e) {
    return `Network error reaching Gemini: ${e.message}. Check your phone's internet connection.`;
  }

  if (!resp.ok) {
    let detail = "";
    try {
      detail = (await resp.json()).error?.message || "";
    } catch (e) {
      /* ignore */
    }
    if (resp.status === 400 && /API key/i.test(detail)) {
      return "Gemini rejected the API key. Use the menu (⋮) → Change API key and re-check it.";
    }
    return `Gemini API error (${resp.status}): ${detail || "unknown error"}`;
  }

  const data = await resp.json();
  const text = data.candidates?.[0]?.content?.parts?.map((p) => p.text).join("") || "";
  if (!text) {
    const blockReason = data.promptFeedback?.blockReason;
    return blockReason ? `Gemini declined to answer (${blockReason}).` : "Gemini returned an empty response.";
  }
  return text;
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
    const nativeResult = tryNativeAction(text);
    if (nativeResult !== null) {
      reply = nativeResult;
    } else {
      $typing.style.display = "block";
      reply = await askGemini(text);
    }
  } catch (e) {
    reply = `Something went wrong handling that: ${e.message}`;
  } finally {
    $typing.style.display = "none";
  }

  addBubble(reply, "jarvis");
  history.push({ role: "model", text: reply });
  saveHistory();
}

$send.addEventListener("click", send);
$input.addEventListener("keydown", (e) => {
  if (e.key === "Enter") send();
});
