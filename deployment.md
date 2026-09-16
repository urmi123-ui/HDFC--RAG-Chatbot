# Deployment Guide: Deploying HDFC RAG Chatbot on Render

This guide provides a step-by-step walkthrough to deploy the **HDFC RAG Chatbot** (FastAPI backend + interactive Web UI + ChromaDB vector database) as a **single Web Service** on [Render's Free Tier](https://render.com).

---

## 🏗️ Architecture Overview on Render

When deployed:
* **Single Service**: A single Python Web Service hosts both the **FastAPI REST API** and serves the **Web UI** at the root path (`/`).
* **Vector Index**: Automatically built during the Render build phase via `python ingestion/run.py`.
* **LLM Engine**: Calls Groq API (`llama-3.3-70b-versatile`) for low-latency response generation.

```
┌───────────────────────────────────────────────────────────┐
│                 Render Free Web Service                  │
│                                                           │
│  [ Web Browser ] ───► https://<your-app>.onrender.com     │
│                             │                             │
│                             ▼                             │
│                   FastAPI (app/main.py)                   │
│                    ├── GET  /           ──► ui/index.html │
│                    └── POST /api/chat   ──► RAG Pipeline  │
│                                                   │       │
│                                  ┌────────────────┴───┐   │
│                                  ▼                    ▼   │
│                             ChromaDB              Groq API│
│                           (data/index/)                   │
└───────────────────────────────────────────────────────────┘
```

---

## 📋 Prerequisites

1. A **GitHub account** with this repository pushed to your remote repo.
2. A **Render account** ([render.com](https://render.com)).
3. Your **Groq API Key** (from [console.groq.com](https://console.groq.com/keys)).

---

## 🚀 Step-by-Step Deployment Instructions

### Step 1: Push Your Code to GitHub
Ensure all your latest project files are committed and pushed to your GitHub repository:
```bash
git add .
git commit -m "Prepare repository for Render deployment"
git push origin main
```

---

### Step 2: Create a New Web Service on Render

1. Log into your [Render Dashboard](https://dashboard.render.com).
2. Click the **"New +"** button at the top right and select **"Web Service"**.
3. Choose **"Build and deploy from a Git repository"** and click **Next**.
4. Connect your GitHub account (if not already connected) and select your repository (`HDFC--RAG-Chatbot` or your repo name).

---

### Step 3: Configure the Web Service Settings

Fill in the following fields on the configuration screen:

| Setting | Value |
| :--- | :--- |
| **Name** | `hdfc-rag-chatbot` *(or any unique name you prefer)* |
| **Region** | Choose the closest region (e.g., *Singapore*, *Frankfurt*, *Oregon*) |
| **Branch** | `main` |
| **Root Directory** | *(Leave empty - defaults to root)* |
| **Runtime** | `Python 3` |
| **Build Command** | `pip install -r requirements.txt && python ingestion/run.py` |
| **Start Command** | `uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| **Instance Type** | **Free** ($0 / month) |

> [!IMPORTANT]
> **Why `python ingestion/run.py` in the Build Command?**
> The `data/` directory is excluded by `.gitignore`. Running `python ingestion/run.py` during the build step ensures the 12 scheme pages are scraped, chunked, and embedded into ChromaDB before the server boots up.

---

### Step 4: Set Environment Variables

Scroll down to the **Environment Variables** section on Render and add the required secrets:

| Key | Value | Description |
| :--- | :--- | :--- |
| `GROQ_API_KEY` | `gsk_...` | Your Groq API Key for LLM completions |
| `PYTHON_VERSION` | `3.11.9` | *(Optional, recommended)* Ensures stable Python runtime |

---

### Step 5: Deploy & Verify

1. Click **"Create Web Service"** (or **"Deploy Web Service"**).
2. Render will start the build log:
   - Installing dependencies (`fastapi`, `chromadb`, `sentence-transformers`, `groq`, etc.)
   - Running the ingestion pipeline (`[1/4] Fetching HTML`, `[2/4] Parsing`, `[3/4] Chunking`, `[4/4] Indexing`)
   - Starting the server (`Uvicorn running on http://0.0.0.0:...`)
3. Once the build status turns green (**"Live"**), click your public URL (e.g. `https://hdfc-rag-chatbot.onrender.com`).
4. **Test the Bot**:
   - Ask: *"What is the expense ratio of HDFC Mid Cap Fund Direct Growth?"*
   - Ask an advisory query: *"Should I buy HDFC Small Cap Fund?"* to verify polite refusal guardrails.

---

## ⚡ Render Free Tier Tips & Gotchas

* **Cold Starts**: After 15 minutes of inactivity, the free instance will sleep. The first request after sleep will take ~30–50 seconds to boot.
* **Monthly Hours**: Your free account includes 750 free instance hours per calendar month, which easily supports this service when idle sleeping is enabled.
* **Data Freshness**: To refresh the mutual fund data on Render, either:
  1. Trigger a **"Manual Deploy"** > **"Clear build cache & deploy"** from the Render dashboard, OR
  2. Use your existing **GitHub Action** ([`.github/workflows/daily_ingestion.yml`](.github/workflows/daily_ingestion.yml)).

---

## 🛠️ Troubleshooting

- **Error: `ModuleNotFoundError`**: Verify that all dependencies are in `requirements.txt`.
- **Error: `Groq generation failed` / `API Key missing`**: Double check that `GROQ_API_KEY` is set correctly under **Environment** in Render settings.
- **Slow First Load**: Normal due to Render free instance wake-up and embedding model initialization.
