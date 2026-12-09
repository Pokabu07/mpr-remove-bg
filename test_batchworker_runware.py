#!/usr/bin/env python
"""Test BatchWorker with Runware model directly."""
import sys
import os
import tempfile
from pathlib import Path
from PIL import Image

sys.path.insert(0, 'src')
os.chdir(Path(__file__).parent)

# Setup logging
from white_background_batch.app_log import setup_logging, log
setup_logging("1.0.0")

# Create test image
with tempfile.TemporaryDirectory() as tmpdir:
    tmpdir = Path(tmpdir)
    
    # Create test input image
    img = Image.new('RGB', (200, 200), (255, 255, 255))
    from PIL import ImageDraw
    draw = ImageDraw.Draw(img)
    draw.ellipse([50, 50, 150, 150], fill=(0, 0, 255))
    
    test_img = tmpdir / "test_input.jpg"
    img.save(test_img)
    print(f"[INFO] Test image created: {test_img}")
    
    # Create output directory
    output_dir = tmpdir / "output"
    output_dir.mkdir()
    cutout_dir = tmpdir / "cutout"
    cutout_dir.mkdir()
    
    # Test BatchWorker with Runware
    from white_background_batch.worker import BatchWorker
    from white_background_batch.processor import WHITE
    
    print("\n[TEST] Testing BatchWorker with BiRefNet General...")
    print(f"API Key set: {bool(os.environ.get('RUNWARE_API_KEY'))}")
    
    worker = BatchWorker(
        sources=[test_img],
        output_dir=output_dir,
        image_format="PNG",
        cutout_dir=cutout_dir,
        background_color=WHITE,
        auto_crop=False,
        jpeg_quality=95,
        use_cloud=False,
        model_key="briefnet_general",  # Runware model
    )
    
    # Signals to track progress
    class SignalTracker:
        def __init__(self):
            self.messages = []
        
        def on_state(self, msg):
            self.messages.append(f"[STATE] {msg}")
            print(f"[STATE] {msg}")
        
        def on_progress(self, current, total):
            print(f"[PROGRESS] {current}/{total}")
        
        def on_item_started(self, idx):
            print(f"[ITEM] Started index {idx}")
        
        def on_item_finished(self, idx, src, dst, err):
            if err:
                print(f"[ITEM] FAILED index {idx}: {err}")
                self.messages.append(f"[FAIL] {err}")
            else:
                print(f"[ITEM] SUCCESS index {idx}")
                self.messages.append(f"[SUCCESS] {dst}")
        
        def on_cost(self, cost):
            print(f"[COST] {cost}")
    
    tracker = SignalTracker()
    worker.state_changed.connect(tracker.on_state)
    worker.progress_changed.connect(tracker.on_progress)
    worker.item_started.connect(tracker.on_item_started)
    worker.item_finished.connect(tracker.on_item_finished)
    worker.cloud_cost.connect(tracker.on_cost)
    
    # Run worker
    print("\n[RUN] Starting batch processing...")
    try:
        worker.run()
        print("\n[DONE] Batch processing completed")
        
        # Check results
        output_files = list(output_dir.glob("*.png"))
        if output_files:
            print(f"\n[SUCCESS] {len(output_files)} output file(s) created:")
            for f in output_files:
                print(f"  - {f.name} ({f.stat().st_size} bytes)")
        else:
            print(f"\n[FAIL] No output files created")
            print(f"Output dir contents: {list(output_dir.glob('*'))}")
        
        print(f"\n[MESSAGES] Worker messages:")
        for msg in tracker.messages:
            print(f"  {msg}")
            
    except Exception as e:
        print(f"\n[ERROR] {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
