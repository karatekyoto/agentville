#!/usr/bin/env bash
# One-shot launcher: builds the frontend if needed, then starts the server.
set -e
cd "$(dirname "$0")"

if [ ! -d frontend/dist ]; then
  echo "Building frontend..."
  (cd frontend && npm install && npm run build)
fi

cd backend
pip install -r requirements.txt --break-system-packages -q 2>/dev/null || pip install -r requirements.txt -q
echo ""
echo "  Agentville running at http://localhost:8000"
echo "  Brain: ${BRAIN:-rule}  (set BRAIN=ollama or BRAIN=vllm for LLM agents)"
echo ""
exec python -m uvicorn main:app --port 8000
