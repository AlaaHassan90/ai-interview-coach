import os
import json
import time
import requests
from typing import Dict, Any, Optional

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/generate")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3")


class LLMError(RuntimeError):
    pass


def ollama_generate(prompt: str, temperature: float = 0.3, timeout: int = 180) -> str:
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "temperature": temperature,
        "stream": False,
    }
    r = requests.post(OLLAMA_URL, json=payload, timeout=timeout)
    if r.status_code != 200:
        raise LLMError(f"Ollama error {r.status_code}: {r.text}")
    return r.json().get("response", "")


def _extract_first_json_object(text: str) -> Dict[str, Any]:
    start = text.find("{")
    if start == -1:
        raise LLMError("No JSON object found (missing '{').")

    depth = 0
    for i in range(start, len(text)):
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                candidate = text[start : i + 1]

                # --- FIX: remove triple quotes ---
                candidate = candidate.replace('"""', '"')
                candidate = candidate.replace("'''", '"')

                try:
                    return json.loads(candidate)
                except Exception as e:
                    raise LLMError(f"Invalid JSON: {e}\nCandidate:\n{candidate}")

    raise LLMError("Unbalanced braces while extracting JSON.")

def generate_json(task_prompt: str, temperature: float = 0.3, retries: int = 2) -> Dict[str, Any]:
    """
    Ask the model to output strict JSON only. Retry with repair instruction if needed.
    """
    base = f"""
You must output ONLY one valid JSON object.
No markdown. No code fences. No extra text.
The output MUST start with '{{' and end with '}}'.

TASK:
{task_prompt}
""".strip()

    last_err: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            text = ollama_generate(base, temperature=temperature)
            return _extract_first_json_object(text)
        except Exception as e:
            last_err = e
            base = f"""
You returned invalid JSON.
Return ONLY one valid JSON object and NOTHING else.

TASK:
{task_prompt}
""".strip()
            time.sleep(0.35)

    raise LLMError(f"Failed to produce valid JSON. Last error: {last_err}")