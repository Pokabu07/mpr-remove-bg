# Project Instructions

- This is a Windows desktop application written in Python with PySide6.
- Keep segmentation and image processing local by default. The optional, opt-in Cloud (Modal) mode (off at every start, blocked on PCs with about 16 GB RAM or more) is the only path that uploads photos, by the owner's explicit choice.
- Preserve the 100-photo batch limit and never overwrite input images.
- Export RGB images with an exact `#FFFFFF` background and suppress low-opacity shadow pixels without discarding solid foreground.
- Keep background removal injectable in tests so tests do not download or run the model.
- Run `python -m pytest` after changes to processing behavior.

## Setup Checklist

- [x] Requirements clarified: Windows desktop, batch size 100, retain visible item details, white background without shadows.
- [x] Python package scaffold created and customized for the desktop workflow.
- [x] Required Python and Python Environments VS Code extensions installed.
- [x] Run tests and package checks after Python 3.11+ is available; all 11 tests pass and the onedir Windows executable builds successfully.
- [x] Build and launch the responsive onedir app at `WhiteBackgroundBatch_App\WhiteBackgroundBatch_App.exe`.
- [x] README documents installation, first-run model download, usage, testing, and packaging.
- [ ] Launch the app only after the user confirms.