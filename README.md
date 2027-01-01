# Chat64

**Version 1.1.0**

Chat64 brings a little 1980s charm to conversations with modern AI. Type at a familiar `READY.` prompt, watch replies appear as they stream in, and choose the AI provider that works for you. It also includes a C64 game mode for discovering games and playing them right in the same screen.

The interface takes its cues from the Commodore 64: a blue screen, a friendly boot sequence, and just enough retro character—backed by a modern web app and a provider-based design.

## Features

- A full-window C64-inspired screen with subtle scanlines and a boot sequence ending at `READY.`
- Streaming conversations, with Latin input styled in uppercase and multilingual text kept readable
- Your choice of Google Gemini, OpenAI, Anthropic Claude, Ollama, or built-in demo mode
- A settings panel for providers, models, API keys, and assistant instructions
- Local chat history and token counts
- C64 game catalog commands, with games launching in the same screen
- A lightweight BASIC V2-style programming mode with numbered lines and common statements
- Handy keyboard shortcuts: `↑`/`↓` for history, `F1` for a new chat, `F2` for settings, `F3` for chats, `F6` to exit a game, and `Esc` to stop or cancel

## Setup

1. Create a virtual environment and install the dependencies:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. (Optional) Add an API key in the app's Settings, or copy `.env.example` to `.env` and fill one in:

   ```bash
   cp .env.example .env
   # Add a provider key, or leave them blank to use demo mode
   ```

   Free-tier Gemini works with a key from <https://aistudio.google.com/app/apikey>.

3. Run the app:

   ```bash
   uvicorn app.main:app --reload
   ```

4. Visit <http://127.0.0.1:8000> and say hello at `READY.`

No API key? No problem—Chat64 starts in demo mode. When you're ready to connect a provider, press `F2` or choose the gear in the screen border. A Gemini key is available from <https://aistudio.google.com/app/apikey>.

## Fullscreen

Chat64 fills the browser window. Browsers require a user gesture before a page can enter true fullscreen, so Chat64 asks on the first click or keypress. You can also use the expand button or `F11`; focus returns to the prompt when fullscreen changes. For a kiosk-style launch, start Chrome with:

```bash
open -na "Google Chrome" --args --kiosk http://127.0.0.1:8000
```

## Chats and token usage

Chat64 saves conversations locally in `chat64.db` and restores your most recent chat when you return. Open the chats menu in the screen border—or press `F3`—to switch between conversations, start a fresh one, or delete an old one. The small counter in the lower-left shows reported token usage; demo-mode estimates are marked with `~`.

## C64 game mode

Want to play? Open the **▣ Games** button in the border toolbar to review, rename, remove, or add catalog entries. The library accepts a C64Online page or a public HTTPS page/direct link. Generic page scraping is limited to pages that expose a direct supported C64 image link (`.prg`, `.crt`, `.d64`, `.zip`, and related formats); dynamic-only or embedded-player sites may not work.

Type these C64-style commands at the `READY.` prompt:

- `ADD https://c64online.com/c64-games/pac-man/` — add a game from its C64Online page. Chat64 finds the real filename and format, checks that the image is available, and saves the catalog details. It does **not** download the game until you run it.
- `LOAD "BATMAN",8,1` — find a title in the catalog and select it
- `RUN` — launch the selected game in the same screen
- `LOAD "$",8` — browse the catalog
- `HELP` — see the available commands
- `NEW` — start a fresh chat

Anything that isn't a local command is sent to your selected AI provider. In a game, use the arrow keys to move; `Space` is passed to the C64 keyboard, while `Ctrl` or `Shift` can act as fire. Press `F6` to leave the game and return to chat. `Esc` exits browser fullscreen.

The starter catalog lives in `app/games.py`; games you add are saved locally in SQLite. C64Online images use the same-origin game route; generic HTTPS catalog entries are fetched through the same route and cached locally on first run. The app rejects private/local hosts and unsupported formats.

Chat64 uses a self-hosted copy of [EmulatorJS 4.2.3](https://github.com/EmulatorJS/EmulatorJS/tree/v4.2.3) with the VICE `vice_x64` C64 core (`vice_x64sc` is also included as an alternative). EmulatorJS is GPL-3.0; see `static/emulatorjs/LICENSE`. VICE licensing details are available in the emulator's information menu; the project is at <https://github.com/VICE-Team/VICE>. Runtime assets are served locally by Chat64.

## BASIC mode

Type `BASIC` or start with a numbered line such as `10 PRINT "HELLO"` to enter the local BASIC-compatible environment. Use `LIST` to inspect the program, `RUN` to execute it, `NEW` to clear it, and `CHAT` to return to LLM chat. The initial interpreter supports `PRINT`, `LET` and assignments, arithmetic and comparisons, `GOTO`, `IF...THEN`, `FOR...NEXT`, `REM`, `END`, and `STOP`. This is a practical subset implemented in JavaScript; it does not boot the copyrighted Commodore ROM or emulate every BASIC V2 feature.

## Provider architecture

The provider interface is in `app/llm/base.py`, with adapters in `app/llm/` and selection handled by `app/provider_manager.py`. Gemini uses the Interactions API; OpenAI and Anthropic use streaming REST APIs; Ollama connects to a local server. To add a provider, implement `stream_reply()` and register it in `app/llm/__init__.py` and `PROVIDERS` in `app/config.py`.

## Font

The interface uses [Sixtyfour](https://github.com/jenskutilek/homecomputer-fonts), licensed under the SIL Open Font License 1.1, for its C64-style Latin text. Messages containing scripts outside the font's coverage switch to the operating system's UI font stack for readable multilingual input and replies. See `static/fonts/OFL.txt`.
