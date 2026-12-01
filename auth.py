"""Keycloak token checks and role-based access for the API endpoints."""
from functools import lru_cache

import requests
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import jwt
from jose.exceptions import JWTError

from config import ALGORITHM, JWKS_URL, KEYCLOAK_URL, TOKEN_AUDIENCE

security = HTTPBearer()


@lru_cache(maxsize=1)
def get_public_key():
	jwks = requests.get(JWKS_URL, timeout=10).json()
	return jwks


def verify_token(token: str) -> dict:
	try:
		jwks = get_public_key()
		unverified_header = jwt.get_unverified_header(token)
		rsa_key = {}

		for key in jwks["keys"]:
			if key["kid"] == unverified_header["kid"]:
				rsa_key = {
					"kty": key["kty"],
					"kid": key["kid"],
					"use": key["use"],
					"n": key["n"],
					"e": key["e"]
				}

		if rsa_key:
			return jwt.decode(
				token,
				rsa_key,
				algorithms=[ALGORITHM],
				audience=TOKEN_AUDIENCE,
				issuer=KEYCLOAK_URL
			)

		raise JWTError("Unable to find Matching Key")
	except (JWTError, KeyError) as e:
		raise HTTPException(
			status_code=401,
			detail=f"Invalid token: {str(e)}",
			headers={"WWW-Authenticate": "Bearer"}
		)


def get_roles(payload: dict) -> list[str]:
	return payload.get("realm_access", {}).get("roles", [])


def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)) -> dict:
	payload = verify_token(credentials.credentials)
	return {"username": payload.get("preferred_username"), "roles": get_roles(payload)}


def require_roles(*allowed_roles):
	"""Dependency for an endpoint: 403 unless the user has one of allowed_roles."""
	def checker(user: dict = Depends(get_current_user)) -> dict:
		if not any(role in user["roles"] for role in allowed_roles):
			raise HTTPException(status_code=403, detail="Access denied")
		return user
	return checker
