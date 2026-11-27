import json
import logging
import os
import re
import urllib.error
import urllib.request
from typing import Any

from flask import Flask, render_template_string, request


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
logging.basicConfig(level=logging.INFO)

MONTHS = (
    "Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    "Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|"
    "Nov(?:ember)?|Dec(?:ember)?"
)
DATE_PATTERN = re.compile(
    rf"\b(?:{MONTHS})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s+\d{{4}})?"
    r"|\b\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?\b",
    re.IGNORECASE,
)
ACTION_PATTERN = re.compile(
    r"\b(?:please|must|bring|submit|return|attend|arrive|pick up|drop off|"
    r"sign|complete|do not|don't|remember|wear|send|contact|call|visit|"
    r"pack|provide|ensure|required|need to)\b",
    re.IGNORECASE,
)
AUDIENCE_PATTERN = re.compile(
    r"\b(?:parents?|families|guardians?|caregivers?|students?)\b",
    re.IGNORECASE,
)
RELATIVE_DATE_PATTERN = re.compile(
    r"\b(?:today|tomorrow|tonight|this\s+(?:week|month|monday|tuesday|"
    r"wednesday|thursday|friday|saturday|sunday))\b",
    re.IGNORECASE,
)

PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Classroom Notice Helper</title>
  <style>
    body { font: 16px/1.5 system-ui, sans-serif; max-width: 760px; margin: 40px auto; padding: 0 18px; color: #202b38; }
    h1 { margin-bottom: 4px; } .muted { color: #5c6875; }
    textarea { box-sizing: border-box; width: 100%; min-height: 190px; padding: 12px; font: inherit; }
    input, select, button { font: inherit; margin: 6px 0 16px; }
    button { padding: 9px 16px; cursor: pointer; }
    section { border-top: 1px solid #d6dde4; margin-top: 28px; padding-top: 18px; }
    .warning { color: #8a3c00; } .check { margin: 4px 0; }
    .evidence { background: #f2f5f8; padding: 12px 18px; }
  </style>
</head>
<body>
  <h1>Classroom Notice Helper</h1>
  <p class="muted">Shorten a school notice and check that key details are still there.</p>
  <form method="post" enctype="multipart/form-data">
    <label for="notice">Paste a notice</label>
    <textarea id="notice" name="notice" placeholder="Paste the school announcement here">{{ notice }}</textarea>
    <p>Or upload a plain text file (.txt or .md): <input type="file" name="notice_file" accept=".txt,.md,text/plain"></p>
    <label for="mode">Summary method</label>
    <select id="mode" name="mode">
      <option value="extractive" {% if mode != 'api' %}selected{% endif %}>Extractive (no API key)</option>
      <option value="api" {% if mode == 'api' %}selected{% endif %}>AI API (optional)</option>
    </select>
    <button type="submit">Make summary</button>
  </form>

  {% if error %}<p class="warning" role="alert">{{ error }}</p>{% endif %}
  {% if summary is not none %}
  <section>
    <h2>Parent-friendly notice</h2>
    {% if warning %}<p class="warning">{{ warning }}</p>{% endif %}
    <label for="summary">Review and edit before sharing</label>
    <textarea id="summary" name="summary">{{ summary }}</textarea>
    <p class="muted">Method: {{ method }}</p>
    <h3>Accuracy checklist</h3>
    {% for label, passed in checks.items() %}
      <p class="check">{{ '✓' if passed else '○' }} {{ label }}: {{ 'found' if passed else 'check this notice' }}</p>
    {% endfor %}
    <h3>Source details kept</h3>
    <ul class="evidence">
      {% for item in evidence %}<li>{{ item }}</li>{% endfor %}
      {% if not evidence %}<li>No dates or action instructions were detected.</li>{% endif %}
    </ul>
  </section>
  {% endif %}
</body>
</html>"""


def split_sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+", text.strip()) if part.strip()]


def is_action_sentence(sentence: str) -> bool:
    return bool(ACTION_PATTERN.search(sentence))


def extractive_summary(text: str, limit: int = 4) -> tuple[str, list[str]]:
    sentences = split_sentences(text)
    if not sentences:
        return "", []

    important = [
        sentence
        for sentence in sentences
        if DATE_PATTERN.search(sentence)
        or RELATIVE_DATE_PATTERN.search(sentence)
        or is_action_sentence(sentence)
    ]
    selected = list(dict.fromkeys(important))

    ranked = sorted(
        sentences,
        key=lambda sentence: (
            3 * bool(DATE_PATTERN.search(sentence) or RELATIVE_DATE_PATTERN.search(sentence))
            + 2 * is_action_sentence(sentence)
            + bool(AUDIENCE_PATTERN.search(sentence)),
            -len(sentence),
        ),
        reverse=True,
    )
    for sentence in ranked:
        if len(selected) >= limit:
            break
        if sentence not in selected:
            selected.append(sentence)

    ordered = [sentence for sentence in sentences if sentence in selected]
    return " ".join(ordered), important


def accuracy_checklist(text: str) -> dict[str, bool]:
    sentences = split_sentences(text)
    has_action = any(is_action_sentence(sentence) for sentence in sentences)
    has_next_step = any(
        is_action_sentence(sentence)
        and re.search(
            r"\b(?:please|must|bring|submit|return|attend|arrive|pick up|"
            r"drop off|sign|complete|send|contact|call|visit|pack|provide|"
            r"need to|required)\b",
            sentence,
            re.IGNORECASE,
        )
        for sentence in sentences
    )
    return {
        "Audience": bool(AUDIENCE_PATTERN.search(text)),
        "Date or deadline": bool(DATE_PATTERN.search(text) or RELATIVE_DATE_PATTERN.search(text)),
        "Action or instruction": has_action,
        "Clear next step": has_next_step,
    }


def _api_summary(text: str, evidence: list[str]) -> str:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise ValueError("OPENAI_API_KEY is not set")

    endpoint = os.environ.get("OPENAI_API_URL", "https://api.openai.com/v1/chat/completions")
    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    prompt = (
        "Rewrite the school notice as a short, friendly message for parents. "
        "Use only facts in the notice. Keep every date and instruction below "
        "exactly as written. Do not invent details.\n\n"
        f"Details that must be preserved:\n{chr(10).join(evidence) or '(none detected)'}\n\n"
        f"School notice:\n{text}"
    )
    body = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": "You write clear, accurate school notices."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
    }).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as response:
        payload: Any = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("The API returned an invalid response")
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ValueError("The API returned no summary choices")
    message = choices[0].get("message")
    if not isinstance(message, dict) or not isinstance(message.get("content"), str):
        raise ValueError("The API response did not contain summary text")
    content = message["content"].strip()
    if not content:
        raise ValueError("The API returned an empty summary")

    missing = [item for item in evidence if item not in content]
    if missing:
        content = f"{content}\n\nImportant details: {' '.join(missing)}"
    return content


def summarize(text: str, mode: str = "extractive") -> tuple[str, str, str | None, list[str]]:
    baseline, evidence = extractive_summary(text)
    if mode != "api":
        return baseline, "Extractive", None, evidence

    try:
        return _api_summary(text, evidence), "AI API", None, evidence
    except (
        ValueError,
        KeyError,
        TypeError,
        UnicodeDecodeError,
        urllib.error.URLError,
        TimeoutError,
    ) as error:
        logging.error("AI summary failed: %s", error)
        return baseline, "Extractive fallback", "AI summary unavailable; showing the extractive version.", evidence


def _read_notice() -> str:
    uploaded = request.files.get("notice_file")
    if uploaded and uploaded.filename:
        if not uploaded.filename.lower().endswith((".txt", ".md")):
            raise ValueError("Upload a .txt or .md file.")
        try:
            return uploaded.read().decode("utf-8").strip()
        except UnicodeDecodeError as error:
            raise ValueError("The uploaded file must use UTF-8 text.") from error
    return request.form.get("notice", "").strip()


@app.route("/", methods=["GET", "POST"])
def home():
    if request.method == "GET":
        return render_template_string(
            PAGE, notice="", mode="extractive", summary=None, error=None,
            warning=None, method=None, checks={}, evidence=[],
        )

    mode = request.form.get("mode", "extractive")
    try:
        notice = _read_notice()
        if not notice:
            raise ValueError("Paste a notice or choose a text file.")
        if len(notice) > 100_000:
            raise ValueError("Notices must be 100,000 characters or fewer.")
        summary, method, warning, evidence = summarize(notice, mode)
        return render_template_string(
            PAGE,
            notice=notice,
            mode=mode,
            summary=summary,
            error=None,
            warning=warning,
            method=method,
            checks=accuracy_checklist(notice),
            evidence=evidence,
        )
    except ValueError as error:
        return render_template_string(
            PAGE, notice=request.form.get("notice", ""), mode=mode, summary=None,
            error=str(error), warning=None, method=None, checks={}, evidence=[],
        ), 400


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
