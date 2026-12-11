# MPR Remove BG

Download the latest Windows release from [GitHub Releases](https://github.com/Pokabu07/mpr-remove-bg/releases/latest).

A local Windows desktop app for cleaning product photos in batches of up to 100. It detects the visible item, including small connected details such as cables where the model can identify them, suppresses faint mask pixels that commonly represent cast shadows, and can export on white, black, or transparent backgrounds. Original photos are never modified.

## Requirements

- Windows 10 or 11
- Python 3.11 or newer
- An internet connection on the first processing run to download the segmentation model

### Local processing computer

The local model runs on the CPU; a dedicated GPU is not required. A modern multi-core CPU and 8 GB or more of RAM are a practical baseline, while 16 GB or more is recommended for large photos or smoother multitasking. There is no hard minimum enforced by the app. Below 10 GiB of installed RAM it enables ONNX Runtime's lower-memory mode, which can reduce speed; close other memory-heavy apps if processing runs out of memory. On Windows CPU-only systems, allow space for the downloaded model and an additional machine-specific optimized cache of about 245 MB.

Processing is local. The first batch downloads the `birefnet-general-lite` model to `rembg`'s local cache, which may take a few minutes depending on the connection. The app shows a busy indicator and names this setup step; later runs use the cached model offline.

On Windows CPU-only setups, the app also saves a machine-specific optimized model under `%LOCALAPPDATA%\MPR Remove BG\model-cache` (about 245 MB). Creating it may make the first load slower, but later starts can load it faster. It is regenerated when the model, CPU features or ONNX Runtime version change; accelerated providers continue to use the normal model. If the optimized cache is unusable, the app logs the problem and loads the original model instead. Deleting the cache is safe; it will be recreated when needed.

The local model is not loaded at application startup. It starts loading when you select **Lokaal** or begin a local batch, and stays available for later local batches during that app session.

## Install and run

From this project folder, open PowerShell and run:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[test]"
python -m white_background_batch
```

If PowerShell blocks virtual-environment activation, run the environment's interpreter directly instead:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
.\.venv\Scripts\python.exe -m white_background_batch
```

Add up to 100 photos using **Foto's toevoegen** or drag them into the window. In Lite mode, select a thumbnail and choose **Foto verwijderen** to remove just that photo, or **Alles verwijderen** to empty the queue. Lite mode shows the selected output folder and lets you change it with **Map kiezen**. Before each batch, the app checks that the folder can be created and written to, then keeps that destination fixed until processing ends. The saved files' full paths are available in each queue item's tooltip; failed writes are reported as failed photos, not successful saves. Choose **Bijsnijden** to trim empty margins around the detected object. **EXIF draaien** is optional and off by default; when enabled, the app applies the camera orientation stored in the photo metadata to the preview and processed output. It does not infer a product's semantic "top" side, and it never changes the original photo. Then choose an output folder, a white/black/transparent background, and JPG or PNG, and select **Batch verwerken**. JPG is the default; use the **Kwaliteit** slider to set its quality (75% is recommended). Choosing a transparent background switches to PNG. The default output folder is `Pictures\MPR-Remove-Background`. After the batch, select a processed photo to inspect and edit its cutout in the **Resultaat** preview before saving. The app remembers the output folder, background, format, **Bijsnijden**, **EXIF draaien**, quality and theme for the next start.

If a selected Runware service rejects its API key, the app stops further queued requests, marks the remaining photos as skipped, and explains how to check the key or continue with **Lokaal**. Local processing does not use a Runware key.

If the automatic cutout removed too much, select **Herstelkwast** and paint over the area on the **Resultaat** preview to restore it from the original photo. If unwanted remnants remain, select **Wisser** and paint over them to make them transparent. Whichever brush you used last wins on a given spot. A circle around the cursor shows the size of the active brush. Scroll the mouse wheel over the preview to zoom between 100% and 400% (towards the mouse), and drag with the middle mouse button to move around the zoomed image. Use **Grootte** to change the brush size, **Ongedaan maken** (Ctrl+Z) to take back the latest stroke (up to 25), and **Herstelling wissen** to clear all brush strokes for that photo (this can be undone too). Background and **Bijsnijden** changes update the preview immediately. **Opslaan** saves the edited result to the output folder using the current format, background, and quality settings; it never overwrites existing files, so repeated saves create `_2`, `_3`, and so on. Brush edits are kept only for the photo currently shown; selecting another photo discards unsaved brush edits. The cutouts from the last batch are kept in a temporary folder while the app is open and removed when it closes.

## Experimental cloud mode (Modal; temporarily unavailable in the app)

The **Cloud (Modal)** selection is temporarily hidden in the desktop app. If restored, this mode sends the original photos to a Modal server that runs the same BiRefNet model, then applies the returned mask locally. The result is pixel-identical to the local result and needs little RAM, but photos leave the computer, it costs Modal credit, and it needs internet. The user's computer does not need a GPU for this mode; the GPU is on Modal. The default remote container uses one T4 GPU, 1 CPU and 2 GB RAM and stays warm for five minutes after the last request (a GPU needs a payment method on the Modal account). For CPU-only Modal deployment, set `MPR_MODAL_GPU=cpu`; that remote container uses 8 CPUs and 16 GB RAM. Install the cloud extra (`python -m pip install -e ".[cloud]"`), log in (`python -m modal token new`), and deploy once with `python -m modal deploy cloud\modal_app.py`. The packaged app includes the Modal client but not credentials; provide `cloud_token.json` separately. The cloud choice is never remembered.

If an automatic update cannot be completed, the app offers to open the release ZIP download in your browser instead.

## Runware API key

Use the **API-sleutels** button to add, replace, or remove your Runware key. The footer starts green and checks whether the API host is reachable over TLS at startup and every 30 seconds; it switches to red `OFFLINE` only after three consecutive checks fail. It does not validate your API key or account balance. The key is protected with Windows DPAPI for the current Windows account and is not stored in `cloud_token.json`. Older plaintext Runware keys found in `cloud_token.json` are migrated to protected storage and removed from that file. The Runware SDK is preloaded in a low-priority background thread after the main window appears, so it does not delay the initial UI. Runware sends selected photos to its service and may incur provider charges; local processing does not need a key. Modal credentials remain separate.

## Diagnostics and privacy

Remote diagnostics have been removed from the app. It no longer sends startup, batch, or update reports. The previously deployed diagnostics service has been disabled, and reports stored there were deleted. Older app versions may still attempt to send diagnostics, but the retired service no longer accepts requests. Local logs remain on the device and can be shared manually using the reviewed **Logboek exporteren** preview.

## Version and error log

The version (see [CHANGELOG.md](CHANGELOG.md)) is shown in the window title and in the footer. Problems are written to `%LOCALAPPDATA%\MPR Remove BG\logs\mpr-remove-bg.log`. Click **Logboek exporteren** to review an editable preview of the recent logs and save a support copy. The preview redacts recognizable keys and tokens, user-profile paths, and photo filenames; review it for anything else you do not want to share. Nothing is uploaded automatically, and the original logs stay on the computer.

## Tests

```powershell
python -m pytest
```

## Build a Windows executable

With the virtual environment active, install the optional build dependency and create a windowed executable:

```powershell
python -m pip install -e ".[windows-build]"
python scripts\build_icon.py
$icon = (Resolve-Path 'src\white_background_batch\assets\mpr_icon.ico').Path
$assets = (Resolve-Path 'src\white_background_batch\assets').Path
python -m PyInstaller --noconfirm --distpath .pyinstaller-dist-1.3.7 --workpath .pyinstaller-build-1.3.7 "MPR Remove BG.spec"
python scripts\package_release.py ".pyinstaller-dist-1.3.7\MPR Remove BG" --base ".pyinstaller-dist-1.3.6\MPR Remove BG" --output-dir "release\1.3.7"
```

The release zip, manifest, signature and optional patch are written to the directory specified by `--output-dir` (the example uses `release\1.3.7`) and exclude the shared cloud token file. Only rotate the keypair with `python scripts\release_keys.py --rotate` when intentionally replacing the publisher key; this invalidates trust from already-installed builds unless users first install a build containing the new public key. The command updates the embedded public key and stores the private key with Windows DPAPI for the current account without displaying it. Before creating release artifacts, the packaging script checks that the latest published release's signed manifest is trusted by the key embedded in the current source, and refuses to package if continuity cannot be verified. If an old private key is unavailable, an intentional manual-install transition can be packaged only with `--manual-install-transition`; users on prior builds must manually install that release before in-app updates can work again. The release packaging script verifies the key matches the built-in public key, then writes `manifest.json`, `manifest.json.sig` and, with `--base`, a patch containing only changed files. Upload all four assets (full zip, manifest, signature and patch) to the GitHub release: installed apps verify the publisher's Ed25519 signature before updating in place, and roll back automatically if the new build fails its startup health check. Keep each released build folder as the base for the next patch. Build from the project virtual environment and test the executable without processing user photos before publishing. The `--add-data` and `--copy-metadata` options are required: without them the Pong logo and window icon are missing, and local Rembg fails with `No package metadata was found for pymatting`. The app icon and SVG favicon are in `src\white_background_batch\assets`. The segmentation model remains a first-run download and is cached per Windows user.

## Segmentation limits

Automatic segmentation is strongest when the item is clearly separated from its background. Thin cables, transparent parts, reflective metal, and objects touching the image edge can be missed or trimmed. Review the side-by-side preview before using the output. The app raises the opacity threshold for faint mask pixels to remove common cast shadows; it cannot distinguish every shadow from a genuinely translucent or very fine object detail.