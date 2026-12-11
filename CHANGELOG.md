# Changelog

The version lives in one place: `__version__` in `src/white_background_batch/__init__.py` (and `version` in
`pyproject.toml`, which a test keeps in sync). It is shown in the window title, in the footer of the app, in the
installer and in the error log. Bump it, then add an entry here, before building a new installer.

## 1.3.7

- Lite mode now displays the selected output folder and lets you change it without leaving Lite mode. The app verifies the folder is writable before processing and locks the destination during a batch.
- Output files are created without overwriting existing names; save errors are reported as failures.
- EXIF rotation is now optional and off by default in Lite and full mode.
- The Runware reachability indicator starts green and turns red only after three consecutive failed checks; the orange checking state is removed.
- Lite branding and spacing are improved, the full-mode model label is shortened to “Model”, and the Modal selector is temporarily hidden.
- If an automatic update fails, the user can open the release ZIP download in a browser.

## 1.3.6

- Lite mode now lets you remove a selected photo or clear the whole queue.
- Selecting a thumbnail keeps the preview selection in sync.

## 1.3.5

- The main window appears before background startup work begins, and the Runware SDK is preloaded at low priority.
- The local segmentation model is loaded on demand when **Lokaal** is selected or a local batch starts.
- Runware batch processing now submits up to five requests in parallel.
- Exact duplicate images are removed from the queue before processing, with a notice to the user.

## 1.3.4

- Removed the remote diagnostics UI and reporting paths; legacy diagnostics settings are cleared, and this app no longer sends remote reports.
- Added a Runware API-key manager. Keys are protected with Windows DPAPI for the current account, and legacy plaintext keys are migrated out of `cloud_token.json`.
- Runware authentication rejection stops queued requests and points users to the local engine instead of repeating provider failures.
- The footer can export a reviewed, editable support log with credentials, user-profile paths and photo filenames redacted.
- Release packaging verifies that the latest published signature matches the embedded updater key and blocks unverified key transitions by default.

## 1.3.3

- When an update is found during startup, the app now asks whether to install it now or later; the existing update notice remains available for later.
- If a small patch is unavailable, the signed full update is now staged and installed automatically, then the app restarts.
- The version popup now lists the latest three releases, including 1.3.3.

## 1.3.2

- Updates are now authenticated: the release manifest carries an Ed25519 publisher signature (`manifest.json.sig`) and the app refuses unsigned or tampered releases. Rotate keys with `scripts\release_keys.py`; the public key is embedded in the app, and Windows DPAPI protects the private key for the release account.
- In-place updates no longer overwrite the live installation: the new build is assembled next to it, the app swaps directories after closing, and if the updated build does not report healthy within 90 seconds the previous version is restored and started automatically.
- The full-zip fallback is verified against the signed manifest as well, downloads are size-capped, and packaged builds no longer read a private-repository token from `cloud_token.json` (production release assets must be public).
- Dependencies are pinned to compatible ranges and `cryptography` is a new runtime dependency.

## 1.3.1

- Clicking the update notice now installs the update in place: only the changed files are downloaded (a patch of a few MB instead of the whole zip), the app closes, copies them over the installation and starts again. Falls back to the full zip when no patch fits or the folder is not writable.
- `scripts\package_release.py [app_dir] --base <older build>` writes `manifest.json` and a `.patch.zip`; upload both next to the full zip.

## 1.3.0

- Lite view completed: thumbnails turn into the processed result, frameless rounded window with its own header, centred settings gear.
- Fixed the themes: after using the Lite view the window background stayed black in the Licht and Iets donkerder themes. The window title bar now follows the chosen theme too.
- Fixed a crash in the Lite thumbnail list when a queued photo no longer exists on disk.
- Build spec bundles the pymatting metadata again (fixes Model laden mislukt).

## 1.2.11

- Fixed the themes: after using the Lite view the window background stayed black in the Licht and Iets donkerder themes. The window title bar now follows the chosen theme too.

## 1.2.10

- Fixed Model laden mislukt: No package metadata was found for pymatting in the 1.2.8 and 1.2.9 builds: the build spec now bundles the pymatting metadata again. Use 1.2.10.
- Lite view: the settings gear icon is now centred in its button.

## 1.2.9

- Lite view: once a photo is processed, its thumbnail switches to the white-background result so you can see the outcome at a glance.
- Lite view: the native title bar is replaced by a rounded, frameless window with its own header (drag to move, minimise and close buttons). The settings gear returns to the full view, which has the normal title bar again.
- Not verified on every screen size.

## 1.2.8

- Added a "Lite modus" button in the full view. The lite view has a new compact design: header with logo and Start button, a settings gear that returns to the full view, a drop zone, and an engine dropdown (Lokaal, Cloud, Runware).
- In the lite view, added photos are shown as thumbnails with their name and status (Gereed, In wachtrij, Verwerkt, Mislukt), plus a "+ Foto's toevoegen" button.
- Not verified on every screen size.

