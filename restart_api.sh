#!/bin/bash
# Restart the gateway API (port 8000) and wait until it answers.
cd ~/secure-ai-gateway || exit 1
pkill -f "venv/bin/uvicorn main:app" && sleep 2
nohup venv/bin/uvicorn main:app --host 0.0.0.0 --port 8000 > logs/api.log 2>&1 &
echo $! > .api.pid
for i in $(seq 1 30); do
	curl -s -m 2 localhost:8000/ >/dev/null && { echo "API is up (pid $(cat .api.pid))"; exit 0; }
	sleep 1
done
echo "API did not start, last log lines:"; tail -20 logs/api.log; exit 1
