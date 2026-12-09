# ngrok Authentication Issue - Troubleshooting Guide

## Problem
When attempting to start ngrok with your new token:
```
ngrok_pat_l9JCrDiTm6yQ8bvaSAOrvG9RQFYZIndPCfttCEWZW0X
```

You get this error:
```
ERROR: authentication failed: The credential 'pat_3MPfaO65aaiwQifiFIyqVC9VjER' does not have the 'tunnel:start' scope required to start a tunnel session.
ERR_NGROK_15014
```

## Root Cause
The old token (`pat_3MPfaO65aaiwQifiFIyqVC9VjER`) is being used instead of your new token. This suggests:

1. **Token Mismatch**: The ngrok binary is reading a cached or hardcoded credential
2. **Account Issue**: Your new token may be from a different ngrok account
3. **Scope Problem**: The old token doesn't have `tunnel:start` permission

## Solutions (Try in Order)

### Solution 1: Verify Your Token is Valid ✓
Your token is correctly configured in:
```
C:\Users\Gebruiker\AppData\Local\ngrok\ngrok.yml
```

Verify it's there:
```powershell
Get-Content "$env:LOCALAPPDATA\ngrok\ngrok.yml"
```

Expected output:
```yaml
version: "3"
agent:
    authtoken: ngrok_pat_l9JCrDiTm6yQ8bvaSAOrvG9RQFYZIndPCfttCEWZW0X
```

### Solution 2: Download Fresh ngrok Binary
The current ngrok.exe at `C:\Users\Gebruiker\ngrok\ngrok.exe` might be corrupted or caching credentials.

```powershell
# 1. Download fresh ngrok (Windows)
curl -O https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3.3.5-windows-amd64.zip

# 2. Extract to a new location
Expand-Archive ngrok-v3.3.5-windows-amd64.zip -DestinationPath C:\Users\Gebruiker\ngrok_fresh

# 3. Configure it
& "C:\Users\Gebruiker\ngrok_fresh\ngrok.exe" config add-authtoken "ngrok_pat_l9JCrDiTm6yQ8bvaSAOrvG9RQFYZIndPCfttCEWZW0X"

# 4. Test it
& "C:\Users\Gebruiker\ngrok_fresh\ngrok.exe" http 8000
```

### Solution 3: Check if Token is From Correct Account
1. Log in to https://dashboard.ngrok.com with your account
2. Go to "Your Authtoken" at https://dashboard.ngrok.com/get-started/your-authtoken
3. Verify the token matches: `ngrok_pat_l9JCrDiTm6yQ8bvaSAOrvG9RQFYZIndPCfttCEWZW0X`
4. If it doesn't match, copy the correct token from the dashboard

### Solution 4: Use ngrok Cloud Edge (Alternative)
If your ngrok account has IP restrictions, you might need to whitelist your IP or use ngrok Cloud Edge tunnels instead.

### Solution 5: Alternative - Use Local Webhook Only
If ngrok continues to fail, you can still use the application with **local webhooks only**:

```powershell
# Set local webhook URL (no ngrok needed)
[Environment]::SetEnvironmentVariable("WHITEBACKGROUNDBATCH_WEBHOOK_URL", "http://127.0.0.1:8000/webhook/runware", "Process")

# Application will use local webhook server
python -m white_background_batch.main
```

**Limitations of local-only mode:**
- Webhook only works from the same machine
- Cannot receive callbacks from cloud services (like Runware API if running externally)
- Perfect for testing and local development

## Recommended Next Steps

1. **Fresh Install** (Recommended):
   ```powershell
   # Remove old ngrok
   Remove-Item -Path "C:\Users\Gebruiker\ngrok" -Recurse -Force
   
   # Download from https://ngrok.com/download
   # Extract to C:\Users\Gebruiker\ngrok
   
   # Configure with your token
   & "C:\Users\Gebruiker\ngrok\ngrok.exe" config add-authtoken "ngrok_pat_l9JCrDiTm6yQ8bvaSAOrvG9RQFYZIndPCfttCEWZW0X"
   
   # Start tunnel
   & "C:\Users\Gebruiker\ngrok\ngrok.exe" http 8000
   ```

2. **Verify Token in Dashboard**: https://dashboard.ngrok.com/get-started/your-authtoken

3. **For Now**: The application can run with local webhooks (see Solution 5)

## Status

- ✓ Webhook server running on `http://127.0.0.1:8000`
- ✓ Application configured for webhooks
- ✓ Local webhook mode ready to use
- ⏳ ngrok public tunnel: **Needs fresh binary or token verification**

## Support
If the issue persists:
1. Check ngrok status at https://status.ngrok.com/
2. Review ngrok documentation: https://ngrok.com/docs
3. Try the ngrok community forum or GitHub issues
