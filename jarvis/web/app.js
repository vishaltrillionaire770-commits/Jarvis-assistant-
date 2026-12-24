/* JARVIS web UI logic. Talks to the local FastAPI backend over REST + a
 * WebSocket for live step-by-step execution events. The mic button uses
 * the browser's own SpeechRecognition API (Chrome/Edge) for voice input
 * from the page itself -- this is independent of, and in addition to,
 * the Python voice.py always-listening "Hey Jarvis" loop that runs
 * server-side (see run.py --voice). */

const state = {
  apiBase: localStorage.getItem("jarvis_api_base") || window.location.origin,
  apiKey: localStorage.getItem("jarvis_api_key") || "",
  ws: null,
  pendingConfirmMessage: null,
};

const $ = (id) => document.getElementById(id);

function headers() {
  const h = { "Content-Type": "application/json" };
  if (state.apiKey) h["X-API-Key"] = state.apiKey;
  return h;
}

function addMessage(text, cls) {
  const div = document.createElement("div");
  div.className = `msg ${cls}`;
  div.textContent = text;
  $("messages").appendChild(div);
  $("messages").scrollTop = $("messages").scrollHeight;
  return div;
}

function setTaskPanel(html) {
  $("task-panel").innerHTML = html;
}

function appendStepLine(outcome) {
  const panel = $("task-panel");
  if (panel.dataset.empty) {
    panel.innerHTML = "";
    delete panel.dataset.empty;
  }
  const ok = outcome.result ? outcome.result.ok : false;
  const line = document.createElement("div");
  line.className = `step-line ${ok ? "ok" : "bad"}`;
  const detail = outcome.skipped_reason
    ? outcome.skipped_reason
    : ok
    ? outcome.why || outcome.tool
    : (outcome.result && outcome.result.error) || "failed";
  line.textContent = `${outcome.tool}: ${detail}`;
  panel.appendChild(line);
}

function logLine(text) {
  const panel = $("log-panel");
  const line = document.createElement("div");
  line.className = "step-line";
  line.textContent = text;
  panel.prepend(line);
  while (panel.children.length > 40) panel.removeChild(panel.lastChild);
}

async function loadTools() {
  try {
    const res = await fetch(`${state.apiBase}/tools`, { headers: headers() });
    const tools = await res.json();
    $("tools-list").innerHTML = "";
    for (const t of tools) {
      const row = document.createElement("div");
      row.className = "tool-row";
      row.innerHTML = `<span>${t.name}${t.dangerous ? " ⚠" : ""}</span><span class="badge ${t.available ? "ok" : "bad"}">${t.available ? "ready" : "n/a"}</span>`;
      if (!t.available && t.reason) row.title = t.reason;
      $("tools-list").appendChild(row);
    }
  } catch (e) {
    $("tools-list").innerHTML = `<div class="step-line bad">Could not load tools</div>`;
  }
}

async function loadMemory() {
  try {
    const res = await fetch(`${state.apiBase}/memory`, { headers: headers() });
    const mems = await res.json();
    $("memory-list").innerHTML = "";
    if (mems.length === 0) {
      $("memory-list").innerHTML = `<div class="step-line">Nothing remembered yet.</div>`;
    }
    for (const m of mems.slice(0, 20)) {
      const row = document.createElement("div");
      row.className = "mem-row";
      const val = typeof m.value === "string" ? m.value : JSON.stringify(m.value);
      row.innerHTML = `<span title="${val}">${m.kind}: ${val.slice(0, 28)}${val.length > 28 ? "…" : ""}</span>`;
      const del = document.createElement("button");
      del.className = "ghost-btn";
      del.textContent = "✕";
      del.onclick = async () => {
        await fetch(`${state.apiBase}/memory/${m.id}`, { method: "DELETE", headers: headers() });
        loadMemory();
      };
      row.appendChild(del);
      $("memory-list").appendChild(row);
    }
  } catch (e) {
    $("memory-list").innerHTML = `<div class="step-line bad">Could not load memory</div>`;
  }
}

function connectWS() {
  const proto = state.apiBase.startsWith("https") ? "wss" : "ws";
  const base = state.apiBase.replace(/^https?/, proto);
  let url = `${base}/ws/chat`;
  if (state.apiKey) url += `?api_key=${encodeURIComponent(state.apiKey)}`;
  const ws = new WebSocket(url);

  ws.onopen = () => {
    $("status-pill").classList.add("connected");
    $("status-text").textContent = "connected";
  };
  ws.onclose = () => {
    $("status-pill").classList.remove("connected");
    $("status-text").textContent = "disconnected — retrying…";
    setTimeout(connectWS, 2000);
  };
  ws.onerror = () => ws.close();

  ws.onmessage = (ev) => {
    const data = JSON.parse(ev.data);
    if (data.event === "thinking") {
      setTaskPanel("");
      $("task-panel").dataset.empty = "1";
      logLine(`→ ${data.command}`);
    } else if (data.event === "plan") {
      if (data.steps.length === 0) return;
      logLine(`plan: ${data.summary}`);
    } else if (data.event === "clarification") {
      addMessage(data.question, "jarvis");
    } else if (data.event === "step") {
      appendStepLine(data);
      if (data.skipped_reason && data.skipped_reason.toLowerCase().includes("confirmation")) {
        showConfirmCard(data);
      }
    } else if (data.event === "done") {
      addMessage(data.report, "jarvis");
      loadMemory();
    }
  };

  state.ws = ws;
}

