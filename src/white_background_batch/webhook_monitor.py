"""
Webhook data monitoring tool for WhiteBackgroundBatch.

Monitor webhook data received from Runware background removal tasks.
"""

import json
import sys
from pathlib import Path
from datetime import datetime
from typing import Optional


WEBHOOK_DATA_DIR = Path.home() / ".white_background_batch" / "webhook_data"


def format_timestamp(iso_string: Optional[str]) -> str:
    """Format ISO timestamp for display."""
    if not iso_string:
        return "N/A"
    try:
        dt = datetime.fromisoformat(iso_string.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except:
        return iso_string


def list_webhook_data() -> None:
    """List all webhook data files."""
    if not WEBHOOK_DATA_DIR.exists():
        print("❌ No webhook data directory found.")
        print(f"   Expected: {WEBHOOK_DATA_DIR}")
        return
    
    files = list(WEBHOOK_DATA_DIR.glob("*.json"))
    
    if not files:
        print("📭 No webhook data received yet.")
        print(f"   Waiting for Runware callbacks at: http://127.0.0.1:8000/webhook/runware")
        return
    
    print(f"\\n📊 Webhook Data Summary")
    print(f"{'='*70}")
    print(f"Found {len(files)} webhook callback(s)")
    print(f"{'='*70}\\n")
    
    for file in sorted(files, reverse=True):
        try:
            with open(file, "r") as f:
                data = json.load(f)
            
            task_uuid = data.get("taskUUID", "Unknown")
            status = data.get("status", "Unknown")
            task_type = data.get("taskType", "Unknown")
            error = data.get("error")
            timestamp = data.get("timestamp")
            
            status_icon = "✅" if status == "SUCCEEDED" else "❌" if status == "FAILED" else "⏳"
            
            print(f"{status_icon} {task_uuid}")
            print(f"   Status: {status}")
            print(f"   Type: {task_type}")
            print(f"   Time: {format_timestamp(timestamp)}")
            if error:
                print(f"   Error: {error}")
            print()
        
        except json.JSONDecodeError:
            print(f"⚠️  Error reading {file.name}")


def show_webhook_details(task_uuid: str) -> None:
    """Show detailed webhook data for a specific task."""
    file = WEBHOOK_DATA_DIR / f"{task_uuid}.json"
    
    if not file.exists():
        print(f"❌ No data found for task: {task_uuid}")
        return
    
    with open(file, "r") as f:
        data = json.load(f)
    
    print(f"\\n📋 Webhook Data - {task_uuid}")
    print(f"{'='*70}")
    print(json.dumps(data, indent=2))
    print(f"{'='*70}\\n")


def cleanup_old_data(days: int = 7) -> None:
    """Remove webhook data older than specified days."""
    if not WEBHOOK_DATA_DIR.exists():
        print("No webhook data directory found.")
        return
    
    from datetime import timedelta
    
    cutoff = datetime.now() - timedelta(days=days)
    removed = 0
    
    for file in WEBHOOK_DATA_DIR.glob("*.json"):
        try:
            mtime = datetime.fromtimestamp(file.stat().st_mtime)
            if mtime < cutoff:
                file.unlink()
                removed += 1
        except:
            pass
    
    print(f"🗑️  Removed {removed} webhook data file(s) older than {days} days")


def main():
    """Main entry point."""
    if len(sys.argv) < 2:
        print("\\nWhiteBackgroundBatch - Webhook Data Monitor\\n")
        print("Usage:")
        print("  python -m white_background_batch.webhook_monitor list    # List all webhook data")
        print("  python -m white_background_batch.webhook_monitor show <UUID>  # Show details")
        print("  python -m white_background_batch.webhook_monitor cleanup [days]  # Clean old data")
        print("\\nExample:")
        print("  python -m white_background_batch.webhook_monitor list")
        print("  python -m white_background_batch.webhook_monitor show 7c44822f-42af-41bf-bcd8-651593e4f5d9")
        print("  python -m white_background_batch.webhook_monitor cleanup 7")
        return
    
    command = sys.argv[1].lower()
    
    if command == "list":
        list_webhook_data()
    elif command == "show" and len(sys.argv) > 2:
        show_webhook_details(sys.argv[2])
    elif command == "cleanup":
        days = int(sys.argv[2]) if len(sys.argv) > 2 else 7
        cleanup_old_data(days)
    else:
        print(f"❌ Unknown command: {command}")


if __name__ == "__main__":
    main()