## 1.2.7

- Clicking the version number at the bottom right shows a pop-up with the latest three updates, instead of opening the log folder.
- The Modal status ("Modal: OFFLINE", "OPSTARTEN...", "ONLINE") is refreshed every 5 seconds instead of every 15 seconds.
- Not verified on every screen size; a full batch with local Rembg was not re-run after the fix.

## 1.2.6

- Local background removal ("Rembg (Lokaal)") no longer fails with `No package metadata was found for pymatting` in the packaged exe. The build now bundles the pymatting package metadata. The 1.2.5 exe still has this bug; use 1.2.6.
- The window no longer grows past the bottom of the screen when a batch starts. The space for the progress bar is reserved, so the layout stays the same when it appears.
- The orange `Modal: OPSTARTEN...` status is normal: the shared Modal container is starting. It is not an error.
- Parallel processing is unchanged: up to 3 photos at once for both Modal and Runware (BiRefNet General).
- Build: the README build command now includes `--add-data` for assets and `--copy-metadata pymatting`.
- Not verified on every screen size; a full batch with local Rembg was not re-run after the fix.

## 1.2.5

- BiRefNet General via Runware works again. The Runware key is stored in `cloud_token.json` next to the Modal token.
- Removed the "Runware API" header button; the key no longer has to be entered in the app.
- Pong: added a "Score resetten" button.
- The model dropdown hover text describes the current models (Rembg local, BiRefNet General via Runware).
- Build: the PyInstaller command bundles `assets` so the Pong logo and window icon load.

## 1.2.4

- Added an orange `OPSTARTEN...` state while the shared Modal container starts and loads the model.

## 1.2.3

- Added a shared Modal server status indicator with an idle countdown; status polling reads Modal's control plane
  and does not invoke image processing.
- Extended the Modal container keep-warm window from 15 seconds to five minutes.
- Included the Modal client in packaged Windows builds so they can query status and use Cloud with a separately
  supplied token.

## 1.2.2

- Added optional, off-by-default diagnostics. Each participant must explicitly consent and enter the shared
  diagnostics code; only limited system details and batch totals are sent, linked to a random installation ID.
  Photos, filenames, paths and local log contents are never uploaded. Reports expire after seven days and the next
  hourly cleanup, and can be deleted when diagnostics is switched off.
- Added a separately deployed Modal diagnostics API and password-protected dashboard.

## 1.2.1

- Switching Cloud on now starts the Modal container immediately (also without photos in the list), so the ±1 minute
  cold start overlaps with adding photos instead of delaying the first batch.

## 1.2.0

- Cloud cold start: while the first photo waits for the Modal container the status explains this and counts the
  seconds ("Cloud start op – de eerste foto duurt ongeveer 70 s").
- Cloud cost indicator next to the status: estimated cost of the current batch and of the session (T4 + 1 CPU + 2 GB,
  per second, including the keep-warm tail). It is an estimate; Modal Billing has the real amount.
- Per-photo status in the list: Gereed, In wachtrij, ⏳ Bezig..., ✓ Verwerkt, ✗ Mislukt.
- `CHANGELOG-NL.md` in the private GitHub repo is updated for every final build.

## 1.1.3

- The "new version available" footer message blinks between the theme colour and red until it is clicked.

## 1.1.2

- The brush circle now stays centred on the mouse after zooming or scrolling.

## 1.1.0

- Update check at startup (GitHub Releases, also a private repository via a read-only `github_token` in
  `cloud_token.json`): the footer shows "Nieuwe versie … beschikbaar"; a click downloads the zip to Downloads.
  Only the version is fetched; nothing is uploaded. `scripts\package_release.py` makes the release zip without the
  shared tokens. `cloud_token.json` is also read from `%LOCALAPPDATA%\MPR Remove BG\`, so it survives updates.
- Turning on Cloud stops (or frees) the local model; turning it off loads it again.
- Cloud container: 1 CPU, 2 GB RAM, 15 s keep-warm.

## 1.0.0

- Batches of up to 100 photos (was 20).
- Brushes: undo per stroke (**Ongedaan maken**, Ctrl+Z; 25 steps, also after **Herstelling wissen**), and pan the
  zoomed preview with the middle mouse button (or the left button when no brush is selected).
- The brush circle stays on the mouse while zooming and scrolling, and zooming goes towards the mouse.
- Error log in `%LOCALAPPDATA%\MPR Remove BG\logs` (opened by clicking the footer text); it stays on the computer.
- Softer, more accurate edges on white, black and transparent backgrounds (colours are no longer darkened at
  semi-transparent edge pixels); creating the cutout is also faster.
- Lower memory use on PCs with less than 10 GB of RAM (same output).
- Remembers the output folder, background, format, **Bijsnijden**, quality and theme.
- Experimental, opt-in Cloud (Modal) mode (off at every start, blocked on PCs with about 16 GB of RAM or more).
- The window always opens large enough to show everything.
