"""
Quick test script to verify webhook setup.

This script tests all components of the webhook system.
"""

import sys
import json
from pathlib import Path


def test_webhook_server():
    """Test if webhook server is running."""
    print("[TEST] Testing Webhook Server...")
    try:
        from urllib.request import urlopen
        response = urlopen("http://127.0.0.1:8000/health", timeout=2)
        data = json.loads(response.read())
        print(f"   OK Server is running: {data.get('status')}")
        return True
    except Exception as e:
        print(f"   FAIL Server not responding: {e}")
        print("      Start the webhook server: python -m white_background_batch.webhook_server")
        return False


def test_webhook_config():
    """Test webhook configuration."""
    print("\n[TEST] Testing Webhook Configuration...")
    try:
        from white_background_batch.webhook_config import get_webhook_url, WebhookConfig
        
        config = WebhookConfig()
        url = get_webhook_url()
        
        if url:
            print(f"   OK Webhook URL configured: {url}")
            return True
        else:
            print(f"   INFO No webhook URL configured")
            print(f"      Local URL available: {config.local_url}")
            print(f"      Set WHITEBACKGROUNDBATCH_WEBHOOK_URL to enable")
            return False
    except Exception as e:
        print(f"   FAIL Configuration error: {e}")
        return False


def test_webhook_monitoring():
    """Test webhook monitoring tool."""
    print("\n[TEST] Testing Webhook Monitoring...")
    try:
        webhook_dir = Path.home() / ".white_background_batch" / "webhook_data"
        
        if webhook_dir.exists():
            files = list(webhook_dir.glob("*.json"))
            if files:
                print(f"   OK Found {len(files)} webhook data file(s)")
                return True
            else:
                print(f"   WAIT No webhook data yet (waiting for callbacks)")
                return True
        else:
            print(f"   INFO Webhook directory doesn't exist yet")
            print(f"      It will be created when first webhook is received")
            return True
    except Exception as e:
        print(f"   WARN Monitoring check failed: {e}")
        return False


def test_imports():
    """Test if all required modules can be imported."""
    print("\n[TEST] Testing Module Imports...")
    
    modules = [
        ("fastapi", "FastAPI"),
        ("uvicorn", "Uvicorn"),
        ("runware", "Runware"),
        ("white_background_batch.webhook_server", "Webhook Server"),
        ("white_background_batch.webhook_config", "Webhook Config"),
        ("white_background_batch.webhook_monitor", "Webhook Monitor"),
    ]
    
    all_ok = True
    for module_name, display_name in modules:
        try:
            __import__(module_name)
            print(f"   OK {display_name}")
        except ImportError as e:
            print(f"   FAIL {display_name}: {e}")
            all_ok = False
    
    return all_ok


def main():
    """Run all tests."""
    print("\n" + "="*70)
    print("WhiteBackgroundBatch - Webhook System Tests")
    print("="*70 + "\n")
    
    results = {
        "imports": test_imports(),
        "config": test_webhook_config(),
        "server": test_webhook_server(),
        "monitoring": test_webhook_monitoring(),
    }
    
    print("\n" + "="*70)
    print("Test Summary")
    print("="*70)
    
    for test_name, passed in results.items():
        status = "PASS" if passed else "FAIL"
        print(f"{status}: {test_name.title()}")
    
    all_passed = all(results.values())
    
    print("\n" + "="*70)
    if all_passed:
        print("OK All tests passed! Webhook system is ready to use.")
        print("\nNext steps:")
        print("1. Get ngrok auth token: https://dashboard.ngrok.com/get-started/your-authtoken")
        print("2. Configure ngrok: ngrok config add-authtoken YOUR_TOKEN")
        print("3. Start tunnel: ngrok http 8000")
        print("4. Set environment: set WHITEBACKGROUNDBATCH_WEBHOOK_URL=https://your-url.ngrok.io/webhook/runware")
        print("5. Monitor data: python -m white_background_batch.webhook_monitor list")
    else:
        print("WARN Some tests failed. See above for details.")
        print("\nCommon fixes:")
        print("* Start webhook server: python -m white_background_batch.webhook_server")
        print("* Install dependencies: pip install fastapi uvicorn runware")
        print("* Check Python path: python --version")
    print("="*70 + "\n")
    
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
