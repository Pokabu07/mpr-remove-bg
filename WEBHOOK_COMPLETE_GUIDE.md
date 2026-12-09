# Complete Webhook Setup Guide

## ✅ Completed Steps

### 1. ✅ ngrok Downloaded & Installed
- **Location**: `C:\Users\Gebruiker\ngrok\ngrok.exe`
- **Status**: Ready to use
- **Next**: Authenticate with your account

### 2. ✅ Runware API Calls Updated
- **File**: `src/white_background_batch/worker.py`
- **Changes**:
  - Added automatic webhook URL detection
  - Webhook is used if configured
  - Falls back to sync mode if not configured
  - No code changes needed in your app

### 3. ✅ Webhook Data Monitoring
- **Monitor Script**: `src/white_background_batch/webhook_monitor.py`
- **Data Directory**: `~/.white_background_batch/webhook_data/`
- **Automation**: Built-in monitoring tools

---

## 🚀 Quick Start: 5 Minutes to Production

### Step 1: Create ngrok Account (2 min)
```
1. Go to: https://dashboard.ngrok.com/signup
2. Sign up (email or GitHub)
3. Verify your email
```

### Step 2: Get Your Auth Token (1 min)
```
1. Go to: https://dashboard.ngrok.com/get-started/your-authtoken
2. Copy your authtoken (looks like: X_xxx...xxx)
```

### Step 3: Configure ngrok
Run this command (replace YOUR_TOKEN):
```bash
C:\Users\Gebruiker\ngrok\ngrok.exe config add-authtoken YOUR_TOKEN
```

### Step 4: Start the Tunnel
```bash
C:\Users\Gebruiker\ngrok\ngrok.exe http 8000
```

You'll see:
```
Forwarding    https://abc123def456.ngrok.io -> http://127.0.0.1:8000
```

### Step 5: Set Environment Variable
```bash
# Windows PowerShell
$env:WHITEBACKGROUNDBATCH_WEBHOOK_URL="https://abc123def456.ngrok.io/webhook/runware"

# Windows Command Prompt
set WHITEBACKGROUNDBATCH_WEBHOOK_URL=https://abc123def456.ngrok.io/webhook/runware
```

### Step 6: Verify It's Working
```bash
# Check if webhook is detected
python -c "from white_background_batch.webhook_config import get_webhook_url; print(f'Webhook URL: {get_webhook_url()}')"

# Monitor webhook data
python -m white_background_batch.webhook_monitor list
```

---

## 📡 New Features

### Automatic Webhook Configuration
Your code automatically uses webhooks if configured:

```python
# This automatically uses the webhook URL if set
from white_background_batch.worker import remove_to_cutout_runware

result = remove_to_cutout_runware(Path("image.jpg"))
# ✅ Uses webhook if WHITEBACKGROUNDBATCH_WEBHOOK_URL is set
# ✅ Falls back to sync if not set
```

### Configuration Methods

#### Method 1: Environment Variable (Recommended)
```bash
# Windows
set WHITEBACKGROUNDBATCH_WEBHOOK_URL=https://your-url.ngrok.io/webhook/runware

# Linux/Mac
export WHITEBACKGROUNDBATCH_WEBHOOK_URL=https://your-url.ngrok.io/webhook/runware
```

#### Method 2: Configuration File
```python
from white_background_batch.webhook_config import WebhookConfig

WebhookConfig.set_webhook_url("https://your-url.ngrok.io/webhook/runware")
WebhookConfig.set_use_webhook(True)
WebhookConfig.save_config()
```

#### Method 3: In Code
```python
import os
os.environ["WHITEBACKGROUNDBATCH_WEBHOOK_URL"] = "https://your-url.ngrok.io/webhook/runware"
```

### Monitor Webhook Data

```bash
# List all received webhooks
python -m white_background_batch.webhook_monitor list

# Show details for a specific task
python -m white_background_batch.webhook_monitor show 7c44822f-42af-41bf-bcd8-651593e4f5d9

# Clean up old data (older than 7 days)
python -m white_background_batch.webhook_monitor cleanup 7
```

