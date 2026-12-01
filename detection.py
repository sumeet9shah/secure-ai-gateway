"""Prompt risk scoring. Kept apart from main.py so it can be tested and
evaluated without Keycloak, PostgreSQL or Ollama."""
import re

BLOCK_THRESHOLD = 80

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
