# Classroom Notice Helper

A small Python web app that shortens school notices while keeping dates and instructions visible. The extractive summary works locally; an optional OpenAI-compatible API can produce a friendlier rewrite.

## Run it

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open <http://127.0.0.1:5000>, paste a notice or upload a `.txt`/`.md` file, then choose a summary method. Try the included `sample_notice.txt`.

To enable API summaries, set `OPENAI_API_KEY`. Optionally set `OPENAI_API_URL` and `OPENAI_MODEL` for a compatible chat-completions endpoint and model. API failures are logged and the page shows the extractive fallback. Review and edit the result before sharing it.

## How it works

- The baseline selects source sentences containing dates or instructions, then adds a few relevant sentences.
- The checklist checks for an audience, date/deadline, action, and next step.
- The selected source sentences are shown as evidence. API output is prompted to preserve them; any omitted evidence is appended to the result.
- The API is optional, and the app does not save notices.

## Test

```bash
python -m unittest discover -s tests -v
```

## Short demo

1. Start the app and open the sample notice.
2. Select **Extractive** and submit. Confirm both permission-slip dates, the packed lunch instruction, checklist, and source details appear.
3. Optionally configure an API key and try **AI API**. Edit the result in the page before using it.
