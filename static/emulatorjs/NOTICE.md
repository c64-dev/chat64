# Emulator components and licenses

Chat64 bundles EmulatorJS **4.2.3** and VICE **`vice_x64`** and **`vice_x64sc`** core data, locally hosted in `static/emulatorjs/`. The app selects the non-cycle-exact `vice_x64` for smoother browser performance; `vice_x64sc` remains available as the cycle-exact alternative.

- EmulatorJS source and corresponding version: <https://github.com/EmulatorJS/EmulatorJS/tree/v4.2.3>
- EmulatorJS license: GNU GPL version 3; see `LICENSE` in this directory.
- VICE project source: <https://github.com/VICE-Team/VICE>. The core's detailed license and notices are included in its EmulatorJS core package and are available through EmulatorJS's in-emulator information menu.
- EmulatorJS CDN is used only as the upstream download source for these pinned files; the browser loads runtime assets from this app, not from the CDN.

The emulator and core are separate components from Chat64. Their respective upstream projects retain their copyrights and licenses.
