/**
 * 1Click SEO Collector — Background Service Worker (Manifest V3)
 *
 * Polls the backend for URLs that need client-side fetching,
 * fetches them using the browser's native fetch (residential IP),
 * and sends the HTML back to the backend for analysis.
 */

// ---------------------------------------------------------------------------
// Configuration
// ---------------------------------------------------------------------------
const POLL_INTERVAL_MS = 10_000;   // Poll for new tasks every 10s
const HEARTBEAT_INTERVAL_MS = 30_000;
const MAX_CONCURRENT = 3;
const RETRY_DELAY_MS = 5_000;

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------
let state = {
  apiUrl: "",
  collectorToken: "",
  projectId: "",
  isRunning: false,
  isPaused: false,
  pagesScanned: 0,
  pagesErrored: 0,
  lastError: null,
  collectorId: `ext-${crypto.randomUUID().slice(0, 8)}`,
};

let pollTimer = null;
let heartbeatTimer = null;

// ---------------------------------------------------------------------------
// Storage helpers
// ---------------------------------------------------------------------------
async function loadState() {
  const data = await chrome.storage.local.get([
    "apiUrl", "collectorToken", "projectId", "pagesScanned", "pagesErrored",
  ]);
  if (data.apiUrl) state.apiUrl = data.apiUrl;
  if (data.collectorToken) state.collectorToken = data.collectorToken;
  if (data.projectId) state.projectId = data.projectId;
  if (data.pagesScanned) state.pagesScanned = data.pagesScanned;
  if (data.pagesErrored) state.pagesErrored = data.pagesErrored;
}

async function saveState() {
  await chrome.storage.local.set({
    apiUrl: state.apiUrl,
    collectorToken: state.collectorToken,
    projectId: state.projectId,
    pagesScanned: state.pagesScanned,
    pagesErrored: state.pagesErrored,
  });
}

// ---------------------------------------------------------------------------
// API helpers
// ---------------------------------------------------------------------------
async function apiRequest(method, path, body = null) {
  const url = `${state.apiUrl}${path}`;
  const headers = {
    "X-Collector-Key": state.collectorToken,
    "Content-Type": "application/json",
  };

  const opts = { method, headers };
  if (body) opts.body = JSON.stringify(body);

  const resp = await fetch(url, opts);
  if (!resp.ok) {
    const text = await resp.text().catch(() => "");
    throw new Error(`API ${resp.status}: ${text.slice(0, 200)}`);
  }
  return resp.json();
}

// ---------------------------------------------------------------------------
// Core: Fetch a single URL and send HTML to backend
// ---------------------------------------------------------------------------
async function processTask(task) {
  try {
    // Fetch the page using the browser's native fetch (residential IP)
    const resp = await fetch(task.url, {
      method: "GET",
      headers: {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.6",
        "Accept-Encoding": "gzip, deflate, br",
        "DNT": "1",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
      },
      redirect: "follow",
      credentials: "omit",
    });

    const contentType = resp.headers.get("content-type") || "text/html";

    // Only process HTML responses
    if (!contentType.includes("text/html") && !contentType.includes("application/xhtml")) {
      console.log(`[Collector] Skipping non-HTML: ${task.url} (${contentType})`);
      return;
    }

    const html = await resp.text();

    // Truncate to 2MB to avoid massive payloads
    const htmlTruncated = html.length > 2_000_000 ? html.slice(0, 2_000_000) : html;

    // Send to backend
    await apiRequest("POST", "/collector/ingest", {
      url: task.url,
      html: htmlTruncated,
      job_id: task.job_id,
      url_key: task.url_key,
      status_code: resp.status,
      content_type: contentType,
      collector_id: state.collectorId,
    });

    state.pagesScanned++;
    console.log(`[Collector] ✅ ${task.url} (${html.length} bytes)`);
  } catch (err) {
    state.pagesErrored++;
    state.lastError = err.message;
    console.error(`[Collector] ❌ ${task.url}: ${err.message}`);
  }
}

