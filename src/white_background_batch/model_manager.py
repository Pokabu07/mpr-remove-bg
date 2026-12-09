"""CLI tool for managing Runware model selection and preferences."""

import sys
from pathlib import Path

from .runware_models import get_all_models, get_model, get_model_names
from .user_preferences import (
    get_runware_model,
    set_runware_model,
    get_use_webhook,
    set_use_webhook,
)


def print_models():
    """Display all available models."""
    print("\n" + "=" * 70)
    print("AVAILABLE RUNWARE MODELS")
    print("=" * 70 + "\n")

    models = get_all_models()
    current = get_runware_model()

    for key, model in models.items():
        marker = " [SELECTED]" if key == current else ""
        print(f"  {model.name}{marker}")
        print(f"    Key: {key}")
        print(f"    Model ID: {model.model_id}")
        print(f"    Description: {model.description}")
        print(f"    Quality: {model.quality}/100")
        print(f"    Speed: {model.speed}/100")
        if model.is_mobile:
            print(f"    Type: Mobile/Lightweight")
        print()


def set_model(model_key: str):
    """Set the preferred model."""
    models = get_all_models()
    if model_key not in models:
        print(f"\nError: Unknown model '{model_key}'")
        print(f"   Available: {', '.join(models.keys())}\n")
        sys.exit(1)

    set_runware_model(model_key)
    model = models[model_key]
    print(f"\nOK: Model set to: {model.name}")
    print(f"  Quality: {model.quality}/100")
    print(f"  Speed: {model.speed}/100\n")


def show_current():
    """Show current model selection."""
    current_key = get_runware_model()
    model = get_model(current_key)

    print("\n" + "=" * 70)
    print("CURRENT MODEL CONFIGURATION")
    print("=" * 70 + "\n")
    print(f"  Model: {model.name}")
    print(f"  Key: {current_key}")
    print(f"  Model ID: {model.model_id}")
    print(f"  Quality: {model.quality}/100")
    print(f"  Speed: {model.speed}/100")
    print(f"  Mobile: {'Yes' if model.is_mobile else 'No'}\n")

    webhook_enabled = get_use_webhook()
    print(f"  Webhooks: {'Enabled' if webhook_enabled else 'Disabled'}\n")


def set_webhook(enabled: bool):
    """Set webhook preference."""
    set_use_webhook(enabled)
    status = "enabled" if enabled else "disabled"
    print(f"\nOK: Webhooks {status}\n")


def print_usage():
    """Print usage information."""
    print("\n" + "=" * 70)
    print("RUNWARE MODEL MANAGER")
    print("=" * 70)
    print("\nUsage:")
    print("  python -m white_background_batch.model_manager <command> [args]")
    print("\nCommands:")
    print("  list              Show all available models")
    print("  current           Show current model selection")
    print("  set <model_key>   Set preferred model")
    print("  webhook on|off    Enable/disable webhooks")
    print("  help              Show this help message")
    print("\nExamples:")
    print("  python -m white_background_batch.model_manager list")
    print("  python -m white_background_batch.model_manager set briefnet_mobile")
    print("  python -m white_background_batch.model_manager webhook off")
    print()


def main():
    """Main entry point."""
    if len(sys.argv) < 2:
        print_usage()
        return

    command = sys.argv[1].lower()

    if command == "list":
        print_models()
    elif command == "current":
        show_current()
    elif command == "set":
        if len(sys.argv) < 3:
            print("\nError: set command requires model key")
            print_usage()
            sys.exit(1)
        set_model(sys.argv[2])
    elif command == "webhook":
        if len(sys.argv) < 3:
            print("\nError: webhook command requires 'on' or 'off'")
            sys.exit(1)
        enabled = sys.argv[2].lower() in ("on", "true", "1", "yes")
        set_webhook(enabled)
    elif command in ("help", "-h", "--help"):
        print_usage()
    else:
        print(f"\nError: Unknown command: {command}\n")
        print_usage()
        sys.exit(1)


if __name__ == "__main__":
    main()
