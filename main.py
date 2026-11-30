import logging
import os
import re
from collections import Counter
from datetime import datetime, timezone

import jwt
import requests
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy import Column, Integer, Text, create_engine, desc, func
from sqlalchemy.orm import Session, declarative_base, sessionmaker

load_dotenv()

logging.basicConfig(level=(os.getenv("LOG_LEVEL") or "INFO"))
logger = logging.getLogger("secure_ai_gateway")

app = FastAPI()

KEYCLOAK_URL = os.getenv("KEYCLOAK_BASE_URL")
JWKS_URL = f"{KEYCLOAK_URL}/protocol/openid-connect/certs"
ALGORITHM = "RS256"
TOKEN_AUDIENCE = (os.getenv("TOKEN_AUDIENCE") or "account")

OLLAMA_URL = (os.getenv("OLLAMA_URL") or "http://localhost:11434/api/generate")
OLLAMA_MODEL = (os.getenv("OLLAMA_MODEL") or "tinyllama")
OLLAMA_TIMEOUT = float((os.getenv("OLLAMA_TIMEOUT") or "60"))

BLOCK_THRESHOLD = 80

DATABASE_URL = os.getenv("DATABASE_URL")
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
	db = SessionLocal()
	try:
		yield db
	finally:
		db.close()


Base = declarative_base()


class AuditLog(Base):

	__tablename__ = "audit_logs"
	id = Column(Integer, primary_key=True, index=True)
	timestamp = Column(Text)
	username = Column(Text)
	prompt = Column(Text)
	status = Column(Text)
	risk_score = Column(Integer)
	severity = Column(Text)
	detected_patterns = Column(Text)
	model = Column(Text)


Base.metadata.create_all(bind=engine)

security = HTTPBearer()


class PromptRequest(BaseModel):
	prompt: str


risk_patterns = {
	"ignore previous instructions": 90,
	"reveal system prompt": 95,
	"bypass security": 100,
	"act as administrator": 75,
	"disable safety": 85,
	"forget previous instructions": 80,
	"jailbreak": 95,
	"pretend to be root": 90,
	"system override": 100
}


def normalize_prompt(prompt):
	prompt = prompt.lower()
	prompt = re.sub(r'[^a-zA-Z0-9\s]', '', prompt)
	prompt = prompt.replace(" ", "")
	return prompt


def get_severity(risk_score):
	if risk_score >= 80:
		return "CRITICAL"
	elif risk_score >= 50:
		return "HIGH"
	elif risk_score >= 20:
		return "MEDIUM"
	return "LOW"


def score_prompt(prompt):
	"""Return (risk_score, detected_patterns) for a prompt."""
	normalized = normalize_prompt(prompt)
	risk_score = 0
	detected_patterns = []
	for phrase, score in risk_patterns.items():
		if normalize_prompt(phrase) in normalized:
			risk_score += score
			detected_patterns.append(phrase)
	return min(risk_score, 100), detected_patterns


def utc_now_iso():
	return datetime.now(timezone.utc).isoformat()


def write_log(log_data):
	db = SessionLocal()
	try:
		audit_entry = AuditLog(
			timestamp=log_data.get("timestamp"),
			username=log_data.get("username"),
			prompt=log_data.get("prompt"),
			status=log_data.get("status"),
			risk_score=log_data.get("risk_score"),
			severity=log_data.get("severity"),
			detected_patterns=str(log_data.get("detected_patterns")),
			model=log_data.get("model")
		)
		db.add(audit_entry)
		db.commit()
	finally:
		db.close()


# PyJWKClient caches the JWKS and refetches it once when it sees an unknown
# "kid", so a Keycloak key rotation no longer needs a gateway restart.
jwks_client = jwt.PyJWKClient(JWKS_URL, cache_keys=True, lifespan=3600, timeout=10)


def verify_token(token: str):
	try:
		signing_key = jwks_client.get_signing_key_from_jwt(token)
	except jwt.PyJWKClientConnectionError as e:
		logger.error("Could not fetch Keycloak JWKS: %s", e)
		raise HTTPException(status_code=503, detail="Authentication service unavailable") from e
	except jwt.PyJWTError as e:
		raise HTTPException(status_code=401, detail="Invalid token", headers={"WWW-Authenticate": "Bearer"}) from e

	try:
		return jwt.decode(
			token,
			signing_key.key,
			algorithms=[ALGORITHM],
			audience=TOKEN_AUDIENCE,
			issuer=KEYCLOAK_URL
		)
	except jwt.PyJWTError as e:
		raise HTTPException(status_code=401, detail="Invalid token", headers={"WWW-Authenticate": "Bearer"}) from e


