/**
 * Popup controller — communicates with background.js via chrome.runtime messages.
 */

// ---------------------------------------------------------------------------
// DOM refs
// ---------------------------------------------------------------------------
const $ = (id) => document.getElementById(id);

const statusBadge = $("statusBadge");
const statusDot = $("statusDot");
const statusText = $("statusText");
const configSection = $("configSection");
const statsSection = $("statsSection");
const apiUrlInput = $("apiUrl");
const tokenInput = $("collectorToken");
const projectIdInput = $("projectId");
const saveConfigBtn = $("saveConfigBtn");
const startBtn = $("startBtn");
const pauseBtn = $("pauseBtn");
const stopBtn = $("stopBtn");
const editConfigBtn = $("editConfigBtn");
const pagesScanned = $("pagesScanned");
const pagesErrored = $("pagesErrored");
const errorBar = $("errorBar");
const errorText = $("errorText");

// ---------------------------------------------------------------------------
// State rendering
// ---------------------------------------------------------------------------
function renderState(s) {
    // Status badge
    if (s.isRunning && !s.isPaused) {
        statusDot.className = "status-dot active";
        statusText.textContent = "Scanning...";
    } else if (s.isRunning && s.isPaused) {
        statusDot.className = "status-dot paused";
        statusText.textContent = "Paused";
    } else if (s.hasToken) {
        statusDot.className = "status-dot ready";
        statusText.textContent = "Ready";
    } else {
        statusDot.className = "status-dot";
        statusText.textContent = "Disconnected";
    }

    // Stats
    pagesScanned.textContent = s.pagesScanned || 0;
    pagesErrored.textContent = s.pagesErrored || 0;

    // Error
    if (s.lastError) {
        errorBar.style.display = "block";
        errorText.textContent = s.lastError;
    } else {
        errorBar.style.display = "none";
    }

    // Buttons
    if (s.isRunning) {
        startBtn.style.display = "none";
        pauseBtn.style.display = "inline-flex";
        stopBtn.style.display = "inline-flex";
        pauseBtn.textContent = s.isPaused ? "▶ Resume" : "⏸ Pause";
    } else {
        startBtn.style.display = "inline-flex";
        pauseBtn.style.display = "none";
        stopBtn.style.display = "none";
    }

    // Show config or stats
    if (s.hasToken) {
        configSection.style.display = "none";
        statsSection.style.display = "block";
    } else {
        configSection.style.display = "block";
        statsSection.style.display = "none";
    }

    // Pre-fill inputs
    if (s.apiUrl) apiUrlInput.value = s.apiUrl;
    if (s.projectId) projectIdInput.value = s.projectId;
}

// ---------------------------------------------------------------------------
// Message helpers
// ---------------------------------------------------------------------------
function send(msg) {
    return new Promise((resolve) => {
        chrome.runtime.sendMessage(msg, (resp) => resolve(resp));
    });
}

// ---------------------------------------------------------------------------
// Event listeners
// ---------------------------------------------------------------------------
saveConfigBtn.addEventListener("click", async () => {
    const apiUrl = apiUrlInput.value.trim().replace(/\/+$/, "");
    const collectorToken = tokenInput.value.trim();
    const projectId = projectIdInput.value.trim();

    if (!apiUrl || !collectorToken || !projectId) {
        errorBar.style.display = "block";
        errorText.textContent = "All fields are required";
        return;
    }

    await send({
        type: "CONFIGURE",
        apiUrl,
        collectorToken,
        projectId,
    });

    // Refresh state
    const s = await send({ type: "GET_STATE" });
    renderState(s);
});

startBtn.addEventListener("click", async () => {
    await send({ type: "START" });
    const s = await send({ type: "GET_STATE" });
    renderState(s);
});

pauseBtn.addEventListener("click", async () => {
    await send({ type: "PAUSE" });
    const s = await send({ type: "GET_STATE" });
    renderState(s);
});

stopBtn.addEventListener("click", async () => {
    await send({ type: "STOP" });
    const s = await send({ type: "GET_STATE" });
    renderState(s);
});

editConfigBtn.addEventListener("click", () => {
    configSection.style.display = "block";
    statsSection.style.display = "none";
});

// ---------------------------------------------------------------------------
// Listen for state updates from background
// ---------------------------------------------------------------------------
chrome.runtime.onMessage.addListener((msg) => {
    if (msg.type === "STATE_UPDATE") {
        renderState(msg.state);
    }
});

// ---------------------------------------------------------------------------
// Init
// ---------------------------------------------------------------------------
(async () => {
    const s = await send({ type: "GET_STATE" });
    if (s) renderState(s);
})();
