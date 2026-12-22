# PROJECT NOTES – Digonto Vector

Updated 22 Dec 2026. Context and rules: [CONTEXT.md](CONTEXT.md).

## Status
- Version in `digonto-app.json`: **1.7.10**
- Newest published release: **v1.7.7 (2026-12-19)**
- Builds: Linux amd64 + arm64 (.deb), Windows (.exe), macOS Intel + M chip (.dmg).
- Shipped in DigontoOS through the apt repo (digonto-os-update).

## Last changes
- 1.7.10 (22 Dec): Digonto OS themes reach every colour of the style sheets and the palette (work areas, fields, lines; other purples move to the theme's hue), not only the accents.
- 1.7.9 (22 Dec): liquid glass - shiny glass buttons, calm glass scroll bars with round arrow buttons, glass-ball window buttons; on Digonto OS the window glass, colours and the app's logo follow the theme (Dusk / Night Sky) and the program restarts itself in the new theme (not while there are unsaved changes)
- 1.7.8 (22 Dec): macOS: no more dark square corners (no own shadow ring there, macOS draws the shadow); the same 3-row dotted resize corner in every program; dialogs can never crash the glass painting
- 1.7.7 (19 Dec): Digonto Logo is no longer a program of its own – its logo ideas live in Vector; the Linux package replaces `digonto-logo` (apt removes the old Logo), "Digonto Logo" names gone from exports
- 1.7.6 (19 Dec): faster – no Python filter on every event any more (menus, dialogs and drop-downs are set up once through the style; the resize arrow filter only while the arrow shows), same look
- 9ae9bdc Release 1.7.5: glass rim on windows (4 px, 2 px on small ones), menus and dialogs in our glass
- 0b3db02 Release 1.7.4: no black square around the window, scroll bars 22 px clear of the corners
- c6c792f Release 1.7.3: scroll bars clear of the rounded corners
- 3b53254 Release 1.7.2: resize arrow only on the border, blur off by default
- d93bd79 Release 1.7.1

## Open
- **Every button must work** – full check of all buttons, menus and dialogs (this is the next job in the apps chat).
- Store screenshots: 1 in `assets/screenshots/` – add up to 4.
- Real menus in the DigontoOS top bar (global menu) for this app, like macOS.

## Next steps
1. Button/menu check and fixes (apps chat), then release with a higher version.
3. Keep `digonto_ui.py` / `digonto_frame.py` in step with the other apps.

## Where work happens
Razaur works in 3 chats of the Claude project "Digonto": **DigontoOS and PC**, **apps** (this repo's changes), and one more.
Project docs: `claude/digonto-apps-handoff.md`, `claude/digonto-next-chat-2026-12-16.md`.
