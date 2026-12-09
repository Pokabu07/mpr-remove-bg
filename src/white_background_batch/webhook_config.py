"""
Webhook configuration for WhiteBackgroundBatch.

This module handles webhook URL configuration and usage.
"""

import os
from pathlib import Path
from typing import Optional


class WebhookConfig:
    """Manages webhook configuration."""
    
    # Default local webhook server
    DEFAULT_LOCAL_URL = "http://127.0.0.1:8000/webhook/runware"
    
    # Environment variable names
    WEBHOOK_URL_ENV = "WHITEBACKGROUNDBATCH_WEBHOOK_URL"
    USE_WEBHOOK_ENV = "WHITEBACKGROUNDBATCH_USE_WEBHOOK"
    
    def __init__(self):
        """Initialize webhook configuration."""
        self.webhook_url = os.environ.get(self.WEBHOOK_URL_ENV)
        self.use_webhook = os.environ.get(self.USE_WEBHOOK_ENV, "false").lower() == "true"
    
    @property
    def local_url(self) -> str:
        """Get local webhook URL."""
        return self.DEFAULT_LOCAL_URL
    
    @property
    def public_url(self) -> Optional[str]:
        """Get public webhook URL (from environment)."""
        return self.webhook_url
    
    @property
    def is_configured(self) -> bool:
        """Check if webhook is properly configured."""
        return bool(self.webhook_url) or self.use_webhook
    
    def get_active_url(self) -> Optional[str]:
        """Get the currently active webhook URL."""
        if self.webhook_url:
            return self.webhook_url
        elif self.use_webhook:
            return self.local_url
        return None
    
    @classmethod
    def set_webhook_url(cls, url: str) -> None:
        """Set webhook URL in environment."""
        os.environ[cls.WEBHOOK_URL_ENV] = url
    
    @classmethod
    def set_use_webhook(cls, enabled: bool) -> None:
        """Enable or disable webhook usage."""
        os.environ[cls.USE_WEBHOOK_ENV] = "true" if enabled else "false"
    
    @classmethod
    def save_config(cls, config_file: Optional[Path] = None) -> Path:
        """Save webhook configuration to file."""
        if config_file is None:
            config_dir = Path.home() / ".white_background_batch"
            config_dir.mkdir(parents=True, exist_ok=True)
            config_file = config_dir / "webhook_config.txt"
        
        webhook_url = os.environ.get(cls.WEBHOOK_URL_ENV, "")
        use_webhook = os.environ.get(cls.USE_WEBHOOK_ENV, "false")
        
        with open(config_file, "w") as f:
            f.write(f"# WhiteBackgroundBatch Webhook Configuration\n")
            f.write(f"# Generated at: {Path(config_file).parent}\n\n")
            f.write(f"WHITEBACKGROUNDBATCH_WEBHOOK_URL={webhook_url}\n")
            f.write(f"WHITEBACKGROUNDBATCH_USE_WEBHOOK={use_webhook}\n")
        
        return config_file
    
    @classmethod
    def load_config(cls, config_file: Optional[Path] = None) -> "WebhookConfig":
        """Load webhook configuration from file."""
        if config_file is None:
            config_file = Path.home() / ".white_background_batch" / "webhook_config.txt"
        
        if config_file.exists():
            with open(config_file, "r") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("#") or not line:
                        continue
                    if "=" in line:
                        key, value = line.split("=", 1)
                        os.environ[key] = value
        
        return cls()


# Global instance
_config = WebhookConfig()


def get_webhook_config() -> WebhookConfig:
    """Get the global webhook configuration."""
    return _config


def get_webhook_url() -> Optional[str]:
    """Get the active webhook URL."""
    return _config.get_active_url()
