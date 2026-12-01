"""Calls to the language model (Ollama)."""
import requests

from config import OLLAMA_MODEL, OLLAMA_TIMEOUT, OLLAMA_URL


def generate(prompt: str) -> str:
	"""Send the prompt to the model and return its answer as one line, max 500 chars.

	Raises requests.exceptions.Timeout if the model is too slow, and
	requests.exceptions.RequestException or ValueError if it is unreachable
	or sends back something that is not JSON."""
	response = requests.post(
		OLLAMA_URL,
		json={"model": OLLAMA_MODEL, "prompt": prompt, "stream": False},
		timeout=OLLAMA_TIMEOUT
	)
	response.raise_for_status()
	data = response.json()

	answer = data.get("response", "").strip()
	answer = answer.replace("\n", " ")
	return answer[:500]
