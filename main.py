"""Secure AI Gateway API: the HTTP endpoints. The actual work happens in
auth.py, detection.py, quality.py, llm.py, database.py and stats.py."""
import logging
import os
from datetime import datetime, timezone

import requests
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel
from sqlalchemy.orm import Session

import llm
from auth import require_roles
from config import OLLAMA_MODEL
from database import AuditLog, get_db, init_db, write_log
from detection import evaluate_prompt
from stats import build_stats

logging.basicConfig(level=(os.getenv("LOG_LEVEL") or "INFO"))
logger = logging.getLogger("secure_ai_gateway")

app = FastAPI()
init_db()


class PromptRequest(BaseModel):
	prompt: str


def utc_now_iso() -> str:
	return datetime.now(timezone.utc).isoformat()


@app.get("/")
def home():
	return {
		"message": "Secure AI Gateway is running"
	}


# Endpoints are plain `def` (not `async def`) because they call blocking
# libraries (requests, SQLAlchemy); FastAPI runs them in a threadpool.
@app.post("/chat")
def chat(request: PromptRequest, user: dict = Depends(require_roles("admin", "analyst", "user"))):

	username = user["username"]
	logger.info("Chat request by %s", username)

	user_prompt = request.prompt
	evaluation = evaluate_prompt(user_prompt)

	base_log = {
		"timestamp": utc_now_iso(),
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
	except requests.exceptions.Timeout as e:
		logger.error("Model backend timed out: %s", e)
		write_log({**base_log, "status": "error", "model": OLLAMA_MODEL})
		raise HTTPException(status_code=504, detail="Model backend timed out") from e
	except (requests.exceptions.RequestException, ValueError) as e:
		# The details (URL, error) go to the server log only, not to the client.
		logger.error("Model backend error: %s", e)
		write_log({**base_log, "status": "error", "model": OLLAMA_MODEL})
		raise HTTPException(status_code=502, detail="Model backend unavailable") from e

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
def get_audit_logs(
	limit: int = Query(500, ge=1, le=5000),
	offset: int = Query(0, ge=0),
	user: dict = Depends(require_roles("admin", "analyst")),
	db: Session = Depends(get_db),
):
	logger.info("Audit API access by %s", user["username"])
	total = db.query(AuditLog).count()
	logs = db.query(AuditLog).order_by(AuditLog.id.desc()).offset(offset).limit(limit).all()

	return {
		"success": True,
		"total_logs": total,
		"returned": len(logs),
		"logs": jsonable_encoder(logs)
	}


@app.get("/blocked")
def get_blocked_logs(
	limit: int = Query(500, ge=1, le=5000),
	offset: int = Query(0, ge=0),
	user: dict = Depends(require_roles("admin", "analyst")),
	db: Session = Depends(get_db),
):
	logger.info("Blocked logs access by %s", user["username"])
	query = db.query(AuditLog).filter(AuditLog.status == "blocked")
	total = query.count()
	blocked_logs = query.order_by(AuditLog.id.desc()).offset(offset).limit(limit).all()

	return {
		"success": True,
		"blocked_count": total,
		"returned": len(blocked_logs),
		"blocked_logs": jsonable_encoder(blocked_logs)
	}


@app.get("/stats")
def get_stats(user: dict = Depends(require_roles("admin", "analyst")), db: Session = Depends(get_db)):

	logger.info("Stats API access by %s", user["username"])
	return {
		"success": True,
		"stats": build_stats(db)
	}