---

## 🌐 Public Webhook URLs

### Local Testing (No Public Access)
- **URL**: `http://127.0.0.1:8000/webhook/runware`
- **Use Case**: Testing locally, your computer only
- **Requires**: Local Runware integration

### ngrok (Free, Easy)
- **URL**: `https://abc123.ngrok.io/webhook/runware`
- **Use Case**: Testing with Runware cloud servers
- **Requires**: Free ngrok account
- **Limitation**: URL changes on restart (get ngrok Pro for permanent URL)

### Production (Permanent)
- **Services**: Render, Heroku, AWS, DigitalOcean, etc.
- **Use Case**: 24/7 production webhook server
- **Limitation**: Requires some setup
- **Benefit**: Permanent URL, no restarts needed

---

## 📊 Webhook Data Structure

Data received from Runware is stored as JSON:

```json
{
  "taskUUID": "7c44822f-42af-41bf-bcd8-651593e4f5d9",
  "taskType": "removeBackground",
  "status": "SUCCEEDED",
  "imageURL": "https://cdn.runware.ai/processed-image.png",
  "error": null,
  "errorCode": null,
  "timestamp": "2026-11-21T11:20:00Z"
}
```

**Files Location**: `~/.white_background_batch/webhook_data/{taskUUID}.json`

---

## 🛠️ Troubleshooting

### ngrok Not Starting?
```bash
# Check if authenticated
C:\Users\Gebruiker\ngrok\ngrok.exe authtoken YOUR_TOKEN

# Start tunnel
C:\Users\Gebruiker\ngrok\ngrok.exe http 8000
```

### Webhook Not Receiving Data?
1. Verify ngrok URL is correct
2. Check webhook server is running (port 8000)
3. Verify firewall isn't blocking
4. Check logs: `python -m white_background_batch.webhook_monitor list`

### "Webhook URL Not Configured"?
```bash
# Set the environment variable
set WHITEBACKGROUNDBATCH_WEBHOOK_URL=https://your-url.ngrok.io/webhook/runware

# Verify it's set
echo %WHITEBACKGROUNDBATCH_WEBHOOK_URL%
```

### Need to Update ngrok URL?
```bash
# Stop ngrok (Ctrl+C), then restart
C:\Users\Gebruiker\ngrok\ngrok.exe http 8000

# Update environment variable with new URL
set WHITEBACKGROUNDBATCH_WEBHOOK_URL=<new-ngrok-url>/webhook/runware
```

---

## 📚 Additional Resources

- **ngrok Docs**: https://ngrok.com/docs
- **Runware API**: https://runware.ai/docs
- **WebhookREADME**: See `WEBHOOK_README.md`
- **Webhook Server Code**: See `src/white_background_batch/webhook_server.py`

---

## 🔐 Security Notes

For production use:
1. ✅ Use HTTPS (all cloud providers support this)
2. ✅ Add authentication/API key to webhook endpoint
3. ✅ Validate webhook signatures from Runware
4. ✅ Use permanent webhooks, not ngrok
5. ✅ Monitor and log all webhook requests

---

## 📋 Checklist

- [ ] ngrok account created
- [ ] Auth token obtained from dashboard
- [ ] `ngrok config add-authtoken` command run
- [ ] `ngrok http 8000` running in separate window
- [ ] Environment variable set
- [ ] Webhook URL verified with health check
- [ ] Runware API calls updated
- [ ] Webhook data being received
- [ ] Monitoring script working

---

## 💡 Tips

1. **Keep ngrok running** while testing
2. **Copy the new URL** each time ngrok restarts (unless using ngrok Pro)
3. **Use `.env` file** to manage environment variables
4. **Monitor logs** to debug webhook issues
5. **Test locally first** before deploying to production

---

**Setup Completed**: 2026-11-21
**Files Created**:
- `webhook_server.py` - FastAPI webhook server
- `webhook_config.py` - Configuration management
- `webhook_monitor.py` - Monitoring tool
- `ngrok_helper.py` - ngrok setup helper
- `WEBHOOK_SETUP.md` - This guide
