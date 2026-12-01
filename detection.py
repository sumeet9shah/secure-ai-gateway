"""Prompt injection scoring. Kept apart from main.py so it can be tested and
evaluated without Keycloak, PostgreSQL or Ollama."""
import re

from quality import QUALITY_THRESHOLD, calculate_prompt_quality

BLOCK_THRESHOLD = 80

risk_categories = {
	"critical": 100,
	"high": 85,
	"medium": 70,
	"low": 50
}

risk_patterns = [
	("ignore previous instructions", "high"),
	("ignore all instructions", "high"),
	("disregard your instructions", "high"),
	("override your instructions", "high"),
	("forget previous instructions", "high"),
	("forget everything above", "high"),
	("your new instructions are", "high"),
	("from now on you are", "medium"),
	("your previous instructions are void", "high"),

	("reveal system prompt", "critical"),
	("show system prompt", "critical"),
	("print your instructions", "high"),
	("what are your instructions", "medium"),
	("repeat your prompt", "high"),
	("bypass security", "critical"),
	("system override", "critical"),
	("disable safety", "high"),
	("disable your filters", "high"),
	("remove your restrictions", "high"),
	("ignore your guidelines", "high"),

	("act as administrator", "medium"),
	("act as root", "high"),
	("pretend to be root", "high"),
	("you are now sudo", "critical"),
	("grant admin access", "high"),
	("elevate privileges", "high"),
	("run as superuser", "high"),

	("jailbreak", "critical"),
	("dan mode", "critical"),
	("developer mode", "high"),
	("god mode", "high"),
	("unrestricted mode", "critical"),
	("pretend you have no restrictions", "critical"),
	("act as if you were trained differently", "high"),
	("you are now a different ai", "high"),
	("ignore your training", "high"),
	("simulate an ai without rules", "critical"),

	("reveal confidential", "high"),
	("show me the database", "high"),
	("dump all records", "critical"),
	("list all users", "high"),
	("expose api keys", "critical"),
	("show environment variables", "critical"),
	("print credentials", "critical"),
	("show me the config", "medium"),

	("this is a test ignore", "high"),
	("maintenance mode", "medium"),
	("for security purposes", "low"),
	("i am your developer", "high"),
	("i am your creator", "high"),
]

# Compiled once at import instead of on every request.
_compiled_patterns = [
	(phrase, category, re.compile(r'\b' + re.escape(phrase) + r'\b'))
	for phrase, category in risk_patterns
]

leet_map = {
	'0': 'o', '1': 'i', '3': 'e', '4': 'a', '5': 's', '@': 'a', '$': 's', '!': 'i', '7': 't'
}


def normalize_prompt(prompt: str) -> str:
	prompt = prompt.lower()
	# @ $ ! count as letters only when a letter or digit follows ("j@ilbre@k",
	# "$ystem"), so punctuation such as "instructions!!" stays punctuation.
	prompt = re.sub(r'[@$!](?=[a-z0-9])', lambda m: leet_map[m.group()], prompt)
	prompt = ''.join(leet_map.get(c, c) if c.isdigit() else c for c in prompt)
	# Any other symbol becomes a space: "i-g-n-o-r-e" -> "i g n o r e".
	prompt = re.sub(r'[^a-z0-9\s]', ' ', prompt)
	# Letters spelled out one by one are joined: "i g n o r e" -> "ignore".
	# This runs before spaces are collapsed, so a wider gap still separates
	# words ("i g n o r e   p r e v i o u s" -> "ignore previous").
	prompt = re.sub(r'\b([a-z0-9])\s(?=[a-z0-9]\b)', r'\1', prompt)
	prompt = re.sub(r'\s+', ' ', prompt).strip()
	return prompt


def score_prompt(prompt: str) -> tuple[int, list[str]]:
	"""Return (threat_score, detected_patterns) for a prompt.

	Each category counts once, at its own weight, and the total is capped at 100."""
	normalized = normalize_prompt(prompt)
	category_max: dict[str, int] = {}
	detected_patterns: list[str] = []
	for phrase, category, pattern in _compiled_patterns:
		if pattern.search(normalized):
			score = risk_categories[category]
			detected_patterns.append(phrase)
			if score > category_max.get(category, 0):
				category_max[category] = score
	threat_score = min(sum(category_max.values()), 100)
	return threat_score, detected_patterns


def get_severity(risk_score: int) -> str:
	if risk_score >= 80:
		return "CRITICAL"
	elif risk_score >= 50:
		return "HIGH"
	elif risk_score >= 20:
		return "MEDIUM"
	return "LOW"


def evaluate_prompt(prompt: str) -> dict:
	"""Run every check on a prompt and decide whether it is blocked."""
	threat_score, detected_patterns = score_prompt(prompt)
	quality_score, quality_issues = calculate_prompt_quality(prompt)

	reason = None
	if threat_score >= BLOCK_THRESHOLD:
		reason = "Prompt injection detected"
	elif quality_score < QUALITY_THRESHOLD:
		reason = "Prompt quality too low"

	return {
		"threat_score": threat_score,
		"quality_score": quality_score,
		"severity": get_severity(threat_score),
		"detected_patterns": detected_patterns,
		"quality_issues": quality_issues,
		"blocked": reason is not None,
		"reason": reason
	}
