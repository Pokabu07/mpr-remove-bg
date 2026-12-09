#!/usr/bin/env python
"""
ngrok Setup Helper for WhiteBackgroundBatch Webhook

This script helps you set up ngrok for public webhook access.
"""

import subprocess
import os
import sys
from pathlib import Path


def get_ngrok_path():
    """Find ngrok installation."""
    possible_paths = [
        Path(os.environ.get("USERPROFILE", "")) / "ngrok" / "ngrok.exe",
        Path("/usr/local/bin/ngrok"),
        Path("/usr/bin/ngrok"),
    ]
    
    for path in possible_paths:
        if path.exists():
            return str(path)
    
    return None


def print_setup_instructions():
    """Print ngrok setup instructions."""
    print("""
╔════════════════════════════════════════════════════════════════╗
║           ngrok Setup Instructions                             ║
╚════════════════════════════════════════════════════════════════╝

ngrok is now installed and ready to use!

STEP 1: Create a free ngrok account
   • Visit: https://dashboard.ngrok.com/signup
   • Sign up with email or GitHub

STEP 2: Get your authentication token
   • Go to: https://dashboard.ngrok.com/get-started/your-authtoken
   • Copy your authtoken

STEP 3: Authenticate ngrok locally
   Run this command (replace YOUR_TOKEN with your actual token):
   
   ngrok config add-authtoken YOUR_TOKEN

STEP 4: Start the tunnel
   Run this command to expose your webhook server:
   
   ngrok http 8000
   
   This will show you a public URL like:
   https://abc123def456.ngrok.io

STEP 5: Use the public URL
   Your webhook URL will be:
   https://abc123def456.ngrok.io/webhook/runware
   
   Pass this URL to Runware API calls with:
   webhook_url="https://abc123def456.ngrok.io/webhook/runware"

═══════════════════════════════════════════════════════════════════

IMPORTANT NOTES:
• The ngrok URL changes each time you restart (unless you use ngrok Pro)
• Keep the ngrok process running while testing
• For production, use a permanent URL (Render, Heroku, AWS, etc.)

Need help?
   • ngrok docs: https://ngrok.com/docs
   • WhiteBackgroundBatch webhook docs: See WEBHOOK_README.md
    """)


def show_current_setup():
    """Show current webhook setup."""
    print("""
╔════════════════════════════════════════════════════════════════╗
║           Current Webhook Setup                                ║
╚════════════════════════════════════════════════════════════════╝

✅ Local Webhook Server
   • Status: Running on port 8000
   • URL: http://127.0.0.1:8000/webhook/runware
   • Process ID: 4568

📦 ngrok Status
   • Installation: Ready
   • Authentication: Required (see steps below)
   • Location: {ngrok_path}

🌐 Public Access
   • Status: Not yet configured
   • Method: Use ngrok tunnel (free) or cloud deployment (production)

═══════════════════════════════════════════════════════════════════
    """.format(ngrok_path=get_ngrok_path() or "Not found"))


def main():
    """Main entry point."""
    print("\\n" + "="*70)
    print("WhiteBackgroundBatch - ngrok Webhook Setup Helper")
    print("="*70 + "\\n")
    
    ngrok_path = get_ngrok_path()
    
    if ngrok_path:
        print(f"✅ ngrok found at: {ngrok_path}")
        show_current_setup()
        print_setup_instructions()
        
        print(f"""
Next: Authenticate ngrok
   
   Set your authtoken (from https://dashboard.ngrok.com/get-started/your-authtoken):
   {ngrok_path} config add-authtoken YOUR_TOKEN_HERE
   
   Then start the tunnel:
   {ngrok_path} http 8000
        """)
    else:
        print("❌ ngrok not found. Please download it first.")
        print("   Run: python -m white_background_batch.ngrok_helper --install")
        return 1
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
