# Chat64

A Commodore 64-inspired chat interface powered by your choice of LLM. The browser shows the authentic C64 screen arrangement: a light blue border around a dark blue 40-column-style text area. The model sits behind a provider interface so new backends can be added without touching the UI.

## Features

- Full-viewport C64 screen with light blue border, dark blue text area, and subtle scanlines
- Authentic boot sequence ending at `READY.`; type the prompt directly after it
- Streaming replies written into the screen like terminal output
- Latin user input is displayed and sent in uppercase, like a C64; non-Latin input preserves its original casing
- Modern Settings dialog (gear button or `F2`) for provider, model, API key, and instructions, with a direct link to the selected provider's API/subscription page
- Providers included: Google Gemini, OpenAI, Anthropic Claude, local Ollama, and demo mode
- Settings persist to the local `.env` file
- Persistent chat sessions stored locally in SQLite, with a slide-out sidebar for new, saved, and deleted chats
- Discreet token counter in the screen border, using real usage data where the provider reports it
- Keyboard shortcuts: `↑`/`↓` history, `F1` new chat, `F2` settings, `F3` chats, `F6` exit a game, `Esc` stop/cancel

## Setup

1. Install dependencies:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. Optionally copy `.env.example` to `.env` and add a key:

   ```bash
   cp .env.example .env
   # edit .env, or use the in-app Settings dialog
   ```

   Free-tier Gemini works with a key from <https://aistudio.google.com/app/apikey>.

3. Run the app:

   ```bash
   uvicorn app.main:app --reload
   ```

4. Open <http://127.0.0.1:8000>.

Without a key, Chat64 starts in demo mode. Press `F2` or click the gear in the screen border to connect a real model.

## Fullscreen

The interface fills the browser viewport immediately. Browsers do not allow a web page to enter true fullscreen on launch without a user gesture; Chat64 requests fullscreen on the first click or keypress. The expand button in the border toggles it, and `F11` also works. Input focus is restored automatically when entering or leaving fullscreen. For automatic kiosk-style startup, launch Chrome with a browser flag, for example:

```bash
open -na "Google Chrome" --args --kiosk http://127.0.0.1:8000
```

## Chats and token usage

Chats are saved automatically to `chat64.db` in the project directory. On reload, the most recent chat is restored. Use the menu button in the screen border (or `F3`) to switch, start, or delete chats. A small token counter appears in the lower-left of the border; it uses provider-reported usage, with a `~` prefix for demo mode's estimate.

## C64 game mode

Type C64-style commands right at the `READY.` prompt:

- `ADD https://c64online.com/c64-games/pac-man/` — add a C64Online game page to the catalog. Chat64 reads the page's game title and exact media filename (including formats such as `.zip` and `.crt`), verifies the remote file with a HEAD request, and stores only catalog metadata in `chat64.db`; it does not download the image during this step.
- `LOAD "BATMAN",8,1` — look up a game in the local catalog (`/api/games`) and stage it
- `RUN` — start the pinned, self-hosted EmulatorJS C64 emulator on the **same screen** and load the selected game image
- `LIST` — show available games
- `HELP` — show local commands
- `NEW` — clear the chat

Anything that is not a local command goes to the LLM as usual. In game mode, arrow keys move, `Space` is passed to the C64 keyboard, and `Ctrl`/`Shift` can act as joystick fire; `F6` stops the emulator and returns to `READY.` and the chat. `Esc` remains available to leave browser fullscreen.

The starter catalog is in `app/games.py`; games added with `ADD` are persisted in the SQLite database. At `RUN`, the selected game image is served through the same-origin `/api/games/` route from C64Online. Game programs are credited to [C64Online](https://c64online.com/).

The emulator is [EmulatorJS 4.2.3](https://github.com/EmulatorJS/EmulatorJS/tree/v4.2.3), self-hosted under `static/emulatorjs/` with the VICE `vice_x64` C64 core. The cycle-exact `vice_x64sc` alternative is also vendored. EmulatorJS is GPL-3.0; see `static/emulatorjs/LICENSE`. The VICE core's license and attribution are available in EmulatorJS's in-emulator information menu; VICE source is at <https://github.com/VICE-Team/VICE>. The app uses locally vendored assets and does not fetch EmulatorJS runtime files from a CDN.

## Provider architecture

`app/llm/base.py` defines the `LLMProvider` interface. Adapters live in `app/llm/` and are selected by `app/provider_manager.py`. Gemini uses the stateful Interactions API; OpenAI and Anthropic use streaming REST; Ollama uses its local streaming endpoint. Add another provider by implementing `stream_reply()` and registering it in `app/llm/__init__.py` and `PROVIDERS` in `app/config.py`.

## Font

The interface uses [Sixtyfour](https://github.com/jenskutilek/homecomputer-fonts), licensed under the SIL Open Font License 1.1, for its C64-style Latin text. Messages containing scripts outside the font's coverage switch to the operating system's UI font stack for readable multilingual input and replies. See `static/fonts/OFL.txt`.
