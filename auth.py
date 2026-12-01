"""Keycloak token checks and role-based access for the API endpoints."""
import logging

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from config import ALGORITHM, JWKS_URL, KEYCLOAK_URL, TOKEN_AUDIENCE

logger = logging.getLogger("secure_ai_gateway")

security = HTTPBearer()

# PyJWKClient caches Keycloak's public keys for an hour and fetches them again
# when a token uses a key it has not seen, so a key rotation in Keycloak does
# not need a gateway restart.
jwks_client = jwt.PyJWKClient(JWKS_URL, cache_keys=True, lifespan=3600, timeout=10)


def _invalid_token(e: Exception) -> HTTPException:
	return HTTPException(status_code=401, detail="Invalid token", headers={"WWW-Authenticate": "Bearer"})


def verify_token(token: str) -> dict:
	"""Check signature, issuer, audience and expiry. 401 if the token is bad,
	503 if Keycloak's keys cannot be fetched."""
	try:
		signing_key = jwks_client.get_signing_key_from_jwt(token)
	except jwt.PyJWKClientConnectionError as e:
		logger.error("Could not fetch Keycloak JWKS: %s", e)
		raise HTTPException(status_code=503, detail="Authentication service unavailable") from e
	except jwt.PyJWTError as e:
		raise _invalid_token(e) from e

	try:
		return jwt.decode(
			token,
			signing_key.key,
			algorithms=[ALGORITHM],
			audience=TOKEN_AUDIENCE,
			issuer=KEYCLOAK_URL
		)
	except jwt.PyJWTError as e:
		raise _invalid_token(e) from e


def get_roles(payload: dict) -> list[str]:
	realm_access = payload.get("realm_access") or {}
	roles = realm_access.get("roles") or []
	return roles if isinstance(roles, list) else []


def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)) -> dict:
	payload = verify_token(credentials.credentials)
	return {"username": payload.get("preferred_username"), "roles": get_roles(payload)}


def require_roles(*allowed_roles):
	"""Dependency for an endpoint: 403 unless the user has one of allowed_roles."""
	def checker(user: dict = Depends(get_current_user)) -> dict:
		if not any(role in user["roles"] for role in allowed_roles):
			logger.info("Access denied for %s (roles=%s)", user["username"], user["roles"])
			raise HTTPException(status_code=403, detail="Access denied")
		return user
	return checker
