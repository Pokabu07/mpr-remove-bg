# Webhook Setup Complete ✅

## Your Webhook Server is Now Running

**Webhook URL**: `http://127.0.0.1:8000/webhook/runware`

**Process ID**: 4568

## Quick Start

### 1. Local Testing

The webhook server is running on your local machine at:
```
http://127.0.0.1:8000
```

### 2. For Remote/Cloud Access

To use this webhook with Runware's cloud servers, you need to expose it publicly:

#### Option A: Using ngrok (Free, Easy)
```bash
# Download ngrok from https://ngrok.com/download
ngrok http 8000

# This gives you a URL like:
# https://abc123-def456.ngrok.io/webhook/runware
```

#### Option B: Deploy to Cloud
- Render.com
- Heroku
- AWS Lambda
- DigitalOcean App Platform

Then set:
```bash
export WEBHOOK_URL=https://your-public-domain.com/webhook/runware
```

## Available Endpoints

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/webhook/runware` | POST | Receive Runware callback |
| `/webhook/status/{task_uuid}` | GET | Check task status |
| `/webhook/cleanup/{task_uuid}` | GET | Delete task data |
| `/health` | GET | Health check |

## Usage in Your Code

```python
from white_background_batch.worker import _runware_remove_bg_async
import asyncio

# Option 1: Synchronous (current default)
result = remove_to_cutout_runware(Path("image.jpg"))

# Option 2: Webhook-based (async)
webhook_url = "http://127.0.0.1:8000/webhook/runware"
# or use public URL: "https://your-domain.com/webhook/runware"

result = asyncio.run(_runware_remove_bg_async(
    Path("image.jpg"),
    use_webhook=True,
    webhook_url=webhook_url
))
```

## Configuration

Edit `webhook_server.py` to change:
- **Host**: `127.0.0.1` (localhost)
- **Port**: `8000` (default)
- **Storage**: `~/.white_background_batch/webhook_data/`

## Example Webhook Payload

Runware will POST this to your webhook:

```json
{
  "taskUUID": "7c44822f-42af-41bf-bcd8-651593e4f5d9",
  "taskType": "removeBackground",
  "status": "SUCCEEDED",
  "imageURL": "https://cdn.runware.ai/processed-image.png",
  "error": null,
  "errorCode": null
}
```

## Files Created

1. **`webhook_server.py`** - FastAPI webhook server
2. **`WEBHOOK_README.md`** - Detailed webhook documentation
3. **This file** - Setup summary

## Next Steps

1. ✅ Webhook server is running locally
2. Use ngrok or deploy to cloud for public access
3. Update your Runware requests with the webhook URL
4. Monitor webhook data in `~/.white_background_batch/webhook_data/`

## Troubleshooting

**Server won't start?**
- Check if port 8000 is available: `netstat -ano | findstr :8000`
- Kill any process on 8000: `taskkill /PID <PID> /F`

**Can't access webhook?**
- Verify process 4568 is running: `Get-Process -Id 4568`
- Check firewall settings
- For remote access, use ngrok or cloud deployment

**Need help?**
- See `WEBHOOK_README.md` for detailed documentation
- Check server logs at startup

---

**Setup Date**: 2026-11-21
**Server Process**: 4568
**Status**: ✅ Running
