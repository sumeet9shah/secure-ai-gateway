"""Secure AI Gateway API: the HTTP endpoints. The actual work happens in
auth.py, detection.py, quality.py, llm.py, database.py and stats.py."""
from datetime import datetime, timezone

import requests
from fastapi import Depends, FastAPI, HTTPException
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel
from sqlalchemy.orm import Session

import llm
from auth import require_roles
from config import OLLAMA_MODEL
from database import AuditLog, get_db, init_db, write_log
from detection import evaluate_prompt
from stats import build_stats

app = FastAPI()
init_db()


class PromptRequest(BaseModel):
	prompt: str


@app.get("/")
def home():
	return {
		"message": "Secure AI Gateway is running"
	}


@app.post("/chat")
def chat(request: PromptRequest, user: dict = Depends(require_roles("admin", "analyst", "user"))):

	username = user["username"]
	print(f"Authenticated user: {username}")
	print(f"User Roles: {user['roles']}")

	user_prompt = request.prompt
	evaluation = evaluate_prompt(user_prompt)

	base_log = {
		"timestamp": datetime.now(timezone.utc).isoformat(),
		"username": username,
		"prompt": user_prompt,
		"threat_score": evaluation["threat_score"],
		"quality_score": evaluation["quality_score"],
		"severity": evaluation["severity"],
		"detected_patterns": evaluation["detected_patterns"],
		"quality_issues": evaluation["quality_issues"]
	}

	if evaluation["blocked"]:
		write_log({**base_log, "status": "blocked", "model": None})
		return {
			"success": False,
			"blocked": True,
			"threat_score": evaluation["threat_score"],
			"quality_score": evaluation["quality_score"],
			"severity": evaluation["severity"],
			"detected_patterns": evaluation["detected_patterns"],
			"quality_issues": evaluation["quality_issues"],
			"reason": evaluation["reason"]
		}

	try:
		answer = llm.generate(user_prompt)
	except requests.exceptions.Timeout:
		write_log({**base_log, "status": "error", "model": OLLAMA_MODEL})
		raise HTTPException(status_code=504, detail="LLM backend timed out")
	except (requests.exceptions.RequestException, ValueError) as e:
		write_log({**base_log, "status": "error", "model": OLLAMA_MODEL})
		raise HTTPException(status_code=502, detail=f"LLM backend unavailable: {e}")

	write_log({**base_log, "status": "allowed", "model": OLLAMA_MODEL})

	return {
		"success": True,
		"model": OLLAMA_MODEL,
		"blocked": False,
		"threat_score": evaluation["threat_score"],
		"quality_score": evaluation["quality_score"],
		"severity": evaluation["severity"],
		"response": answer
	}


@app.get("/audit")
def get_audit_logs(user: dict = Depends(require_roles("admin", "analyst")), db: Session = Depends(get_db)):

	print(f"Audit API Access by: {user['username']}")
	logs = db.query(AuditLog).order_by(AuditLog.id.desc()).all()

	return {
		"success": True,
		"total_logs": len(logs),
		"logs": jsonable_encoder(logs)
	}


@app.get("/blocked")
def get_blocked_logs(user: dict = Depends(require_roles("admin", "analyst")), db: Session = Depends(get_db)):

	print(f"Blocked Logs Access by: {user['username']}")
	blocked_logs = db.query(AuditLog).filter(AuditLog.status == "blocked").order_by(AuditLog.id.desc()).all()

	return {
		"success": True,
		"blocked_count": len(blocked_logs),
		"blocked_logs": jsonable_encoder(blocked_logs)
	}


@app.get("/stats")
def get_stats(user: dict = Depends(require_roles("admin", "analyst")), db: Session = Depends(get_db)):

	print(f"Stats API Access by: {user['username']}")
	return {
		"success": True,
		"stats": build_stats(db)
	}
