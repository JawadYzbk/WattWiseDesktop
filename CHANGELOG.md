# Changelog

## 1.0.5

- Fixed: "Generator time…" did nothing in 1.0.4. The window never opened, so there was no way to mark a generator run at all.
- Marking is now a single click. **Mark generator…** in the Grid power panel (or the tray menu) lists each stretch of grid-on time and turns a whole run into a generator run in one click -- click it again to take it back. A custom range is still there for a run that was only partly the genset.
- Generator time now shows in yellow in the window's grid charts too, not just the tray popup, and the "Today" and "Last 24 hours" figures count mains power only, with the generator hours noted underneath.

## 1.0.4

- Mark the hours you ran the generator, so they stop counting as mains power. Right-click the tray icon and pick "Generator time…" to mark a range, undo a mark, or see what you have marked already.
- Marked hours show in their own colour in the grid history, and the "last 24 hours" figure now counts only real mains power, with the generator time noted beside it.
- The grid forecast no longer learns from generator runs, so it predicts when mains power actually returns.

## 1.0.3

- Updates still arrive when GitHub's API limit is reached (common on a VPN or shared connection): WattWise falls back to the normal release page.

## 1.0.2

- The title bar is now part of the glass: the whole window is one sheet of Windows' native acrylic, with the standard minimize, maximize and close buttons.
- No more flicker while dragging or resizing the window: the blur is drawn by Windows itself.
- Drag the window from the top strip, double-click it to maximize, and hover the maximize button for snap layouts.

## 1.0.1

- The main window now has the same blurred acrylic background as the tray flyout, with translucent cards. It stays solid when Windows transparency effects are off.
- While the window is dragged or resized it uses a lighter blur, so moving it stays smooth.

## 1.0.0

- WattWise for Windows: tray icon with live battery and grid status, alerts with sound and voice, and a full window with Overview, History and Settings.
- New hover flyout with a blurred acrylic background: battery ring, grid state, forecast, power chart and grid history.
- Installs updates by itself: checks GitHub when it starts and twice a day, downloads in the background and restarts silently.
- App version shown in the tray menu, the flyout, the window and Settings.
