#!/usr/bin/env python
"""Test app startup with error reporting."""
import sys
import traceback
import os

# Ensure we're using the right path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

try:
    print("[INFO] Starting application...")
    from white_background_batch.app import main
    print("[INFO] App module imported successfully")
    main()
except Exception as e:
    print(f"[ERROR] Application failed: {e}")
    traceback.print_exc()
    sys.exit(1)
