(() => {
  "use strict";

  const bootOutput = document.getElementById("boot-output");
  const sessionEl = document.getElementById("session");
  const log = document.getElementById("log");
  const edgeLabel = document.getElementById("edge-label");
  const tokenLabel = document.getElementById("token-label");

  const dialog = document.getElementById("settings-dialog");
  const gamesDialog = document.getElementById("games-dialog");
  const providerSelect = document.getElementById("setting-provider");
  const systemInput = document.getElementById("setting-system");
  const apiLink = document.getElementById("api-link");

  const sidebar = document.getElementById("sidebar");
  const sidebarBackdrop = document.getElementById("sidebar-backdrop");
  const sessionList = document.getElementById("session-list");

  const PROVIDER_LINKS = {
    mock: null,
    gemini: { href: "https://aistudio.google.com/app/apikey", label: "Get a Gemini API key ↗" },
    openai: { href: "https://platform.openai.com/api-keys", label: "Get an OpenAI API key ↗" },
    anthropic: {
      href: "https://console.anthropic.com/settings/keys",
      label: "Get an Anthropic API key ↗",
    },
    ollama: { href: "https://ollama.com/download", label: "Download Ollama ↗" },
  };

  const state = {
    messages: [],
    sessionId: crypto.randomUUID(),
    sessionTitle: "New chat",
    tokens: 0,
    estimated: false,
    busy: false,
    abortController: null,
    historyIndex: 0,
    draft: "",
    promptBlock: null,
    promptInput: null,
    updateCursor: null,
    epoch: 0,
    status: "BOOTING...",
  };

  const bootLines = [
    "**** COMMODORE 64 BASIC V2 ****",
    "64K RAM SYSTEM  38911 BASIC BYTES FREE",
  ];

  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const scrollToBottom = () => {
    log.scrollTop = log.scrollHeight;
  };

  function containsNonLatinText(text) {
    // Keep Latin letters, numbers, and common punctuation on the C64 font.
    // Smart quotes and dashes are explicitly within the punctuation ranges.
    return /[^\u0000-\u024f\u2000-\u206f\u20a0-\u20cf]/u.test(text);
  }

  function displayPromptText(text) {
    return containsNonLatinText(text) ? text : text.toUpperCase();
  }

  function setTextWithFontFallback(element, text) {
    element.textContent = text;
    element.classList.toggle("unicode-text", containsNonLatinText(text));
  }

  function setEdge(text) {
    state.status = text;
    edgeLabel.textContent = `${text} · F2 SETTINGS`;
  }

  function updateTokenLabel() {
    tokenLabel.textContent = `${state.estimated ? "~" : ""}${state.tokens.toLocaleString()} TOKENS`;
  }

  function addMessage(kind, text, streaming = false) {
    const el = document.createElement("div");
    el.className = `message ${kind}${streaming ? " cursor" : ""}`;
    setTextWithFontFallback(el, text);
    log.appendChild(el);
    scrollToBottom();
    return el;
  }

  // ---- C64 command mode (ADD/LOAD/RUN/LIST/HELP) -----------------------
  let gameCatalog = [];
  let loadedProgram = null;
  let gameActive = false;
  let edgeBeforeGame = "";
  let gameRunToken = 0;
  let emulatorLoadTimer = null;
  let emulatorExitTimer = null;
  let emulatorScript = null;
  let emulatorLoadObserver = null;
  let emulatorLoadDiagnostic = "";
  let emulatorErrorHandlers = [];
  let basicMode = false;
  let basicReadyPrompt = false;
  const basicRuntime = new window.Chat64Basic.BasicRuntime();

  const screenContent = document.querySelector(".screen-content");
  const c64Viewport = document.querySelector(".c64-viewport");
  const emulatorPlayer = document.getElementById("emulator-player");
  const heldGameInputs = new Set();

  function gameJoystickInput(event, pressed) {
    if (!gameActive || dialog.open || gamesDialog.open || sidebar.classList.contains("open")) return;
    const inputByCode = {
      ArrowUp: 4,
      ArrowDown: 5,
      ArrowLeft: 6,
      ArrowRight: 7,
      ControlLeft: 0,
      ControlRight: 0,
      ShiftLeft: 8,
      ShiftRight: 8,
    };
    const input = inputByCode[event.code];
    if (input === undefined || !window.EJS_emulator?.gameManager) return;
    event.preventDefault();
    const key = `${event.code}:${input}`;
    if (pressed && event.repeat) return;
    if (heldGameInputs.has(key) === pressed) return;
    if (pressed) heldGameInputs.add(key);
    else heldGameInputs.delete(key);
    window.EJS_emulator.gameManager.simulateInput(0, input, pressed ? 1 : 0);
  }

  document.addEventListener("keydown", (event) => gameJoystickInput(event, true));
  document.addEventListener("keyup", (event) => gameJoystickInput(event, false));

  async function ensureCatalog() {
    if (gameCatalog.length) return gameCatalog;
    try {
      const res = await fetch('/api/games');
      const data = await res.json();
      gameCatalog = data.games || [];
    } catch {
      gameCatalog = [];
    }
    return gameCatalog;
  }

  async function refreshCatalog() {
    const response = await fetch("/api/games");
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Could not load the game catalog.");
    gameCatalog = data.games || [];
    return gameCatalog;
  }

  function c64Print(text, kind = 'system') {
    addMessage(kind, text);
    if (kind === "basic") {
      const basicMessages = log.querySelectorAll(".message.basic");
      if (basicMessages.length > 500) basicMessages[0].remove();
    }
  }

  function clearEmulatorLoadDiagnostics() {
    emulatorLoadObserver?.disconnect();
    emulatorLoadObserver = null;
    emulatorErrorHandlers.forEach(([eventName, handler]) => {
      window.removeEventListener(eventName, handler);
    });
    emulatorErrorHandlers = [];
  }

  function observeEmulatorLoad(token) {
    const captureFailure = (message) => {
      if (token !== gameRunToken || !gameActive || emulatorLoadDiagnostic) return;
      emulatorLoadDiagnostic = String(message || "Unknown EmulatorJS startup error").slice(0, 240);
      clearTimeout(emulatorLoadTimer);
      emulatorLoadTimer = null;
      setEdge("EMULATOR LOAD ERROR");
      c64Print("?EMULATOR ERROR: " + emulatorLoadDiagnostic.toUpperCase(), "error");
    };

    const inspectPlayer = () => {
      const error = emulatorPlayer.querySelector(".ejs_error_text");
      if (error?.textContent?.trim()) {
        captureFailure(error.textContent.trim());
        return;
      }
      const loading = emulatorPlayer.querySelector(".ejs_loading_text");
      if (loading?.textContent?.trim()) {
        emulatorLoadDiagnostic = loading.textContent.trim().slice(0, 240);
      }
    };

    emulatorLoadObserver = new MutationObserver(inspectPlayer);
    emulatorLoadObserver.observe(emulatorPlayer, {
      childList: true,
      characterData: true,
      subtree: true,
    });

    const onWindowError = (event) => {
      const source = event.filename || "";
      if (source.includes("emulatorjs") || source.startsWith("blob:")) {
        emulatorLoadDiagnostic = `${event.message || "EmulatorJS script error"}${source ? ` (${source})` : ""}`.slice(0, 240);
      }
    };
    const onUnhandledRejection = (event) => {
      const reason = event.reason;
      emulatorLoadDiagnostic = String(reason?.message || reason || "EmulatorJS promise rejected").slice(0, 240);
    };
    emulatorErrorHandlers = [["error", onWindowError], ["unhandledrejection", onUnhandledRejection]];
    emulatorErrorHandlers.forEach(([eventName, handler]) => window.addEventListener(eventName, handler));
  }

  function normalizeName(value) {
    return (value || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
  }

  function parseLoadCommand(input) {
    const m = input.match(/^\s*load\s*(.*)$/i);
    if (!m) return null;
    let rest = (m[1] || '').trim();
    if (!rest) return { kind: 'load', name: '' };
    // LOAD "$",8  or LOAD "*",8
    const quoted = rest.match(/^"([^"]*)"/);
    if (quoted) return { kind: 'load', name: quoted[1] };
    const bare = rest.match(/^([^,\s]+)/);
    return { kind: 'load', name: bare ? bare[1] : '' };
  }

  function parseCommand(input) {
    const trimmed = input.trim();
    if (!trimmed) return null;
    const add = trimmed.match(/^add\s+(https:\/\/\S+)$/i);
    if (add) return { kind: 'add', url: add[1] };
    if (/^run\s*$/i.test(trimmed)) return { kind: 'run' };
    if (/^list\s*$/i.test(trimmed)) return { kind: 'list' };
    if (/^help\s*$/i.test(trimmed)) return { kind: 'help' };
    if (/^new\s*$/i.test(trimmed)) return { kind: 'new' };
    const load = parseLoadCommand(trimmed);
    if (load) return load;
    return null;
  }

  async function showCatalog(filter) {
    await ensureCatalog();
    const q = normalizeName(filter);
    const items = gameCatalog.filter((g) => !q || normalizeName(g.title + ' ' + g.slug).includes(q));
    c64Print('SEARCHING FOR ' + (filter || '$').toUpperCase());
    c64Print('LOADING');
    if (!items.length) {
      c64Print('?FILE NOT FOUND ERROR');
      return;
    }
    c64Print(' 0 "CHAT64 DISK"            23 2A');
    items.forEach((g, i) => {
      const n = String(i + 1).padStart(2, ' ');
      const name = '"' + g.title.toUpperCase().slice(0, 24) + '"';
      const type = (g.file.split('.').pop() || 'FILE').toUpperCase();
      c64Print(`${n} ${name.padEnd(26, ' ')} ${type}`);
    });
    c64Print('READY.');
  }

  async function loadProgram(name) {
    const query = (name || '').trim();
    if (!query || query === '$' || query === '*') {
      await showCatalog(query === '$' || query === '*' ? '' : query);
      return;
    }
    await ensureCatalog();
    c64Print('SEARCHING FOR ' + query.toUpperCase());
    c64Print('LOADING');
    try {
      const res = await fetch('/api/games/resolve?q=' + encodeURIComponent(query));
      if (!res.ok) {
        c64Print('?FILE NOT FOUND ERROR');
        c64Print('TRY LOAD "$",8 FOR A CATALOG.');
        return;
      }
      const data = await res.json();
      loadedProgram = data.game;
      c64Print('FOUND ' + loadedProgram.title.toUpperCase());
      c64Print('READY.');
      c64Print('TYPE RUN TO START.');
      c64Print('ARROWS MOVE · SPACE/CTRL/SHIFT FIRE · F6 EXIT.');
    } catch {
      c64Print('?DEVICE NOT PRESENT ERROR');
    }
  }

  async function addGameFromPage(url) {
    c64Print("CHECKING C64ONLINE PAGE...");
    try {
      const response = await fetch("/api/games/add", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ page_url: url }),
      });
      const result = await response.json();
      if (!response.ok) {
        c64Print("?" + (result.error || "COULD NOT ADD GAME").toUpperCase(), "error");
        return;
      }
      gameCatalog = gameCatalog.filter((game) => game.slug !== result.game.slug);
      gameCatalog.push(result.game);
      loadedProgram = result.game;
      c64Print(`ADDED ${result.game.title.toUpperCase()} (${result.game.file.split('.').pop().toUpperCase()}).`);
      c64Print('TYPE RUN TO PLAY, OR LOAD "$",8 TO BROWSE.');
    } catch {
      c64Print("?COULD NOT CONTACT GAME CATALOG");
    }
  }

  function restoreChatAfterGame(token) {
    if (token !== gameRunToken) return;
    clearEmulatorLoadDiagnostics();
    clearTimeout(emulatorLoadTimer);
    clearTimeout(emulatorExitTimer);
    emulatorLoadTimer = null;
    emulatorExitTimer = null;
    if (emulatorScript) {
      emulatorScript.remove();
      emulatorScript = null;
    }
    window.EJS_onExit = null;
    window.EJS_onGameStart = null;
    window.EJS_ready = null;
    emulatorPlayer.replaceChildren();
    emulatorPlayer.classList.add("hidden");
    c64Viewport.classList.remove("game-mode");
    heldGameInputs.clear();
    screenContent.classList.remove("hidden");
    state.status = "READY";
    edgeLabel.textContent = edgeBeforeGame;
    showPrompt();
  }

  function finishGameExit(token) {
    if (token !== gameRunToken) return;
    gameActive = false;
    clearTimeout(emulatorExitTimer);
    emulatorExitTimer = setTimeout(() => restoreChatAfterGame(token), 1200);
  }

  function closeGame() {
    if (!gameActive) return;
    gameActive = false;
    clearTimeout(emulatorLoadTimer);
    emulatorLoadTimer = null;
    setEdge("EXITING GAME...");
    try {
      // EmulatorJS handles persistence and stops its core loop on this event.
      if (window.EJS_emulator) window.EJS_emulator.callEvent("exit");
    } catch (error) {
      console.warn("EmulatorJS shutdown did not complete cleanly", error);
    }
    const token = gameRunToken;
    clearTimeout(emulatorExitTimer);
    emulatorExitTimer = setTimeout(() => restoreChatAfterGame(token), 1800);
  }

  async function runLoadedProgram() {
    if (!loadedProgram) {
      c64Print("?NO PROGRAM LOADED ERROR");
      c64Print('TRY LOAD "BATMAN",8,1');
      return;
    }
    if (!emulatorPlayer) {
      c64Print("?EMULATOR NOT AVAILABLE");
      return;
    }
    c64Print("RUN");
    const url = `/api/games/${encodeURIComponent(loadedProgram.source)}/${encodeURIComponent(loadedProgram.file)}`;
    edgeBeforeGame = edgeLabel.textContent;
    gameActive = true;
    const token = ++gameRunToken;
    screenContent.classList.add("hidden");
    c64Viewport.classList.add("game-mode");
    emulatorPlayer.replaceChildren();
    emulatorPlayer.classList.remove("hidden");
    setEdge("LOADING C64 CORE...");
    c64Print("STARTING " + loadedProgram.title.toUpperCase() + "...");

    window.EJS_player = "#emulator-player";
    window.EJS_gameUrl = new URL(url, window.location.href).href;
    window.EJS_gameName = loadedProgram.file;
    window.EJS_core = "vice_x64";
    window.EJS_pathtodata = "/static/emulatorjs/data/";
    window.EJS_startOnLoaded = true;
    window.EJS_language = "en-US";
    window.EJS_askBeforeExit = false;
    // Let EmulatorJS supply complete defaults for all four player slots. Its
    // control-menu builder indexes each slot, so a partial player-0 map breaks startup.
    delete window.EJS_defaultControls;
    window.EJS_onExit = () => finishGameExit(token);
    window.EJS_onGameStart = () => {
      if (token !== gameRunToken) return;
      if (!gameActive) {
        try { window.EJS_emulator.callEvent("exit"); } catch { /* Already shutting down. */ }
        return;
      }
      clearTimeout(emulatorLoadTimer);
      emulatorLoadTimer = null;
      setEdge(`${loadedProgram.title.toUpperCase()} · F6 EXIT`);
      c64Print("RUNNING " + loadedProgram.title.toUpperCase() + "...");
      c64Print("SOURCE: " + (loadedProgram.source_name || loadedProgram.source).toUpperCase());
      if (window.EJS_emulator?.menuOptionChanged) {
        window.EJS_emulator.menuOptionChanged("keyboardInput", "enabled");
      }
      emulatorPlayer.focus({ preventScroll: true });
      emulatorPlayer.querySelector(".ejs_parent")?.focus({ preventScroll: true });
    };
    window.EJS_ready = () => {
      if (token !== gameRunToken || !gameActive) {
        try { window.EJS_emulator.callEvent("exit"); } catch { /* Not initialized yet. */ }
      }
    };
    emulatorLoadDiagnostic = "";
    observeEmulatorLoad(token);

    emulatorLoadTimer = setTimeout(() => {
      if (token !== gameRunToken || !gameActive) return;
      const detail = emulatorLoadDiagnostic;
      closeGame();
      c64Print(detail ? `?EMULATOR START TIMEOUT: ${detail.toUpperCase()}` : "?EMULATOR START TIMEOUT", "error");
    }, 90000);
    emulatorScript = document.createElement("script");
    emulatorScript.src = emulatorPlayer.dataset.loader;
    emulatorScript.async = true;
    emulatorScript.onerror = () => {
      if (token !== gameRunToken) return;
      closeGame();
      c64Print("?EMULATOR FILES NOT FOUND");
    };
    document.body.appendChild(emulatorScript);
  }

  async function handleCommand(cmd, rawText) {
    if (cmd.kind === 'help') {
      c64Print('CHAT64 COMMANDS:');
      c64Print('ADD <C64ONLINE GAME PAGE URL>');
      c64Print('BASIC OR A NUMBERED LINE  ENTER BASIC V2 MODE');
      c64Print('LOAD "$",8         LIST GAMES');
      c64Print('LOAD "NAME",8,1    LOAD A GAME');
      c64Print('RUN                START LOADED GAME');
      c64Print('LIST               SHOW LOADED PROGRAM');
      c64Print('F1 NEW CHAT  F2 SETTINGS  F3 CHATS  F6 EXIT GAME');
      c64Print('ANYTHING ELSE IS SENT TO THE AI.');
      return true;
    }
    if (cmd.kind === 'add') {
      await addGameFromPage(cmd.url);
      return true;
    }
    if (cmd.kind === 'list') {
      if (loadedProgram) {
        c64Print(' 0 "CHAT64 DISK"          23 2A');
        c64Print(' 1 "' + loadedProgram.title.toUpperCase().slice(0, 24) + '"    PRG');
        c64Print('641 BLOCKS FREE.');
      } else {
        c64Print('NO PROGRAM LOADED.');
        c64Print('TRY LOAD "$",8');
      }
      return true;
    }
    if (cmd.kind === 'new') {
      await createNewSession('NEW SESSION.');
      return true;
    }
    if (cmd.kind === 'load') {
      await loadProgram(cmd.name);
      return true;
    }
    if (cmd.kind === 'run') {
      await runLoadedProgram();
      return true;
    }
    return false;
  }

  function printBasicResult(result) {
    result.output.forEach((line) => c64Print(line, "basic"));
  }

  function enterBasicMode() {
    basicMode = true;
    basicReadyPrompt = false;
    setEdge("COMMODORE BASIC V2");
    c64Print("=== BASIC MODE READY. (RUN, LIST, EXIT OR HELP) ===", "basic");
  }

  async function executeBasicInput(input) {
    const source = input.trim();
    const numberedLine = /^(\d+)(?:\s+(.*))?$/.exec(source);
    if (numberedLine) {
      try {
        basicRuntime.storeLine(Number(numberedLine[1]), numberedLine[2] || "");
        basicReadyPrompt = false;
      } catch (error) {
        c64Print(`?${error.message}`, "error");
        basicReadyPrompt = true;
      }
      return;
    }

    const command = source.toUpperCase();
    if (command === "CHAT" || command === "BYE" || command === "EXIT") {
      basicMode = false;
      basicReadyPrompt = false;
      setEdge("READY");
      c64Print("RETURNING TO CHAT MODE.", "basic");
    } else if (command === "BASIC") {
      c64Print("ALREADY IN BASIC MODE.", "basic");
      basicReadyPrompt = true;
    } else if (command === "HELP") {
      c64Print("BASIC: PRINT, LET, GOTO, IF/THEN, FOR/NEXT, REM, END", "basic");
      c64Print("C64 COMMANDS: LIST, RUN, NEW, CLR, CHAT, EXIT", "basic");
      basicReadyPrompt = true;
    } else if (command === "LIST") {
      const lines = basicRuntime.list();
      if (lines.length) lines.forEach((line) => c64Print(line, "basic"));
      else c64Print("NO PROGRAM", "basic");
      basicReadyPrompt = true;
    } else if (command === "RUN") {
      setEdge("RUNNING BASIC · CTRL+C TO STOP");
      const result = await basicRuntime.run(false, (line) => c64Print(line, "basic"));
      setEdge("COMMODORE BASIC V2");
      basicReadyPrompt = true;
    } else if (command === "NEW") {
      basicRuntime.clear();
      c64Print("OK", "basic");
      basicReadyPrompt = true;
    } else if (command === "CLR") {
      basicRuntime.variables = Object.create(null);
      c64Print("OK", "basic");
      basicReadyPrompt = true;
    } else {
      printBasicResult(await basicRuntime.executeImmediate(source));
      basicReadyPrompt = true;
    }
  }
  // ----------------------------------------------------------------------

  function showPrompt() {
    if (gameActive || state.promptBlock || state.busy) return;

    const block = document.createElement("div");
    block.className = "prompt-block";

    const ready = document.createElement("div");
    ready.className = "ready";
    ready.textContent = basicMode && !basicReadyPrompt ? "" : "READY.";

    const shell = document.createElement("div");
    shell.className = "input-shell";

    const input = document.createElement("textarea");
    input.rows = 1;
    input.className = "prompt-input";
    input.maxLength = 2000;
    input.autocomplete = "off";
    input.spellcheck = false;
    input.setAttribute("aria-label", "Message");

    const caretMirror = document.createElement("span");
    caretMirror.className = "prompt-caret-mirror";
    const caretMarker = document.createElement("span");
    caretMarker.className = "prompt-caret-marker";

    const cursor = document.createElement("span");
    cursor.className = "block-cursor";
    cursor.setAttribute("aria-hidden", "true");

    caretMirror.append(caretMarker);
    shell.append(input, caretMirror, cursor);
    block.append(ready, shell);
    log.appendChild(block);
    state.promptBlock = block;
    state.promptInput = input;

    const updateCursor = () => {
      const style = getComputedStyle(input);
      const fontSize = parseFloat(style.fontSize) || 16;
      const lineHeight = parseFloat(style.lineHeight) || fontSize * 1.55;
      const displayedValue = displayPromptText(input.value);
      const unicodeText = containsNonLatinText(displayedValue);
      input.classList.toggle("unicode-text", unicodeText);
      shell.classList.toggle("unicode-text", unicodeText);
      shell.dataset.replicatedValue = displayedValue;

      const caret = input.selectionStart ?? input.value.length;
      caretMirror.classList.toggle("unicode-text", unicodeText);
      caretMirror.replaceChildren(
        document.createTextNode(displayedValue.slice(0, caret)),
        caretMarker,
      );
      const shellRect = shell.getBoundingClientRect();
      const markerRect = caretMarker.getBoundingClientRect();
      const scaleX = shell.offsetWidth ? shellRect.width / shell.offsetWidth : 1;

      cursor.style.width = `${Math.max(1, fontSize * 0.85)}px`;
      cursor.style.height = `${fontSize * 1.20}px`;
      cursor.style.left = `${1.8 + (markerRect.left - shellRect.left) / scaleX}px`;
      cursor.style.top = `${markerRect.top - shellRect.top + Math.max(0, (lineHeight - fontSize)) - 9.5}px`;
      cursor.classList.toggle("hidden", document.activeElement !== input);
    };

    state.updateCursor = updateCursor;
    input.addEventListener("keydown", onPromptKeydown);
    input.addEventListener("input", updateCursor);
    input.addEventListener("scroll", updateCursor);
    input.addEventListener("keyup", updateCursor);
    input.addEventListener("focus", updateCursor);
    input.addEventListener("blur", updateCursor);

    scrollToBottom();
    input.focus();
    updateCursor();
  }

  function focusPrompt() {
    if (gameActive && !dialog.open && !sidebar.classList.contains("open")) {
      emulatorPlayer.focus({ preventScroll: true });
      return;
    }
    if (!dialog.open && !sidebar.classList.contains("open") && !state.busy && state.promptInput) {
      state.promptInput.focus();
      if (state.updateCursor) state.updateCursor();
    }
  }

  function onPromptKeydown(event) {
    const users = state.messages.filter((message) => message.role === "user").map((message) => message.content);
    if (event.key === "Enter") {
      event.preventDefault();
      sendMessage(event.currentTarget.value);
    } else if (event.key === "ArrowUp" && users.length) {
      event.preventDefault();
      if (state.historyIndex === users.length) state.draft = event.currentTarget.value;
      state.historyIndex = Math.max(0, state.historyIndex - 1);
      event.currentTarget.value = users[state.historyIndex];
    } else if (event.key === "ArrowDown" && users.length) {
      event.preventDefault();
      state.historyIndex = Math.min(users.length, state.historyIndex + 1);
      event.currentTarget.value =
        state.historyIndex === users.length ? state.draft : users[state.historyIndex];
    }
  }

  async function loadStatus() {
    try {
      const response = await fetch("/api/status");
      const info = await response.json();
      if (info.mock_mode) {
        setEdge("DEMO MODE");
      } else {
        setEdge(`${String(info.provider).toUpperCase()} · ${String(info.model).toUpperCase()}`);
      }
      if (!info.available && info.error) {
        addMessage("error", `PROVIDER ERROR: ${info.error}`);
      }
    } catch {
      setEdge("OFFLINE");
    }
  }

  function parseEvents(chunk, buffer) {
    buffer.text += chunk;
    const events = [];
    let boundary = buffer.text.indexOf("\n\n");
    while (boundary !== -1) {
      const raw = buffer.text.slice(0, boundary);
      buffer.text = buffer.text.slice(boundary + 2);
      if (raw.startsWith("EVENT ")) {
        const match = /^EVENT ([A-Z]+) (.*)$/s.exec(raw);
        if (match) {
          try {
            events.push({ type: match[1], data: JSON.parse(match[2]) });
          } catch {
            events.push({ type: "ERROR", data: { message: "Malformed event" } });
          }
        }
      }
      boundary = buffer.text.indexOf("\n\n");
    }
    return events;
  }

  async function persistSession() {
    try {
      await fetch(`/api/sessions/${encodeURIComponent(state.sessionId)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: state.sessionTitle,
          messages: state.messages,
          tokens: state.tokens,
        }),
      });
      await loadSessions();
    } catch {
      // Persistence is best-effort in a local app.
    }
  }

  async function loadSessions() {
    try {
      const response = await fetch("/api/sessions");
      const sessions = await response.json();
      renderSessions(sessions);
    } catch {
      // Keep the current list if the store is unavailable.
    }
  }

  function renderSessions(sessions) {
    sessionList.innerHTML = "";
    if (!sessions.length) {
      const empty = document.createElement("p");
      empty.className = "empty-sessions";
      empty.textContent = "No saved chats yet.";
      sessionList.appendChild(empty);
      return;
    }

    for (const session of sessions) {
      const item = document.createElement("div");
      item.className = `session-item${session.id === state.sessionId ? " active" : ""}`;

      const copy = document.createElement("div");
      copy.className = "session-copy";
      const title = document.createElement("div");
      title.className = "session-title";
      title.textContent = session.title || "New chat";
      const meta = document.createElement("div");
      meta.className = "session-meta";
      const when = new Date(session.updated_at * 1000).toLocaleString([], {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
      meta.textContent = `${when} · ${(session.tokens || 0).toLocaleString()} tok`;
      copy.append(title, meta);

      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "delete-session";
      remove.textContent = "×";
      remove.title = "Delete chat";
      remove.setAttribute("aria-label", `Delete ${session.title || "chat"}`);
      remove.addEventListener("click", async (event) => {
        event.stopPropagation();
        try {
          await fetch(`/api/sessions/${encodeURIComponent(session.id)}`, { method: "DELETE" });
        } catch {
          return;
        }
        if (session.id === state.sessionId) await createNewSession("CHAT DELETED.");
        else await loadSessions();
      });

      item.append(copy, remove);
      item.addEventListener("click", () => openSession(session.id));
      sessionList.appendChild(item);
    }
  }

  function openSidebar() {
    sidebar.classList.add("open");
    sidebarBackdrop.classList.add("open");
    loadSessions();
    document.getElementById("close-sidebar").focus();
  }

  function closeSidebar() {
    sidebar.classList.remove("open");
    sidebarBackdrop.classList.remove("open");
    focusPrompt();
  }

  function toggleSidebar() {
    if (sidebar.classList.contains("open")) closeSidebar();
    else openSidebar();
  }

  function renderHistory() {
    log.innerHTML = "";
    for (const message of state.messages) {
      if (message.role === "user") {
        const block = document.createElement("div");
        block.className = "prompt-block";
        const ready = document.createElement("div");
        ready.className = "ready";
        ready.textContent = "READY.";
        const line = document.createElement("div");
        line.className = "message user";
        setTextWithFontFallback(line, displayPromptText(message.content));
        block.append(ready, line);
        log.appendChild(block);
      } else {
        addMessage("assistant", message.content);
      }
    }
    scrollToBottom();
  }

  async function createNewSession(reason = "CHAT64 READY. TYPE A MESSAGE AND PRESS ENTER.") {
    if (state.busy && state.abortController) state.abortController.abort();
    state.epoch += 1;
    state.busy = false;
    state.abortController = null;

    try {
      const response = await fetch("/api/sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: "New chat" }),
      });
      const data = await response.json();
      state.sessionId = data.id;
    } catch {
      state.sessionId = crypto.randomUUID();
    }

    state.messages = [];
    state.sessionTitle = "New chat";
    state.tokens = 0;
    state.estimated = false;
    state.historyIndex = 0;
    state.draft = "";
    state.promptBlock = null;
    state.promptInput = null;
    log.innerHTML = "";
    addMessage("system", reason);
    updateTokenLabel();
    setEdge("READY");
    showPrompt();
    closeSidebar();
    await loadSessions();
  }

  async function openSession(id) {
    if (state.busy && state.abortController) state.abortController.abort();
    state.epoch += 1;
    state.busy = false;
    state.abortController = null;

    try {
      const response = await fetch(`/api/sessions/${encodeURIComponent(id)}`);
      if (!response.ok) throw new Error("Session unavailable");
      const data = await response.json();
      state.sessionId = data.id;
      state.messages = data.messages || [];
      state.sessionTitle = data.title || "New chat";
      state.tokens = data.tokens || 0;
    } catch {
      await createNewSession("COULD NOT OPEN CHAT.");
      return;
    }

    state.estimated = false;
    if (!state.tokens && state.messages.length) {
      const chars = state.messages.reduce((total, message) => total + message.content.length, 0);
      state.tokens = Math.ceil(chars / 4);
      state.estimated = true;
      await persistSession();
    }
    state.historyIndex = state.messages.length;
    state.draft = "";
    state.promptBlock = null;
    state.promptInput = null;
    renderHistory();
    updateTokenLabel();
    setEdge("READY");
    showPrompt();
    closeSidebar();
    await loadSessions();
  }

  async function initializeSession() {
    try {
      const response = await fetch("/api/sessions");
      const sessions = await response.json();
      if (sessions.length) {
        await openSession(sessions[0].id);
        return;
      }
    } catch {
      // Fall through to a new session.
    }
    await createNewSession();
  }

  async function runBoot() {
    for (const line of bootLines) {
      bootOutput.textContent += `${line}\n`;
      await sleep(120);
    }
    await sleep(220);
    sessionEl.classList.remove("hidden");
    await initializeSession();
  }

  async function sendMessage(text) {
    const rawPrompt = text.trim();
    const prompt = displayPromptText(rawPrompt);
    if (!prompt || state.busy || !state.promptBlock) return;
    const cmd = parseCommand(rawPrompt);

    const epoch = state.epoch;

    state.promptInput.parentElement.remove();
    const userLine = document.createElement("div");
    userLine.className = "message user";
    setTextWithFontFallback(userLine, prompt);
    state.promptBlock.appendChild(userLine);
    state.promptBlock = null;
    state.promptInput = null;

    state.historyIndex = state.messages.filter((m) => m.role === "user").length + (cmd ? 0 : 1);
    state.draft = "";

    if (basicMode || /^\s*\d+(?:\s|$)/.test(rawPrompt) || /^basic$/i.test(rawPrompt.trim())) {
      state.busy = true;
      try {
        if (!basicMode) enterBasicMode();
        if (!/^basic$/i.test(rawPrompt.trim())) await executeBasicInput(rawPrompt);
      } finally {
        state.busy = false;
        if (epoch === state.epoch) showPrompt();
      }
      return;
    }

    // Local C64 commands (no LLM, no persistence as chat turns).
    if (cmd) {
      state.busy = true;
      setEdge("READY");
      try {
        await handleCommand(cmd, prompt);
      } catch (err) {
        addMessage("error", "ERROR: " + (err && err.message ? err.message : String(err)));
      } finally {
        state.busy = false;
        if (epoch === state.epoch) showPrompt();
      }
      return;
    }

    state.messages.push({ role: "user", content: prompt });
    if (state.messages.filter((message) => message.role === "user").length === 1) {
      state.sessionTitle = prompt.length > 36 ? `${prompt.slice(0, 36)}…` : prompt;
    }
    state.historyIndex = state.messages.length;
    state.busy = true;
    setEdge("THINKING");
    await persistSession();

    const controller = new AbortController();
    state.abortController = controller;
    const assistantMessage = { role: "assistant", content: "" };
    const rendered = addMessage("assistant", "", true);
    const buffer = { text: "" };
    let usageSeen = false;

    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages: state.messages, session_id: state.sessionId }),
        signal: controller.signal,
      });
      if (!response.ok || !response.body) throw new Error(`HTTP ${response.status}`);

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let done = false;

      while (!done) {
        const result = await reader.read();
        done = result.done;
        if (!result.value) continue;
        for (const event of parseEvents(decoder.decode(result.value, { stream: true }), buffer)) {
          if (event.type === "DELTA" && event.data.text) {
            assistantMessage.content += event.data.text;
            setTextWithFontFallback(rendered, assistantMessage.content);
            scrollToBottom();
          } else if (event.type === "USAGE") {
            usageSeen = true;
            state.tokens += event.data.total || 0;
            state.estimated = Boolean(event.data.estimated);
            updateTokenLabel();
          } else if (event.type === "DONE" && !usageSeen && event.data.usage) {
            state.tokens += event.data.usage.total || 0;
            state.estimated = Boolean(event.data.usage.estimated);
            updateTokenLabel();
          } else if (event.type === "ERROR") {
            throw new Error(event.data.message || "Unknown error");
          }
        }
      }

      rendered.classList.remove("cursor");
      if (!assistantMessage.content) rendered.textContent = "NO RESPONSE RECEIVED.";
      state.messages.push(assistantMessage);
      if (epoch === state.epoch) {
        setEdge("READY");
        await persistSession();
      }
    } catch (error) {
      rendered.classList.remove("cursor");
      if (epoch !== state.epoch) return;
      if (error.name === "AbortError") {
        rendered.textContent = "STOPPED.";
        setEdge("STOPPED");
      } else {
        rendered.classList.add("error");
        rendered.textContent = `ERROR: ${error.message}`;
        setEdge("ERROR");
      }
      if (assistantMessage.content) state.messages.push(assistantMessage);
      await persistSession();
    } finally {
      state.abortController = null;
      state.busy = false;
      if (epoch === state.epoch) showPrompt();
    }
  }

  function keyValue(id) {
    const el = document.getElementById(id);
    if (el.dataset.clear === "true") return "";
    if (el.value.trim()) return el.value;
    return "__KEEP__";
  }

  function updatePanels() {
    document.querySelectorAll(".provider-panel").forEach((panel) => {
      panel.classList.toggle("active", panel.dataset.panel === providerSelect.value);
    });
    const link = PROVIDER_LINKS[providerSelect.value];
    apiLink.classList.toggle("hidden", !link);
    if (link) {
      apiLink.href = link.href;
      apiLink.textContent = link.label;
    }
  }

  async function openSettings() {
    updatePanels();
    try {
      const response = await fetch("/api/settings");
      const cfg = await response.json();
      providerSelect.value = cfg.provider;
      systemInput.value = cfg.system_prompt || "";

      const models = {
        "gemini-model": cfg.gemini.model,
        "openai-model": cfg.openai.model,
        "anthropic-model": cfg.anthropic.model,
        "ollama-model": cfg.ollama.model,
        "ollama-url": cfg.ollama.base_url,
      };
      Object.entries(models).forEach(([id, value]) => {
        document.getElementById(id).value = value || "";
      });

      const keys = {
        "gemini-key": cfg.gemini.key,
        "openai-key": cfg.openai.key,
        "anthropic-key": cfg.anthropic.key,
      };
      Object.entries(keys).forEach(([id, masked]) => {
        const el = document.getElementById(id);
        el.value = "";
        el.dataset.clear = "false";
        el.placeholder = masked ? `Saved: ${masked}` : "Not set";
      });
      updatePanels();
    } catch {
      // Leave the dialog usable with defaults.
    }
    dialog.showModal();
  }

  async function saveSettings() {
    const payload = {
      provider: providerSelect.value,
      system_prompt: systemInput.value,
      gemini_model: document.getElementById("gemini-model").value,
      gemini_api_key: keyValue("gemini-key"),
      openai_model: document.getElementById("openai-model").value,
      openai_api_key: keyValue("openai-key"),
      anthropic_model: document.getElementById("anthropic-model").value,
      anthropic_api_key: keyValue("anthropic-key"),
      ollama_model: document.getElementById("ollama-model").value,
      ollama_base_url: document.getElementById("ollama-url").value,
    };

    const button = document.getElementById("save-settings");
    button.disabled = true;
    button.textContent = "Saving...";
    try {
      const response = await fetch("/api/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      dialog.close();
      await loadStatus();
      await createNewSession("SETTINGS SAVED.");
    } catch (error) {
      window.alert(`Could not save settings: ${error.message}`);
    } finally {
      button.disabled = false;
      button.textContent = "Save & Restart";
    }
  }

  function renderGames() {
    const list = document.getElementById("games-list");
    const count = document.getElementById("games-count");
    list.replaceChildren();
    count.textContent = `${gameCatalog.length} ${gameCatalog.length === 1 ? "game" : "games"}`;
    if (!gameCatalog.length) {
      const empty = document.createElement("div");
      empty.className = "empty-games";
      empty.textContent = "Your library is empty. Add a game above to get started.";
      list.appendChild(empty);
      return;
    }
    gameCatalog.forEach((game) => {
      const row = document.createElement("article");
      row.className = "game-row";
      const copy = document.createElement("div");
      copy.className = "game-row-copy";
      const title = document.createElement("div");
      title.className = "game-title";
      title.textContent = game.title;
      const meta = document.createElement("div");
      meta.className = "game-meta";
      meta.textContent = `${game.source_name} · ${game.file}`;
      copy.append(title, meta);
      const actions = document.createElement("div");
      actions.className = "game-actions";
      const edit = document.createElement("button");
      edit.type = "button";
      edit.textContent = "Rename";
      edit.setAttribute("aria-label", `Rename ${game.title}`);
      edit.addEventListener("click", () => renameGame(game));
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "remove";
      remove.textContent = "Remove";
      remove.setAttribute("aria-label", `Remove ${game.title}`);
      remove.addEventListener("click", () => removeGame(game));
      actions.append(edit, remove);
      row.append(copy, actions);
      list.appendChild(row);
    });
  }

  async function openGames() {
    const status = document.getElementById("game-form-status");
    status.textContent = "";
    status.classList.remove("error");
    try {
      await refreshCatalog();
    } catch (error) {
      status.textContent = error.message;
      status.classList.add("error");
    }
    renderGames();
    gamesDialog.showModal();
  }

  async function submitGame(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const button = form.querySelector("button[type='submit']");
    const status = document.getElementById("game-form-status");
    status.classList.remove("error");
    status.textContent = "Checking page and image…";
    button.disabled = true;
    try {
      const response = await fetch("/api/games/add", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: document.getElementById("game-title").value.trim(),
          page_url: document.getElementById("game-url").value.trim(),
        }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Could not add that game.");
      gameCatalog = gameCatalog.filter((game) => game.slug !== result.game.slug);
      gameCatalog.push(result.game);
      renderGames();
      status.textContent = `Added ${result.game.title}.`;
      form.reset();
      await refreshCatalog();
      renderGames();
    } catch (error) {
      status.textContent = error.message;
      status.classList.add("error");
    } finally {
      button.disabled = false;
    }
  }

  async function renameGame(game) {
    const title = window.prompt("Game title", game.title);
    if (title === null || title.trim() === game.title) return;
    try {
      const response = await fetch(`/api/games/${encodeURIComponent(game.slug)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: title.trim() }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Could not rename that game.");
      gameCatalog = gameCatalog.map((item) => item.slug === game.slug ? result.game : item);
      if (loadedProgram?.slug === game.slug) loadedProgram = result.game;
      renderGames();
    } catch (error) {
      window.alert(error.message);
    }
  }

  async function removeGame(game) {
    if (!window.confirm(`Remove “${game.title}” from your library?`)) return;
    try {
      const response = await fetch(`/api/games/${encodeURIComponent(game.slug)}`, { method: "DELETE" });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Could not remove that game.");
      gameCatalog = gameCatalog.filter((item) => item.slug !== game.slug);
      if (loadedProgram?.slug === game.slug) loadedProgram = null;
      renderGames();
    } catch (error) {
      window.alert(error.message);
    }
  }

  async function toggleFullscreen() {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch {
      // Browsers may block fullscreen; the app still fills the viewport.
    }
    focusPrompt();
  }

  let fullscreenRequested = false;
  function requestFullscreenOnce(event) {
    // Standard browsers reject fullscreen without a user gesture. This keeps
    // the first interaction as the earliest reliable automatic entry point.
    if (fullscreenRequested) return;
    if (event.target && event.target.closest && event.target.closest("#fullscreen-btn")) return;
    fullscreenRequested = true;
    document.documentElement.requestFullscreen().then(focusPrompt).catch(() => {});
  }

  providerSelect.addEventListener("change", updatePanels);
  document.getElementById("settings-btn").addEventListener("click", openSettings);
  document.getElementById("games-btn").addEventListener("click", openGames);
  document.getElementById("close-games").addEventListener("click", () => gamesDialog.close());
  document.getElementById("add-game-form").addEventListener("submit", submitGame);
  document.getElementById("fullscreen-btn").addEventListener("click", toggleFullscreen);
  document.getElementById("sessions-btn").addEventListener("click", toggleSidebar);
  document.getElementById("close-sidebar").addEventListener("click", closeSidebar);
  document.getElementById("new-chat").addEventListener("click", () => createNewSession("NEW CHAT."));
  sidebarBackdrop.addEventListener("click", closeSidebar);
  document.getElementById("close-settings").addEventListener("click", () => dialog.close());
  document.getElementById("cancel-settings").addEventListener("click", () => dialog.close());
  document.getElementById("save-settings").addEventListener("click", saveSettings);

  document.querySelectorAll(".clear-key").forEach((button) => {
    button.addEventListener("click", () => {
      const input = document.getElementById(button.dataset.key);
      input.value = "";
      input.dataset.clear = "true";
      input.placeholder = "Will be removed on save";
      input.focus();
    });
  });
  document.querySelectorAll("input[type='password']").forEach((input) => {
    input.addEventListener("input", () => {
      input.dataset.clear = "false";
    });
  });

  document.addEventListener("keydown", (event) => {
    if (event.ctrlKey && event.key.toLowerCase() === "c" && basicMode && state.busy) {
      event.preventDefault();
      basicRuntime.requestStop();
      setEdge("STOPPING BASIC...");
    } else if (event.key === "F1") {
      event.preventDefault();
      if (!gameActive) createNewSession("NEW SESSION.");
    } else if (event.key === "F2") {
      event.preventDefault();
      if (dialog.open) dialog.close();
      else openSettings();
    } else if (event.key === "F3") {
      event.preventDefault();
      toggleSidebar();
    } else if (event.key === "F6" && gameActive) {
      event.preventDefault();
      event.stopPropagation();
      closeGame();
    } else if (event.key === "Escape" && sidebar.classList.contains("open")) {
      closeSidebar();
    } else if (event.key === "Escape" && state.abortController) {
      state.abortController.abort();
    }
  });

  document.addEventListener("fullscreenchange", focusPrompt);
  window.addEventListener("pointerdown", requestFullscreenOnce, { once: true });
  window.addEventListener("keydown", requestFullscreenOnce, { once: true });

  updateTokenLabel();
  ensureCatalog();
  Promise.all([loadStatus(), runBoot()]);
})();