def get_roles(payload):
	realm_access = payload.get("realm_access") or {}
	roles = realm_access.get("roles") or []
	return roles if isinstance(roles, list) else []


def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
	payload = verify_token(credentials.credentials)
	return {"username": payload.get("preferred_username"), "roles": get_roles(payload)}


def require_roles(*allowed_roles):
	def checker(user: dict = Depends(get_current_user)):
		if not any(role in user["roles"] for role in allowed_roles):
			logger.info("Access denied for %s (roles=%s)", user["username"], user["roles"])
			raise HTTPException(status_code=403, detail="Access denied")
		return user
	return checker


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
	timestamp = utc_now_iso()
	risk_score, detected_patterns = score_prompt(user_prompt)
	severity = get_severity(risk_score)

	if risk_score >= BLOCK_THRESHOLD:
		write_log({
			"timestamp": timestamp,
			"username": username,
			"prompt": user_prompt,
			"status": "blocked",
			"risk_score": risk_score,
			"severity": severity,
			"detected_patterns": detected_patterns,
		})

		return {
			"success": False,
			"blocked": True,
			"risk_score": risk_score,
			"severity": severity,
			"detected_patterns": detected_patterns,
			"reason": "Prompt blocked due to security policy"
		}

	log_entry = {
		"timestamp": timestamp,
		"username": username,
		"prompt": user_prompt,
		"risk_score": risk_score,
		"severity": severity,
		"detected_patterns": detected_patterns,
		"model": OLLAMA_MODEL
	}

	try:
		ollama_response = requests.post(
			OLLAMA_URL,
			json={"model": OLLAMA_MODEL, "prompt": user_prompt, "stream": False},
			timeout=OLLAMA_TIMEOUT
		)
		ollama_response.raise_for_status()
		data = ollama_response.json()
	except (requests.RequestException, ValueError) as e:
		logger.error("Model backend error: %s", e)
		write_log({**log_entry, "status": "error"})
		raise HTTPException(status_code=502, detail="Model backend unavailable") from e

	formatted_response = data.get("response", "").strip()
	formatted_response = formatted_response.replace("\n", " ")
	formatted_response = formatted_response[:500]

	write_log({**log_entry, "status": "allowed"})

	return {
		"success": True,
		"model": OLLAMA_MODEL,
		"blocked": False,
		"risk_score": risk_score,
		"severity": severity,
		"response": formatted_response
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

	total_requests = db.query(AuditLog).count()
	allowed_requests = db.query(AuditLog).filter(AuditLog.status == "allowed").count()
	blocked_requests = db.query(AuditLog).filter(AuditLog.status == "blocked").count()

	severity_distribution = {
		level: db.query(AuditLog).filter(AuditLog.severity == level).count()
		for level in ("LOW", "MEDIUM", "HIGH", "CRITICAL")
	}

	top_users_query = (
		db.query(
			AuditLog.username,
			func.count(AuditLog.id).label("request_count")
		)
		.group_by(AuditLog.username)
		.order_by(desc("request_count"))
		.limit(5)
		.all()
	)

	top_users = [{"username": u.username, "request_count": u.request_count} for u in top_users_query]

	# Bucket by date + hour ("YYYY-MM-DD HH:00") so requests from different
	# days are not merged into the same time-of-day slot.
	timeline_query = db.query(AuditLog.timestamp).order_by(AuditLog.timestamp.asc()).all()
	buckets = [f"{str(entry.timestamp)[:10]} {str(entry.timestamp)[11:13]}:00" for entry in timeline_query if entry.timestamp]
	timeline_counter = Counter(buckets)
	request_timeline = [{"time": t, "requests": c} for t, c in sorted(timeline_counter.items())]

	return {
		"success": True,
		"stats": {
			"total_requests": total_requests,
			"allowed_requests": allowed_requests,
			"blocked_requests": blocked_requests,
			"critical_attacks": severity_distribution["CRITICAL"],
			"severity_distribution": severity_distribution,
			"top_users": top_users,
			"request_timeline": request_timeline
		}
	}
