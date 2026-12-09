import json
import logging
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel
import uvicorn

log = logging.getLogger(__name__)

app = FastAPI(title="WhiteBackgroundBatch Webhook Server")

WEBHOOK_DATA_DIR = Path.home() / ".white_background_batch" / "webhook_data"
WEBHOOK_DATA_DIR.mkdir(parents=True, exist_ok=True)


class RunwareWebhookPayload(BaseModel):
    taskUUID: str
    taskType: str
    status: str
    imageURL: Optional[str] = None
    error: Optional[str] = None
    errorCode: Optional[str] = None


@app.post("/webhook/runware")
async def runware_webhook(payload: Request):
    """
    Webhook endpoint to receive Runware background removal results.
    
    Expects:
    {
        "taskUUID": "uuid-string",
        "taskType": "removeBackground",
        "status": "SUCCEEDED" or "FAILED",
        "imageURL": "url-to-processed-image",
        "error": "error message if failed"
    }
    """
    try:
        data = await payload.json()
        log.info(f"Received webhook for task {data.get('taskUUID')}: {data.get('status')}")
        
        task_uuid = data.get("taskUUID")
        if not task_uuid:
            raise HTTPException(status_code=400, detail="Missing taskUUID")
        
        # Save webhook data to file for retrieval
        webhook_file = WEBHOOK_DATA_DIR / f"{task_uuid}.json"
        with open(webhook_file, "w") as f:
            json.dump(data, f, indent=2)
        
        log.info(f"Webhook data saved to {webhook_file}")
        
        return {
            "status": "received",
            "taskUUID": task_uuid,
            "message": "Webhook received and processed successfully"
        }
    
    except json.JSONDecodeError:
        log.error("Invalid JSON in webhook request")
        raise HTTPException(status_code=400, detail="Invalid JSON")
    except Exception as e:
        log.error(f"Webhook processing error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/webhook/status/{task_uuid}")
async def get_webhook_status(task_uuid: str):
    """
    Check the status of a webhook callback by task UUID.
    """
    webhook_file = WEBHOOK_DATA_DIR / f"{task_uuid}.json"
    
    if not webhook_file.exists():
        raise HTTPException(status_code=404, detail="Task not found")
    
    with open(webhook_file, "r") as f:
        data = json.load(f)
    
    return data


@app.get("/webhook/cleanup/{task_uuid}")
async def cleanup_webhook_data(task_uuid: str):
    """
    Remove webhook data for a task after processing.
    """
    webhook_file = WEBHOOK_DATA_DIR / f"{task_uuid}.json"
    
    if webhook_file.exists():
        webhook_file.unlink()
        return {"status": "cleaned", "message": f"Deleted data for task {task_uuid}"}
    
    raise HTTPException(status_code=404, detail="Task data not found")


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "service": "WhiteBackgroundBatch Webhook Server"}


def start_webhook_server(host: str = "127.0.0.1", port: int = 8000):
    """Start the webhook server."""
    log.info(f"Starting webhook server on {host}:{port}")
    log.info(f"Webhook URL: http://{host}:{port}/webhook/runware")
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    )
    start_webhook_server()
