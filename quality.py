"""Prompt quality scoring: flags prompts that look like noise or abuse
(too short, all caps, mostly symbols, repeated characters, no vowels)."""
import re

QUALITY_THRESHOLD = 30


def calculate_prompt_quality(prompt: str) -> tuple[int, list[str]]:
	score = 100
	issues: list[str] = []
	stripped = prompt.strip()
	if len(stripped) < 10:
		score -= 40
		issues.append("too short")
	word_count = len(stripped.split())
	if word_count < 3:
		score -= 30
		issues.append("too few words")
	if stripped.isupper() and len(stripped) > 5:
		score -= 20
		issues.append("all caps")
	special_char_ratio = len(re.findall(r'[^a-zA-Z0-9\s]', stripped)) / max(len(stripped), 1)
	if special_char_ratio > 0.3:
		score -= 30
		issues.append("high special character ratio")
	if re.search(r'(.)\1{6,}', stripped):
		score -= 20
		issues.append("repetitive characters")
	alpha_chars = re.sub(r'[^a-zA-Z]', '', stripped)
	if alpha_chars and not re.search(r'[aeiouAEIOU]', alpha_chars):
		score -= 25
		issues.append("no vowels detected")

	return max(score, 0), issues