// ---------------------------------------------------------------------------
// Core: Poll loop
// ---------------------------------------------------------------------------
async function pollAndProcess() {
  if (!state.isRunning || state.isPaused) return;
  if (!state.apiUrl || !state.collectorToken || !state.projectId) return;

  try {
    const data = await apiRequest("GET", `/collector/tasks/${state.projectId}`);
    const tasks = data.tasks || [];

    if (tasks.length === 0) {
      console.log("[Collector] No pending tasks");
      return;
    }

    console.log(`[Collector] Got ${tasks.length} tasks`);

    // Process tasks in batches of MAX_CONCURRENT
    for (let i = 0; i < tasks.length; i += MAX_CONCURRENT) {
      if (!state.isRunning || state.isPaused) break;

      const batch = tasks.slice(i, i + MAX_CONCURRENT);
      await Promise.allSettled(batch.map(t => processTask(t)));
    }

    await saveState();
    broadcastState();
  } catch (err) {
    state.lastError = err.message;
    console.error(`[Collector] Poll error: ${err.message}`);
  }
}

// ---------------------------------------------------------------------------
// Core: Heartbeat
// ---------------------------------------------------------------------------
async function sendHeartbeat() {
  if (!state.isRunning || !state.apiUrl || !state.collectorToken) return;
  try {
    await apiRequest("POST", "/collector/heartbeat", {
      collector_id: state.collectorId,
      pages_count: 0,
    });
  } catch (err) {
    console.error(`[Collector] Heartbeat failed: ${err.message}`);
  }
}

// ---------------------------------------------------------------------------
// Start / Stop
// ---------------------------------------------------------------------------
function startCollector() {
  if (state.isRunning) return;
  state.isRunning = true;
  state.isPaused = false;
  state.lastError = null;

  // Initial poll
  pollAndProcess();

  // Set up recurring poll
  pollTimer = setInterval(pollAndProcess, POLL_INTERVAL_MS);
  heartbeatTimer = setInterval(sendHeartbeat, HEARTBEAT_INTERVAL_MS);

  broadcastState();
  console.log("[Collector] Started");
}

function stopCollector() {
  state.isRunning = false;
  state.isPaused = false;

  if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
  if (heartbeatTimer) { clearInterval(heartbeatTimer); heartbeatTimer = null; }

  broadcastState();
  console.log("[Collector] Stopped");
}

function pauseCollector() {
  state.isPaused = !state.isPaused;
  broadcastState();
  console.log(`[Collector] ${state.isPaused ? "Paused" : "Resumed"}`);
}

// ---------------------------------------------------------------------------
// Message handling (popup ↔ background)
// ---------------------------------------------------------------------------
function broadcastState() {
  chrome.runtime.sendMessage({
    type: "STATE_UPDATE",
    state: {
      isRunning: state.isRunning,
      isPaused: state.isPaused,
      pagesScanned: state.pagesScanned,
      pagesErrored: state.pagesErrored,
      lastError: state.lastError,
      apiUrl: state.apiUrl,
      projectId: state.projectId,
      hasToken: !!state.collectorToken,
    },
  }).catch(() => {/* popup may be closed */ });
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  (async () => {
    switch (msg.type) {
      case "GET_STATE":
        sendResponse({
          isRunning: state.isRunning,
          isPaused: state.isPaused,
          pagesScanned: state.pagesScanned,
          pagesErrored: state.pagesErrored,
          lastError: state.lastError,
          apiUrl: state.apiUrl,
          projectId: state.projectId,
          hasToken: !!state.collectorToken,
        });
        break;

      case "CONFIGURE":
        state.apiUrl = msg.apiUrl || state.apiUrl;
        state.collectorToken = msg.collectorToken || state.collectorToken;
        state.projectId = msg.projectId || state.projectId;
        await saveState();
        broadcastState();
        sendResponse({ ok: true });
        break;

      case "START":
        startCollector();
        sendResponse({ ok: true });
        break;

      case "STOP":
        stopCollector();
        sendResponse({ ok: true });
        break;

      case "PAUSE":
        pauseCollector();
        sendResponse({ ok: true });
        break;

      case "RESET_STATS":
        state.pagesScanned = 0;
        state.pagesErrored = 0;
        state.lastError = null;
        await saveState();
        broadcastState();
        sendResponse({ ok: true });
        break;

      default:
        sendResponse({ error: "Unknown message type" });
    }
  })();
  return true; // keep sendResponse channel open for async
});

// ---------------------------------------------------------------------------
// Init
// ---------------------------------------------------------------------------
loadState().then(() => {
  console.log("[Collector] Loaded state, apiUrl:", state.apiUrl);
});
