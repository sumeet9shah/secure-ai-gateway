"""Settings for the gateway, read once from the environment (.env)."""
import os

from dotenv import load_dotenv

load_dotenv()

# Keycloak
KEYCLOAK_URL = os.getenv("KEYCLOAK_BASE_URL")
JWKS_URL = f"{KEYCLOAK_URL}/protocol/openid-connect/certs"
ALGORITHM = "RS256"
TOKEN_AUDIENCE = os.getenv("TOKEN_AUDIENCE") or "account"

# Audit database
DATABASE_URL = os.getenv("DATABASE_URL")

# Model backend (Ollama)
OLLAMA_URL = os.getenv("OLLAMA_URL") or "http://localhost:11434/api/generate"
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL") or "tinyllama"
OLLAMA_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT") or "120")
