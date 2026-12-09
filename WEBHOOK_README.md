# Runware Webhook Server

This webhook server receives background removal results from Runware's API.

## Setup

### 1. Install Dependencies

```bash
pip install fastapi uvicorn
```

Or install with the webhook extras:

```bash
pip install -e ".[webhook]"
```

### 2. Start the Webhook Server

```bash
python -m white_background_batch.webhook_server
```

By default, the server runs on `http://127.0.0.1:8000`

### 3. Use in Your Application

The webhook URL is: `http://127.0.0.1:8000/webhook/runware`

#### For Remote/Public Access

If you need to expose this webhook to Runware's servers (for external processing), you need to:

1. **Use ngrok** (for local testing):
   ```bash
   ngrok http 8000
   # This gives you a public URL like: https://abc123.ngrok.io
   ```

2. **Deploy to a server** (for production):
   - Use services like Render, Heroku, AWS, etc.
   - Set the webhook URL to your server's public address

3. **Update your environment variable**:
   ```bash
   export WEBHOOK_URL=https://your-public-domain.com/webhook/runware
   ```

## API Endpoints

### Receive Webhook

**POST** `/webhook/runware`

Receives Runware background removal results:

```json
{
  "taskUUID": "7c44822f-42af-41bf-bcd8-651593e4f5d9",
  "taskType": "removeBackground",
  "status": "SUCCEEDED",
  "imageURL": "https://cdn.runware.ai/image.jpg",
  "error": null,
  "errorCode": null
}
```

**Response**:
```json
{
  "status": "received",
  "taskUUID": "7c44822f-42af-41bf-bcd8-651593e4f5d9",
  "message": "Webhook received and processed successfully"
}
```

### Check Task Status

**GET** `/webhook/status/{task_uuid}`

Returns the stored webhook data for a specific task.

**Example**:
```bash
curl http://127.0.0.1:8000/webhook/status/7c44822f-42af-41bf-bcd8-651593e4f5d9
```

### Clean Up Task Data

**GET** `/webhook/cleanup/{task_uuid}`

Removes the stored webhook data for a task.

**Example**:
```bash
curl http://127.0.0.1:8000/webhook/cleanup/7c44822f-42af-41bf-bcd8-651593e4f5d9
```

### Health Check

**GET** `/health`

Returns server status.

## Data Storage

Webhook data is stored in: `~/.white_background_batch/webhook_data/`

Each task creates a JSON file: `{task_uuid}.json`

## Example Usage with Runware

```python
from white_background_batch.webhook_server import start_webhook_server
import threading

# Start webhook server in background
webhook_thread = threading.Thread(target=start_webhook_server, daemon=True)
webhook_thread.start()

# Now use webhook URL in your Runware requests
webhook_url = "http://127.0.0.1:8000/webhook/runware"

# For public access, use ngrok or your server URL instead
```

## Configuration

Modify `webhook_server.py` to change:
- `host`: Server listening address (default: `127.0.0.1`)
- `port`: Server listening port (default: `8000`)
- `WEBHOOK_DATA_DIR`: Where webhook data is stored

## Security Notes

- This basic server stores data in files for simplicity
- For production, consider:
  - Using a database instead of files
  - Adding authentication/API keys
  - Using HTTPS
  - Rate limiting
  - Input validation
