# Deployment Guide - Title Analysis Tool

## Deploy to Render

### Option 1: One-Click Deploy (Recommended)

1. Push this folder to a GitHub repository
2. Go to [Render Dashboard](https://dashboard.render.com/)
3. Click **New** → **Web Service**
4. Connect your GitHub repo
5. Render will auto-detect the `render.yaml` configuration

### Option 2: Manual Setup

1. Go to [Render Dashboard](https://dashboard.render.com/)
2. Click **New** → **Web Service**
3. Connect your GitHub repo
4. Configure:
   - **Name:** `title-analysis-tool`
   - **Environment:** `Python 3`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `streamlit run app.py --server.port $PORT --server.address 0.0.0.0 --server.headless true`

### Environment Variables (Required)

Add these in Render Dashboard → Environment:

| Variable | Description |
|----------|-------------|
| `LANDINGAI_API_KEY` | Your Landing AI DPT-2 API key |
| `OPENAI_API_KEY` | Your OpenAI API key |

⚠️ **Important:** Never commit API keys to your repository!

---

## Local Development

### Run Locally

```bash
cd "RE_ Real Estate AI Tool"
pip install -r requirements.txt
streamlit run app.py
```

The app will open at `http://localhost:8501`

### Environment Setup

Create a `.env` file with your API keys:

```
LANDINGAI_API_KEY=your_key_here
OPENAI_API_KEY=your_key_here
```

---

## Render Configuration

### render.yaml

The `render.yaml` file configures:
- Python environment
- Build and start commands
- Environment variables (without values)

### .streamlit/config.toml

Streamlit configuration for:
- Server settings
- Dark theme matching the app
- Security settings

---

## Troubleshooting

### "Module not found" errors

Make sure all dependencies are in `requirements.txt`

### API errors

1. Check environment variables are set in Render
2. Verify API keys are valid
3. Check Render logs for details

### Timeout errors

Large PDFs may take several minutes. Render's starter plan has a 30-second timeout for initial response. Consider:
- Upgrading to a paid plan for longer timeouts
- Adding async processing for large files

---

## Cost Estimate

| Render Plan | Cost | Best For |
|-------------|------|----------|
| Free | $0/mo | Testing (spins down after inactivity) |
| Starter | $7/mo | Small team, always available |
| Standard | $25/mo | Production, better performance |

---

## Security Notes

1. API keys are stored as environment variables (not in code)
2. Uploaded files are processed in temporary directories
3. Files are deleted after the session ends
4. No data is permanently stored on the server

