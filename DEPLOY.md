# Railway Deployment Guide

## One-time setup (5 minutes)

### Step 1 — Push to GitHub
```bash
git remote add origin https://github.com/YOUR_USERNAME/ai-debug-agent.git
git branch -M main
git push -u origin main
```

### Step 2 — Create Railway project
1. Go to https://railway.app and sign up with GitHub (free)
2. Click **New Project** → **Deploy from GitHub repo**
3. Select your `ai-debug-agent` repository
4. Railway auto-detects Python and starts building

### Step 3 — Add environment variable
1. Click your service → **Variables** tab
2. Click **New Variable**
3. Key: `ANTHROPIC_API_KEY`
4. Value: `sk-ant-your-actual-key`
5. Click **Add**
6. Railway auto-redeploys

### Step 4 — Verify deployment
Wait 2-3 minutes for build. Then:
```bash
curl https://YOUR-APP.up.railway.app/health
```
Expected response:
```json
{"status": "ok", "model": "claude-opus-4-6", "environment": "production", "version": "1.0.0", "active_sessions": 0}
```

### Step 5 — Test the API
```bash
curl -X POST https://YOUR-APP.up.railway.app/debug \
  -H "Content-Type: application/json" \
  -d '{"code": "def divide(a, b):\n    return a/b\n\nprint(divide(10, 0))", "language": "python", "auto_fix": true}'
```

## Free tier limits
| Resource | Limit | Our usage |
|---|---|---|
| Hours/month | 500 hrs | ~720 hrs needed = UPGRADE or sleep mode |
| RAM | 512 MB | Optimized to ~200MB |
| CPU | Shared | Fine for demo traffic |
| Bandwidth | 100 GB | More than enough |

> **Note**: Free tier sleeps after 30 min inactivity.
> First request after sleep takes ~5s to wake up. Normal for demos.

## Updating the deployment
```bash
git add . && git commit -m "update" && git push
```
Railway auto-deploys on every push to main.

## Environment variables reference
| Variable | Required | Default | Description |
|---|---|---|---|
| ANTHROPIC_API_KEY | YES | — | Your Anthropic API key |
| ENVIRONMENT | no | production | deployment environment |
| PORT | no | 8000 | set automatically by Railway |
| LOG_LEVEL | no | INFO | DEBUG for troubleshooting |
| CODE_EXECUTION_TIMEOUT | no | 8 | seconds per code run |
