#!/usr/bin/env python
"""Launch app with debug output."""
import sys
import os
from pathlib import Path

sys.path.insert(0, 'src')
os.chdir(Path(__file__).parent)

# Set API key
os.environ['RUNWARE_API_KEY'] = "KePc2betqVgTkwDvTNSRy53nQdESoCFE"

# Setup logging to console
from white_background_batch.app_log import setup_logging, log
setup_logging("1.0.0")

print("[DEBUG] Starting app with logging enabled...")
print(f"[DEBUG] RUNWARE_API_KEY set: {bool(os.environ.get('RUNWARE_API_KEY'))}")

# Start app
from white_background_batch.app import main
try:
    main()
except Exception as e:
    print(f"[ERROR] App crashed: {type(e).__name__}: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)
