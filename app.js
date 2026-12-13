(() => {
  "use strict";

  const $ = id => document.getElementById(id);
  const STORAGE_KEY = "messageStudioSettings";
  const MESSAGE_KEY = "messageStudioMessages";
  const STORAGE_VERSION = 2;
  const COMPANION_URL = "http://127.0.0.1:8766";
  const MAX_MESSAGES_PER_RUN = 500;
  const COMPANION_STATUS_TIMEOUT = 8000;
  const fields = [
    "messageInput", "oneMessage", "loops", "lineDelay", "cycleDelay",
    "startNumber", "numberStep", "randomDelay", "randomMin", "randomMax",
    "confirmClear", "showPreview"
  ];
  const defaults = {
    messageInput: "", oneMessage: false, loops: "1", lineDelay: "2",
    cycleDelay: "5", startNumber: "1", numberStep: "1",
    randomDelay: false, randomMin: "2", randomMax: "3",
    confirmClear: true, showPreview: true
  };

  let nextIndex = 0;
  let toastTimer = null;
  let sessionTimer = null;
  let countdownTimer = null;
  let sessionRunning = false;
  let sessionCycle = 0;
  let sessionMessage = 0;
  let sessionRunId = 0;
  let cancelSessionWait = null;
  let nextAt = 0;
  let undoStack = [];
  let redoStack = [];
  let lastEditorValue = "";
  let saveTimer = null;
  let sentThisRun = 0;

  function notify(message) {
    const toast = $("toast");
    if (!toast) return;
    toast.textContent = message;
    toast.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove("show"), 2600);
  }

  function setSaveStatus(message, failed = false) {
    const status = $("saveStatus");
    if (!status) return;
    status.textContent = message;
    status.classList.toggle("save-error", failed);
    status.classList.toggle("save-ok", !failed);
  }

  function readSettings() {
    const result = {};
    for (const id of fields) {
      const element = $(id);
      if (!element) continue;
      result[id] = element.type === "checkbox" ? element.checked : element.value;
    }
    return result;
  }

  function applySettings(data) {
    const safe = data && typeof data === "object" ? data : {};
    for (const id of fields) {
      const element = $(id);
      if (!element) continue;
      const value = safe[id] ?? defaults[id];
      if (element.type === "checkbox") element.checked = Boolean(value);
      else if (id === "lineDelay") element.value = String(Math.max(2, Number(value) || 2));
      else if (id === "randomMin") element.value = String(Math.max(2, Number(value) || 2));
      else if (id === "randomMax") element.value = String(Math.max(Number($("randomMin").value) || 2, Number(value) || 3));
      else element.value = String(value);
    }
    $("randomFields").hidden = !$("randomDelay").checked;
    render();
  }

  // Synchronous localStorage writes make each keystroke durable before the
  // browser closes or the installed app is dismissed.
  function saveSettings(showError = true) {
    try {
      const settings = readSettings();
      const serialized = JSON.stringify({
        version: STORAGE_VERSION,
        savedAt: new Date().toISOString(),
        settings
      });
      // Store the draft separately and in the settings bundle for recovery
      // across versions. Both writes are synchronous before the UI reports Saved.
      localStorage.setItem(MESSAGE_KEY, settings.messageInput || "");
      localStorage.setItem(STORAGE_KEY, serialized);
      setSaveStatus("Saved on this device");
      return true;
    } catch (error) {
      setSaveStatus("Not saved — browser storage unavailable", true);
      if (showError) notify("Couldn't save. Check that browser storage is enabled and not full.");
      return false;
    }
  }

  function loadSettings() {
    let settings = { ...defaults };
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        const stored = parsed && parsed.settings ? parsed.settings : parsed;
        if (stored && typeof stored === "object") settings = { ...settings, ...stored };
      }
      // Prefer the dedicated draft when it contains text. Older builds could
      // leave an empty dedicated key behind, which must not erase a valid
      // messageInput saved inside the settings object.
      const draft = localStorage.getItem(MESSAGE_KEY);
      const savedMessages = typeof settings.messageInput === "string" ? settings.messageInput : "";
      if (draft !== null && (draft.length > 0 || savedMessages.length === 0)) {
        settings.messageInput = draft;
      } else {
        settings.messageInput = savedMessages;
      }
    } catch (error) {
      setSaveStatus("Saved data couldn't be read", true);
    }
    return settings;
  }

  function restoreSettings() {
    applySettings(loadSettings());
    lastEditorValue = $("messageInput").value;
  }

  function getMessages() {
    const raw = $("messageInput").value;
    if ($("oneMessage").checked) return raw.trim() ? [raw] : [];
    return raw.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
  }

  function renderedMessages() {
    const start = Number($("startNumber").value) || 0;
    const step = Number($("numberStep").value) || 0;
    return getMessages().map((message, index) =>
      message.replace(/\{n\}/g, String(start + index * step))
    );
  }

  function render() {
    const messages = renderedMessages();
    $("messageCount").textContent = `${messages.length} message${messages.length === 1 ? "" : "s"}`;
    $("charCount").textContent = `${$("messageInput").value.length} characters`;
    $("previewCount").textContent = messages.length ? `${messages.length} ready to send` : "Nothing to preview yet";
    const list = $("previewList");
    list.replaceChildren();

    if (!messages.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "Your message previews will appear here.";
      list.append(empty);
    } else {
      messages.forEach((message, index) => {
        const row = document.createElement("div");
        row.className = "preview-item";
        const content = document.createElement("div");
        content.className = "preview-text";
        content.textContent = message;
        row.append(content);
        if ($("showPreview").checked) {
          const button = document.createElement("button");
          button.type = "button";
          button.className = "copy-one";
          button.textContent = "Copy";
          button.addEventListener("click", () => copyText(message, `Message ${index + 1} copied`));
          row.append(button);
        }
        list.append(row);
      });
    }
    updateSessionUI();
  }

  async function copyText(text, successMessage) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
      } else {
        throw new Error("Clipboard API unavailable");
      }
      notify(successMessage);
      return true;
    } catch (error) {
      const area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.left = "-9999px";
      document.body.append(area);
      area.select();
      let copied = false;
      try { copied = document.execCommand("copy"); } catch (_) {}
      area.remove();
      notify(copied ? successMessage : "Clipboard access was blocked by your browser");
      return copied;
    }
  }

  function copyAll() {
    const messages = renderedMessages();
    if (!messages.length) return notify("Add a message first");
    copyText(messages.join("\n"), "All messages copied");
  }

  function copyNext() {
    const messages = renderedMessages();
    if (!messages.length) return notify("Add a message first");
    if (nextIndex >= messages.length) nextIndex = 0;
    const index = nextIndex++;
    copyText(messages[index], `Copied message ${index + 1} of ${messages.length}`);
  }

  function updateSessionUI() {
    const messages = renderedMessages();
    $("sessionStatus").textContent = sessionRunning ? "Running" : "Stopped";
    $("sessionStatus").className = `session-status ${sessionRunning ? "running" : "stopped"}`;
    $("startBtn").disabled = sessionRunning;
    $("stopBtn").disabled = !sessionRunning;
    $("restartBtn").disabled = !renderedMessages().length;
    $("sessionProgress").style.width = `${messages.length ? Math.min(100, sessionMessage / messages.length * 100) : 0}%`;
    $("sessionPosition").textContent = sessionRunning
      ? `Cycle ${sessionCycle + 1} · Message ${Math.min(sessionMessage + 1, messages.length)} of ${messages.length}`
      : "Ready to start";
    if (!sessionRunning) $("sessionCountdown").textContent = "—";
  }

  function stopSession(message = "Session stopped") {
    sessionRunning = false;
    sessionRunId++;
    clearTimeout(sessionTimer);
    clearInterval(countdownTimer);
    sessionTimer = countdownTimer = null;
    if (cancelSessionWait) {
      const cancel = cancelSessionWait;
      cancelSessionWait = null;
      cancel();
    }
    updateSessionUI();
    if (message) notify(message);
  }

  function getDelay() {
    let seconds = Math.max(0, Number($("lineDelay").value) || 0);
    if ($("randomDelay").checked) {
      const min = Math.max(0, Number($("randomMin").value) || 0);
      const max = Math.max(min, Number($("randomMax").value) || min);
      seconds = min + Math.random() * (max - min);
    }
    return Math.max(2, seconds) * 1000;
  }

  function waitForNext(milliseconds, runId) {
    return new Promise(resolve => {
      if (!sessionRunning || runId !== sessionRunId) return resolve();
      clearTimeout(sessionTimer);
      clearInterval(countdownTimer);
      nextAt = Date.now() + milliseconds;
      let finished = false;
      const finish = () => {
        if (finished) return;
        finished = true;
        clearTimeout(sessionTimer);
        clearInterval(countdownTimer);
        sessionTimer = countdownTimer = null;
        if (cancelSessionWait === finish) cancelSessionWait = null;
        resolve();
      };
      cancelSessionWait = finish;
      const update = () => {
        if (!sessionRunning || runId !== sessionRunId) return finish();
        const left = Math.max(0, nextAt - Date.now());
        $("sessionCountdown").textContent = `Next send in ${(left / 1000).toFixed(1)}s`;
      };
      update();
      countdownTimer = setInterval(update, 100);
      sessionTimer = setTimeout(finish, milliseconds);
    });
  }

  async function sessionStep(runId) {
    if (!sessionRunning || runId !== sessionRunId) return;
    const messages = renderedMessages();
    if (!messages.length) return stopSession("Add messages before starting");
    if (sessionMessage >= messages.length) {
      sessionCycle++;
      sessionMessage = 0;
      const limit = Math.max(0, Number($("loops").value) || 0);
      if (limit > 0 && sessionCycle >= limit) return stopSession("Session completed");
      await waitForNext(Math.max(0, Number($("cycleDelay").value) || 0) * 1000, runId);
      if (sessionRunning && runId === sessionRunId) sessionStep(runId);
      return;
    }
    const index = sessionMessage;
    if (sentThisRun >= MAX_MESSAGES_PER_RUN) return stopSession(`Safety limit reached (${MAX_MESSAGES_PER_RUN} messages)`);
    try {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 25000);
      let response;
      try {
        response = await fetch(`${COMPANION_URL}/send`, {
          method: "POST",
          cache: "no-store",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ message: messages[index] }),
          signal: controller.signal
        });
      } finally {
        clearTimeout(timeout);
      }
      const result = await response.json().catch(() => ({}));
      if (!response.ok || !result.ok) {
        const error = new Error(result.error || `Local companion error (${response.status})`);
        error.retryAfter = Number(result.retryAfter) || 0;
        throw error;
      }
    } catch (error) {
      if (sessionRunning && runId === sessionRunId) {
        if (error.retryAfter > 0) {
          const pauseMs = Math.ceil(error.retryAfter * 1000) + 500;
          notify(`Discord rate limit reached. Resuming in ${Math.ceil(pauseMs / 1000)} seconds.`);
          await waitForNext(pauseMs, runId);
          if (sessionRunning && runId === sessionRunId) sessionStep(runId);
          return;
        }
        const reason = error.name === "AbortError" ? "The Discord request did not respond within 25 seconds." : error.message;
        stopSession(/^Send failed:/i.test(reason) ? reason : `Send failed: ${reason}`);
      }
      return;
    }
    if (!sessionRunning || runId !== sessionRunId) return;
    sentThisRun++;
    sessionMessage++;
    updateSessionUI();
    await waitForNext(getDelay(), runId);
    if (sessionRunning && runId === sessionRunId) sessionStep(runId);
  }

  async function companionRequest(path, options = {}) {
    const response = await fetch(`${COMPANION_URL}${path}`, {
      cache: "no-store",
      ...options
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok || result.ok === false) {
      throw new Error(result.error || `Message Studio desktop connection failed (${response.status}).`);
    }
    return result;
  }

  async function checkCompanionStatus(signal) {
    const status = await companionRequest("/status", { signal });
    if (status.service !== "message-studio-companion") {
      throw new Error("The local Message Studio desktop connection returned an unexpected response. Reopen the desktop app.");
    }
    return {
      ...status,
      configured: status.configured === true,
      version: status.version || "ready"
    };
  }

  function setBotConnectionStatus(message, connected = false, failed = false) {
    const label = $("botConnectionStatus");
    const badge = $("botConnectionBadge");
    if (label) label.textContent = message;
    if (badge) {
      badge.textContent = connected ? "Connected" : failed ? "Connection error" : "Not connected";
      badge.className = `session-status ${connected ? "running" : "stopped"}`;
    }
  }

  async function refreshBotConnectionStatus(showToast = false) {
    try {
      const status = await checkCompanionStatus();
      if (status.configured) {
        const destination = status.channelName ? `#${status.channelName}` : `channel ${status.channelId}`;
        setBotConnectionStatus(`Connected as ${status.botName || "Discord bot"} · ${destination}. The bot sends independently of Discord's desktop window.`, true);
        if (showToast) notify("Discord bot connection verified");
        if (status.channelId) $("channelIdInput").value = status.channelId;
      } else {
        const detail = status.configurationError || "No bot is connected. Enter a bot token and channel ID to configure delivery.";
        setBotConnectionStatus(detail);
        if (showToast) notify("No Discord bot is connected");
      }
      return status;
    } catch (error) {
      setBotConnectionStatus(`Desktop connection unavailable: ${error.message}`, false, true);
      if (showToast) notify(error.message);
      throw error;
    }
  }

  async function saveBotConnection() {
    const tokenInput = $("botTokenInput");
    const channelInput = $("channelIdInput");
    const button = $("saveBotConnectionBtn");
    const token = tokenInput.value.trim();
    const channelId = channelInput.value.trim();
    if (!token) return notify("Enter your Discord bot token");
    if (!/^\d{17,20}$/.test(channelId)) return notify("Enter a valid Discord channel ID");

    button.disabled = true;
    button.textContent = "Verifying…";
    setBotConnectionStatus("Verifying the bot token and checking channel access…");
    try {
      const result = await companionRequest("/configure", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ botToken: token, channelId })
      });
      tokenInput.value = "";
      channelInput.value = result.channelId || channelId;
      setBotConnectionStatus(`Connected as ${result.botName || "Discord bot"} · #${result.channelName || result.channelId}. The token is encrypted on this Windows account.`, true);
      notify("Discord bot connected successfully");
    } catch (error) {
      setBotConnectionStatus(error.message, false, true);
      notify(error.message);
    } finally {
      button.disabled = false;
      button.textContent = "Connect bot";
    }
  }

  async function disconnectBot() {
    const button = $("disconnectBotBtn");
    button.disabled = true;
    try {
      await companionRequest("/disconnect", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      $("botTokenInput").value = "";
      setBotConnectionStatus("Discord bot disconnected. The locally encrypted token was deleted.");
      notify("Discord bot disconnected");
    } catch (error) {
      setBotConnectionStatus(error.message, false, true);
      notify(error.message);
    } finally {
      button.disabled = false;
    }
  }

  function startSession() {
    if (sessionRunning) return;
    if (!renderedMessages().length) return notify("Add messages before starting");
    sessionRunning = true;
    sentThisRun = 0;
    sessionCycle = 0;
    sessionMessage = 0;
    const runId = ++sessionRunId;
    updateSessionUI();
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), COMPANION_STATUS_TIMEOUT);
    checkCompanionStatus(controller.signal)
      .then(status => {
        if (!status.configured) {
          throw new Error("Connect a Discord bot in Settings before starting. Discord does not need to be open.");
        }
        return status;
      })
      .then(async status => {
        if (sessionRunning && runId === sessionRunId) {
          await companionRequest("/session-start", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
          if (!sessionRunning || runId !== sessionRunId) return;
          notify(`Connected as ${status.botName || "Discord bot"} · ${status.channelName || status.channelId}`);
          sessionStep(runId);
        }
      })
      .catch(error => {
        if (sessionRunning && runId === sessionRunId) {
          const reason = error.name === "AbortError"
            ? "The local companion did not respond. Restart it with open_message_studio.vbs."
            : error.message;
          stopSession(reason);
        }
      })
      .finally(() => clearTimeout(timeout));
  }

  function restartSession() {
    if (!renderedMessages().length) return notify("Add messages before restarting");
    stopSession("");
    nextIndex = 0;
    startSession();
    notify("Session restarted from the first message");
  }

  function recordHistory(value) {
    if (value === lastEditorValue) return;
    undoStack.push(lastEditorValue);
    if (undoStack.length > 100) undoStack.shift();
    redoStack = [];
    lastEditorValue = value;
    updateHistoryButtons();
  }

  function updateHistoryButtons() {
    $("undoBtn").disabled = undoStack.length === 0;
    $("redoBtn").disabled = redoStack.length === 0;
  }

  function rememberCurrentEditorState() {
    const current = $("messageInput").value;
    undoStack.push(current);
    if (undoStack.length > 100) undoStack.shift();
    redoStack = [];
    lastEditorValue = current;
    updateHistoryButtons();
  }

  function setEditorValue(value) {
    $("messageInput").value = value;
    lastEditorValue = value;
    render();
    saveSettings();
    updateHistoryButtons();
  }

  function undo() {
    if (!undoStack.length) return;
    redoStack.push($("messageInput").value);
    setEditorValue(undoStack.pop());
  }

  function redo() {
    if (!redoStack.length) return;
    undoStack.push($("messageInput").value);
    setEditorValue(redoStack.pop());
  }

  function cleanMessages(mode) {
    const input = $("messageInput");
    const lines = input.value.split(/\r?\n/);
    let result;
    if (mode === "trim") result = lines.map(line => line.trim()).join("\n").replace(/\n{3,}/g, "\n\n").trim();
    else if (mode === "blank") result = lines.filter(line => line.trim()).join("\n");
    else result = [...new Set(lines.map(line => line.trim()).filter(Boolean))].join("\n");
    if (result === input.value) return notify("Nothing needed changing");
    rememberCurrentEditorState();
    setEditorValue(result);
    notify(mode === "duplicates" ? "Duplicate lines removed" : "Message text cleaned");
  }

  function exportSettings() {
    try {
      saveSettings(false);
      const payload = {
        app: "Message Studio",
        version: STORAGE_VERSION,
        exportedAt: new Date().toISOString(),
        settings: readSettings()
      };
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `message-studio-settings-${new Date().toISOString().slice(0, 10)}.json`;
      anchor.style.display = "none";
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1500);
      notify("Settings file exported");
    } catch (error) {
      notify("Export failed. Try another browser or allow downloads.");
    }
  }

  async function importSettings(file) {
    if (!file) return;
    try {
      const parsed = JSON.parse(await file.text());
      const incoming = parsed && parsed.settings ? parsed.settings : parsed;
      if (!incoming || typeof incoming !== "object" || Array.isArray(incoming)) {
        throw new Error("Invalid settings format");
      }
      const merged = { ...defaults };
      const numericFields = new Set([
        "loops", "lineDelay", "cycleDelay", "startNumber", "numberStep", "randomMin", "randomMax"
      ]);
      for (const id of fields) {
        if (!Object.prototype.hasOwnProperty.call(incoming, id)) continue;
        const value = incoming[id];
        if (typeof defaults[id] === "boolean") {
          if (typeof value === "boolean") merged[id] = value;
          else if (value === "true" || value === "false") merged[id] = value === "true";
          else throw new Error(`Invalid boolean setting: ${id}`);
        } else if (numericFields.has(id)) {
          const number = Number(value);
          if (!Number.isFinite(number)) throw new Error(`Invalid numeric setting: ${id}`);
          if (id === "loops" && (!Number.isInteger(number) || number < 0)) {
            throw new Error("Cycle count must be a whole number of 0 or greater.");
          }
          const floor = ["lineDelay", "randomMin", "randomMax"].includes(id) ? 2 : 0;
          merged[id] = String(Math.max(floor, number));
        } else {
          merged[id] = String(value ?? defaults[id]);
        }
      }
      merged.randomMax = String(Math.max(Number(merged.randomMin), Number(merged.randomMax)));
      rememberCurrentEditorState();
      applySettings(merged);
      saveSettings();
      notify("Settings imported");
    } catch (error) {
      notify("That file isn't a valid Message Studio settings export");
    } finally {
      $("importFile").value = "";
    }
  }

  function bindEvents() {
    document.querySelectorAll(".tab").forEach(tab => {
      tab.addEventListener("click", () => {
        document.querySelectorAll(".tab").forEach(item => item.classList.toggle("active", item === tab));
        document.querySelectorAll(".panel").forEach(panel => panel.classList.toggle("active", panel.id === `panel-${tab.dataset.tab}`));
        if (tab.dataset.tab === "settings") refreshBotConnectionStatus(false).catch(() => {});
      });
    });

    for (const id of fields) {
      const element = $(id);
      if (!element) continue;
      const handler = () => {
        if (id === "messageInput") {
          recordHistory(element.value);
          clearTimeout(saveTimer);
          saveSettings();
        } else {
          saveSettings();
        }
        if (id === "randomDelay") $("randomFields").hidden = !element.checked;
        if (sessionRunning && ["messageInput", "oneMessage"].includes(id)) stopSession("Messages changed — session stopped");
        nextIndex = 0;
        render();
      };
      element.addEventListener("input", handler);
      element.addEventListener("change", handler);
    }

    $("copyAllBtn").addEventListener("click", copyAll);
    $("copyNextBtn").addEventListener("click", copyNext);
    $("startBtn").addEventListener("click", startSession);
    $("stopBtn").addEventListener("click", () => stopSession());
    $("restartBtn").addEventListener("click", restartSession);
    $("clearBtn").addEventListener("click", () => {
      if ($("confirmClear").checked && !confirm("Clear all messages from the editor?")) return;
      stopSession("");
      rememberCurrentEditorState();
      setEditorValue("");
      nextIndex = 0;
      notify("Editor cleared");
    });
    $("undoBtn").addEventListener("click", undo);
    $("redoBtn").addEventListener("click", redo);
    $("trimBtn").addEventListener("click", () => cleanMessages("trim"));
    $("blankBtn").addEventListener("click", () => cleanMessages("blank"));
    $("dedupeBtn").addEventListener("click", () => cleanMessages("duplicates"));
    $("exportBtn").addEventListener("click", exportSettings);
    $("saveBotConnectionBtn").addEventListener("click", saveBotConnection);
    $("refreshBotConnectionBtn").addEventListener("click", () => refreshBotConnectionStatus(true));
    $("disconnectBotBtn").addEventListener("click", disconnectBot);
    $("importFile").addEventListener("change", event => importSettings(event.target.files[0]));
    $("resetBtn").addEventListener("click", () => {
      if (!confirm("Reset all settings and messages to their defaults?")) return;
      stopSession("");
      applySettings({ ...defaults });
      undoStack = [];
      redoStack = [];
      lastEditorValue = "";
      saveSettings();
      updateHistoryButtons();
      notify("Settings reset");
    });

    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "hidden") saveSettings(false);
    });
    window.addEventListener("pagehide", () => saveSettings(false));
    window.addEventListener("beforeunload", () => saveSettings(false));

    $("installBtn").addEventListener("click", async () => {
      if (!window.deferredInstallPrompt) return notify("Use your browser's Install app option to install Message Studio");
      window.deferredInstallPrompt.prompt();
      await window.deferredInstallPrompt.userChoice;
      window.deferredInstallPrompt = null;
      $("installBtn").hidden = true;
    });
    window.addEventListener("beforeinstallprompt", event => {
      event.preventDefault();
      window.deferredInstallPrompt = event;
      $("installBtn").hidden = false;
    });
  }

  function init() {
    bindEvents();
    restoreSettings();
    lastEditorValue = $("messageInput").value;
    updateHistoryButtons();
    refreshBotConnectionStatus(false).catch(() => {});
    setTimeout(() => refreshBotConnectionStatus(false).catch(() => {}), 1400);

    if ("serviceWorker" in navigator && location.protocol !== "file:") {
      navigator.serviceWorker.register("./sw.js", { updateViaCache: "none" })
        .then(registration => registration.update())
        .catch(() => setSaveStatus("Offline update check unavailable"));
    }
  }

  init();
})();
