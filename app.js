(() => {
  "use strict";

  const $ = id => document.getElementById(id);
  const STORAGE_KEY = "messageStudioSettings";
  const MESSAGE_KEY = "messageStudioMessages";
  const STORAGE_VERSION = 2;
  const COMPANION_URL = "http://127.0.0.1:8765";
  const MAX_MESSAGES_PER_RUN = 500;
  const fields = [
    "messageInput", "oneMessage", "loops", "lineDelay", "cycleDelay",
    "startNumber", "numberStep", "randomDelay", "randomMin", "randomMax",
    "confirmClear", "showPreview", "startHotkey", "stopHotkey",
    "nextHotkey", "copyHotkey"
  ];
  const defaults = {
    messageInput: "", oneMessage: false, loops: "1", lineDelay: "1",
    cycleDelay: "5", startNumber: "1", numberStep: "1",
    randomDelay: false, randomMin: "1", randomMax: "3",
    confirmClear: true, showPreview: true,
    startHotkey: "F8", stopHotkey: "F9",
    nextHotkey: "Alt+Shift+N", copyHotkey: "Alt+Shift+C"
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
  let recordingHotkey = null;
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
      else element.value = String(value);
    }
    $("randomFields").hidden = !$("randomDelay").checked;
    updateHotkeyLabels();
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
      localStorage.setItem(STORAGE_KEY, serialized);
      localStorage.setItem(MESSAGE_KEY, settings.messageInput || "");
      setSaveStatus("Saved on this device");
      syncCompanionHotkeys(true);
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
      // The dedicated message key is the authoritative draft when present.
      const draft = localStorage.getItem(MESSAGE_KEY);
      if (draft !== null) settings.messageInput = draft;
    } catch (error) {
      setSaveStatus("Saved data couldn't be read", true);
    }
    return settings;
  }

  function restoreSettings() {
    applySettings(loadSettings());
    lastEditorValue = $("messageInput").value;
    setSaveStatus("Saved on this device");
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
    $("previewCount").textContent = messages.length ? `${messages.length} ready to copy` : "Nothing to preview yet";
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
      const response = await fetch(`${COMPANION_URL}/send`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: messages[index] })
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok || !result.ok) throw new Error(result.error || `Local companion error (${response.status})`);
    } catch (error) {
      if (sessionRunning && runId === sessionRunId) stopSession(`Send failed: ${error.message}`);
      return;
    }
    if (!sessionRunning || runId !== sessionRunId) return;
    sentThisRun++;
    sessionMessage++;
    updateSessionUI();
    await waitForNext(getDelay(), runId);
    if (sessionRunning && runId === sessionRunId) sessionStep(runId);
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
    fetch(`${COMPANION_URL}/health`).then(r => { if (!r.ok) throw new Error(); return r.json(); }).then(() => {
      if (sessionRunning && runId === sessionRunId) { notify("Connected — sending through Discord desktop"); sessionStep(runId); }
    }).catch(() => {
      if (sessionRunning && runId === sessionRunId) stopSession("Local companion not running. Start Message Studio Companion on this PC.");
    });
  }

  function restartSession() {
    if (!renderedMessages().length) return notify("Add messages before restarting");
    stopSession("");
    nextIndex = 0;
    startSession();
    notify("Session restarted from the first message");
  }

  // Synchronize the user's configured shortcuts with the Windows companion.
  // The companion registers them globally, so they work while Discord is focused.
  let companionEventPoll = null;
  let lastHotkeySync = 0;
  let lastHotkeySyncErrorAt = 0;
  async function syncCompanionHotkeys(force = false) {
    const now = Date.now();
    if (!force && now - lastHotkeySync < 1800) return;
    lastHotkeySync = now;
    try {
      const response = await fetch(`${COMPANION_URL}/hotkeys`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          start: $("startHotkey").value,
          stop: $("stopHotkey").value,
          next: $("nextHotkey").value,
          copy: $("copyHotkey").value
        })
      });
      if (!response.ok) {
        const result = await response.json().catch(() => ({}));
        throw new Error(result.error || `Hotkey sync failed (${response.status})`);
      }
    } catch (error) {
      // Do not fail silently: the companion may be offline or Windows may reject the hook.
      if (Date.now() - lastHotkeySyncErrorAt > 8000) {
        lastHotkeySyncErrorAt = Date.now();
        notify(`Global shortcut sync failed: ${error.message || "Companion unavailable"}`);
      }
    }
  }

  async function pollCompanionEvents() {
    syncCompanionHotkeys();
    try {
      const response = await fetch(`${COMPANION_URL}/events`, { cache: "no-store" });
      if (!response.ok) return;
      const data = await response.json();
      for (const event of (Array.isArray(data.events) ? data.events : [])) {
        if (event === "start") startSession();
        else if (event === "stop") stopSession("Stopped with configured shortcut");
        else if (event === "next") copyNext();
        else if (event === "copy") copyAll();
      }
    } catch (_) { /* Companion may not be running yet. */ }
  }

  function normalizeKeyEvent(event) {
    const modifiers = [];
    if (event.ctrlKey) modifiers.push("Ctrl");
    if (event.altKey) modifiers.push("Alt");
    if (event.shiftKey) modifiers.push("Shift");
    if (event.metaKey) modifiers.push("Meta");

    // Modifier keys are only part of a shortcut when paired with another key.
    if (["Control", "Alt", "Shift", "Meta"].includes(event.key)) return null;

    const aliases = {
      " ": "Space", Spacebar: "Space", Esc: "Escape",
      Left: "ArrowLeft", Right: "ArrowRight",
      Up: "ArrowUp", Down: "ArrowDown", Del: "Delete"
    };
    let key = aliases[event.key] || event.key;
    if (key.length === 1) key = key.toUpperCase();
    if (!key) return null;

    return [...modifiers, key].join("+");
  }

  function updateHotkeyLabels() {
    for (const key of ["start", "stop", "next", "copy"]) {
      const id = `${key}Hotkey`;
      const label = $(`${id}Label`);
      const input = $(id);
      if (label && input) label.textContent = input.value || "Not set";
    }
  }

  function finishRecording(cancelled = false) {
    if (!recordingHotkey) return;
    recordingHotkey.classList.remove("recording");
    recordingHotkey.setAttribute("aria-pressed", "false");
    recordingHotkey.textContent = "Set key";
    recordingHotkey = null;
    if (cancelled) notify("Shortcut recording cancelled");
  }

  function isEditable(element) {
    return element && (element.isContentEditable ||
      ["INPUT", "TEXTAREA", "SELECT"].includes(element.tagName));
  }

  function handleKeydown(event) {
    if (event.isComposing) return;

    // Recording takes priority over every other page interaction, including
    // focused buttons and text fields. This prevents captured keys being typed
    // into the editor or triggering browser/page controls.
    if (recordingHotkey) {
      event.preventDefault();
      event.stopPropagation();
      if (typeof event.stopImmediatePropagation === "function") event.stopImmediatePropagation();
      if (event.repeat) return;
      if (event.key === "Escape") return finishRecording(true);

      const value = normalizeKeyEvent(event);
      if (!value) return;

      const id = recordingHotkey.dataset.hotkey;
      const conflict = ["startHotkey", "stopHotkey", "nextHotkey", "copyHotkey"]
        .find(other => other !== id && $(other).value.toLowerCase() === value.toLowerCase());
      if (conflict) {
        finishRecording();
        notify(`That shortcut is already assigned to ${conflict.replace("Hotkey", "")}. Choose another key.`);
        return;
      }

      $(id).value = value;
      finishRecording();
      updateHotkeyLabels();
      saveSettings();
      notify(`Shortcut saved: ${value}`);
      return;
    }

    if (event.repeat || isEditable(event.target)) return;
    const key = normalizeKeyEvent(event);
    if (!key) return;
    const actions = [
      ["startHotkey", startSession],
      ["stopHotkey", () => stopSession()],
      ["nextHotkey", copyNext],
      ["copyHotkey", copyAll]
    ];
    const match = actions.find(([id]) => $(id).value && $(id).value.toLowerCase() === key.toLowerCase());
    if (match) {
      event.preventDefault();
      match[1]();
    }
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
      for (const id of fields) {
        if (Object.prototype.hasOwnProperty.call(incoming, id)) {
          const value = incoming[id];
          merged[id] = typeof defaults[id] === "boolean" ? Boolean(value) : String(value ?? defaults[id]);
        }
      }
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

    document.querySelectorAll(".record-hotkey").forEach(button => {
      button.addEventListener("click", () => {
        if (recordingHotkey) finishRecording(true);
        recordingHotkey = button;
        button.classList.add("recording");
        button.setAttribute("aria-pressed", "true");
        button.textContent = "Waiting for key…";
        // Remove the browser's focused-button highlight; the document-level
        // capture listener remains active while the page itself has focus.
        button.blur();
        notify("Press a key or key combination. Escape cancels.");
      });
    });

    // Listen at the earliest browser event phase. Window capture runs before
    // document and target handlers, so focused controls cannot consume keys.
    window.addEventListener("keydown", handleKeydown, { capture: true });
    window.addEventListener("blur", () => finishRecording(true));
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
    companionEventPoll = setInterval(pollCompanionEvents, 400);
    pollCompanionEvents();
    lastEditorValue = $("messageInput").value;
    updateHistoryButtons();

    if ("serviceWorker" in navigator && location.protocol !== "file:") {
      navigator.serviceWorker.register("./sw.js", { updateViaCache: "none" })
        .then(registration => registration.update())
        .catch(() => setSaveStatus("Offline update check unavailable"));
    }
  }

  init();
})();