function showConfirmCard(outcome) {
  const div = document.createElement("div");
  div.className = "msg jarvis confirm-card";
  div.innerHTML = `<span>JARVIS needs your OK to run <b>${outcome.tool}</b> (${outcome.why || ""}).</span>`;
  const allow = document.createElement("button");
  allow.className = "allow";
  allow.textContent = "Allow";
  allow.onclick = () => {
    div.remove();
    sendMessage(state.pendingConfirmMessage, true);
  };
  const deny = document.createElement("button");
  deny.className = "deny";
  deny.textContent = "Deny";
  deny.onclick = () => div.remove();
  div.appendChild(allow);
  div.appendChild(deny);
  $("messages").appendChild(div);
  $("messages").scrollTop = $("messages").scrollHeight;
}

function sendMessage(text, confirmDangerous = false) {
  if (!text) return;
  state.pendingConfirmMessage = text;
  if (!confirmDangerous) addMessage(text, "user");
  if (state.ws && state.ws.readyState === WebSocket.OPEN) {
    state.ws.send(JSON.stringify({ message: text, confirm_dangerous: confirmDangerous }));
  } else {
    addMessage("Not connected to JARVIS yet — retrying connection…", "system");
  }
}

$("send-btn").onclick = () => {
  const val = $("text-input").value.trim();
  $("text-input").value = "";
  sendMessage(val);
};
$("text-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter") $("send-btn").click();
});

$("clear-memory-btn").onclick = async () => {
  if (!confirm("Delete ALL stored memory?")) return;
  await fetch(`${state.apiBase}/memory`, { method: "DELETE", headers: headers() });
  loadMemory();
};

$("settings-btn").onclick = () => {
  const panel = $("settings-panel");
  panel.style.display = panel.style.display === "none" ? "block" : "none";
};
$("api-key-input").value = state.apiKey;
$("api-base-input").value = state.apiBase;
$("api-key-input").onchange = (e) => {
  state.apiKey = e.target.value;
  localStorage.setItem("jarvis_api_key", state.apiKey);
  connectWS();
};
$("api-base-input").onchange = (e) => {
  state.apiBase = e.target.value;
  localStorage.setItem("jarvis_api_base", state.apiBase);
  loadTools();
  loadMemory();
  connectWS();
};

/* --- Browser-native voice input (separate from the Python voice loop) --- */
const SpeechRecognitionImpl = window.SpeechRecognition || window.webkitSpeechRecognition;
let recognizer = null;
if (SpeechRecognitionImpl) {
  recognizer = new SpeechRecognitionImpl();
  recognizer.continuous = false;
  recognizer.interimResults = false;
  recognizer.onresult = (ev) => {
    const text = ev.results[0][0].transcript;
    $("text-input").value = text;
    sendMessage(text);
  };
  recognizer.onend = () => {
    $("mic-btn").classList.remove("listening");
    $("waveform").classList.remove("active");
  };
  $("mic-btn").onclick = () => {
    if ($("mic-btn").classList.contains("listening")) {
      recognizer.stop();
      return;
    }
    $("mic-btn").classList.add("listening");
    $("waveform").classList.add("active");
    recognizer.start();
  };
} else {
  $("mic-btn").title = "Voice input needs a browser that supports the Web Speech API (e.g. Chrome/Edge)";
  $("mic-btn").style.opacity = "0.4";
}

loadTools();
loadMemory();
connectWS();

/* --- PWA: service worker + "Install app" affordance --- */
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/service-worker.js").catch((err) => {
      console.warn("JARVIS: service worker registration failed", err);
    });
  });
}

let deferredInstallPrompt = null;
window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault();
  deferredInstallPrompt = e;
  const btn = document.createElement("button");
  btn.className = "ghost-btn";
  btn.textContent = "Install app";
  btn.style.marginLeft = "8px";
  btn.onclick = async () => {
    if (!deferredInstallPrompt) return;
    deferredInstallPrompt.prompt();
    await deferredInstallPrompt.userChoice;
    deferredInstallPrompt = null;
    btn.remove();
  };
  document.querySelector("header#topbar > div:last-child").appendChild(btn);
});
