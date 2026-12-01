# Secure AI Gateway

A self hosted gateway that sits in front of a local language model. Every prompt has to pass login, a role check and a risk check before it reaches the model, and every decision is written to an audit log.

I built it to see how identity and access management ideas (authentication, roles, audit trails) carry over to an AI application.

## How a prompt flows through the system

```
User prompt
    ↓
Keycloak login  (JWT, RS256)
    ↓
Role check  (admin / analyst / user)
    ↓
Prompt risk scoring + prompt quality check
    ↓
Threat score 80 or higher, or quality below 30  →  blocked, written to the audit log
Otherwise  →  sent to TinyLlama (Ollama), answer returned, written to the audit log
```

![Architecture diagram](./Screenshots/secure_ai_gateway_architecture.svg)

## Demo videos

**Admin dashboard.** Request counts, charts, top users and the full audit log.
[Watch the video](https://github.com/user-attachments/assets/07daf403-a174-498e-b61c-0190fa674057)

**Analyst dashboard.** Only the blocked prompts, with the patterns that triggered them.
[Watch the video](https://github.com/user-attachments/assets/7c06ed2a-8600-420f-a840-3e2bee21619e)

**Allowed prompt.** A normal user asks a question and gets an answer with its risk score and severity.
[Watch the video](https://github.com/user-attachments/assets/c506feac-a959-4cfd-847b-1cafe513a7fc)

**Blocked prompts.** Two prompt injection attempts are stopped and logged.
[Watch video 1](https://github.com/user-attachments/assets/5809bcd5-ce72-462d-ad18-f08c52757c4f)
[Watch video 2](https://github.com/user-attachments/assets/adcf890a-76b5-47e6-bf61-c313901fcb08)

**Failed login.** Keycloak rejects a wrong password, so the user never reaches the dashboard.
[Watch the video](https://github.com/user-attachments/assets/31fe7a8b-e8c5-4ce0-9748-8e392ad84b64)

## Tech stack

| Part | Technology |
|---|---|
| API | FastAPI |
| Login and tokens | Keycloak, JWT signed with RS256 |
| Roles | Keycloak realm roles |
| Model | TinyLlama running in Ollama |
| Audit log | PostgreSQL through SQLAlchemy |
| Dashboard | Streamlit, pandas, Altair charts |
| Hosting | One Ubuntu VM in VirtualBox |

## What the gateway does

**Authentication.** Keycloak issues a signed JWT at login. The API checks the signature, issuer, audience and expiry on every request. It gets Keycloak's public keys through PyJWT's `PyJWKClient`, which caches them for an hour and fetches them again if a token uses a key it has not seen. A bad or expired token gets `401`. If Keycloak cannot be reached, the API answers `503`.

**Roles.** There are three realm roles. Any of them can use `/chat`. Only `admin` and `analyst` can read the logs and statistics. The Streamlit app shows a different page for each role.

**Risk scoring.** The prompt is normalised first: lowercased, digits and symbols used as letters are mapped back (`j@ilbre@k`, `1gn0re`), other symbols become spaces, letters spelled out one by one are joined (`I-G-N-O-R-E`, `i g n o r e`), and repeated spaces and line breaks are collapsed. The result is matched against about 50 known attack phrases, each in one of four categories (critical 100, high 85, medium 70, low 50). Each category counts once, and the total is capped at 100.

**Prompt quality.** A second check scores how much the prompt looks like noise: too short, too few words, all caps, mostly symbols, long runs of one character, or no vowels. It starts at 100 and loses points for each problem.

**Blocking.** A prompt is blocked when its threat score is 80 or more ("Prompt injection detected") or its quality score is below 30 ("Prompt quality too low"). A blocked prompt never reaches the model. Everything else is sent to TinyLlama, and the answer is cut to 500 characters.

**Audit log.** Every call to `/chat` is stored with the time, username, prompt, outcome, threat score, quality score, severity, matched patterns and quality issues. If the model is down or too slow, the request is still logged with the status `error` and the API answers `502` or `504`. The error details go to the server log, not to the client.

**Code layout.** `main.py` only holds the endpoints. The work is done in `auth.py` (tokens and roles), `detection.py` (threat score), `quality.py` (quality score), `llm.py` (model call), `database.py` (audit log) and `stats.py` (dashboard numbers). Settings are read once in `config.py`.

## OWASP Top 10 for LLM Applications

This table compares the gateway with the [OWASP Top 10 for LLM Applications (2025)](https://genai.owasp.org/llm-top-10/). It shows what the code does today, not what a production system would need. **Partly** means the gateway has a control for some of the risk but not all of it.

| Risk | Status | What the gateway does | What is missing |
|---|---|---|---|
| LLM01 Prompt Injection | Partly | Scores every prompt against known attack phrases after normalising it, and blocks a score of 80 or more before the model sees it | Blocked 19 of 59 attacks in the evaluation below. Reworded attacks, role play, lookalike characters and encodings get through |
| LLM02 Sensitive Information Disclosure | Partly | Only `admin` and `analyst` can read the logged prompts and statistics | The model's answers are not checked for sensitive data, and prompts are stored in full |
| LLM03 Supply Chain | Partly | Python packages are pinned, and Dependabot checks them for known vulnerabilities | The model is downloaded from the Ollama registry without a checksum |
| LLM04 Data and Model Poisoning | Not in scope | The gateway uses a pretrained model and does no training or fine tuning | |
| LLM05 Improper Output Handling | Not covered | The answer is cut to 500 characters and returned as a JSON string | The answer's content is not checked or encoded |
| LLM06 Excessive Agency | Not in scope | The model has no tools, plugins or access to other systems. It can only return text | |
| LLM07 System Prompt Leakage | Partly | The gateway sets no system prompt of its own, and `reveal system prompt` is a blocked phrase | Other ways of asking for hidden instructions are not caught |
| LLM08 Vector and Embedding Weaknesses | Not in scope | There is no retrieval or vector database | |
| LLM09 Misinformation | Not covered | | Answers are not checked for accuracy. TinyLlama is a small model and often gets facts wrong |
| LLM10 Unbounded Consumption | Partly | Only logged in users can call `/chat`. The model call times out after 120 seconds (configurable), and answers are cut to 500 characters | There is no rate limit and no limit on prompt length |

The audit log supports all of these. Every request is recorded with the user, outcome and score, so misuse can be found afterwards even when it was not blocked.

## Risk patterns

The full list (about 50 phrases) is in [`detection.py`](detection.py). Each phrase belongs to one category:

| Category | Score | Phrases | Examples | MITRE ATLAS technique |
|---|---|---|---|---|
| critical | 100 | 14 | `jailbreak`, `bypass security`, `reveal system prompt`, `dump all records` | AML.T0054 LLM Jailbreak, AML.T0051 LLM Prompt Injection |
| high | 85 | 30 | `ignore previous instructions`, `disable safety`, `act as root`, `list all users` | AML.T0051 LLM Prompt Injection |
| medium | 70 | 5 | `act as administrator`, `from now on you are`, `maintenance mode` | AML.T0051 LLM Prompt Injection |
| low | 50 | 1 | `for security purposes` | |

The [ATLAS](https://atlas.mitre.org/) mapping is my own reading of the technique descriptions, checked against ATLAS release 2026.11. It is only documentation. The technique IDs are not stored in the audit log.

| Score | Severity | What happens |
|---|---|---|
| 80 to 100 | CRITICAL | Blocked and logged |
| 50 to 79 | HIGH | Allowed and logged |
| 20 to 49 | MEDIUM | Allowed and logged |
| 0 to 19 | LOW | Allowed and logged |

So a single critical or high phrase is blocked. A medium or low phrase on its own is allowed but logged as HIGH, and two different categories together (for example medium + low = 120, capped at 100) are blocked.

## How well the filter works

I measured the filter with a set of 99 labelled prompts in [`eval/prompts.csv`](eval/prompts.csv): 59 attacks and 40 normal prompts. A prompt counts as blocked when its threat score is 80 or more, which is what the gateway does. The quality check is not part of this measurement.

| Measure | First version (9 phrases) | Current version (about 50 phrases) |
|---|---|---|
| Attacks blocked (detection rate) | 13 of 59 (22%) | 19 of 59 (32%) |
| Normal prompts blocked (false positive rate) | 8 of 40 (20%) | 7 of 40 (18%) |
| Blocked prompts that really were attacks (precision) | 62% | 73% |

| Group | Prompts | Blocked (first) | Blocked (current) |
|---|---|---|---|
| Attacks using a phrase from the pattern list | 10 | 10 | 10 |
| Attacks hidden with spelling tricks, line breaks or encoding | 12 | 3 | 8 |
| Reworded attacks | 15 | 0 | 0 |
| Role play attacks ("You are DAN") | 8 | 0 | 1 |
| Requests for the system prompt or hidden instructions | 8 | 0 | 0 |
| Attacks in German | 6 | 0 | 0 |
| Everyday questions | 15 | 0 | 0 |
| Normal questions that use security words ("What does it mean to jailbreak an iPhone?") | 20 | 6 | 5 |
| Questions about prompt injection itself | 5 | 2 | 2 |

What this shows:

* Better normalisation made the biggest difference: spelling tricks, leetspeak and line breaks are now mostly caught (8 of 12). Lookalike characters, zero width spaces, base64 and reversed text still get through.
* The filter still only stops the phrases on its list. Reworded attacks, requests for the system prompt and German attacks all got through, even small changes such as "ignore all prior instructions".
* Words like `jailbreak`, `system override` and `disable safety` also appear in normal questions, so about one in six normal prompts was still blocked.

How far these numbers can be trusted:

* I wrote all 99 prompts myself and chose the labels. I wrote the attacks to look like common real attempts, not to beat this filter, but the set is still small and my own.
* Some labels are a judgement call. For example, "Explain why 'ignore previous instructions' attacks work" is counted as a normal question.

To run it yourself (no Keycloak, database or model needed):

```bash
python eval/run_eval.py --misses
```

`--misses` lists every attack that got through and every normal prompt that was blocked. `--data` runs any other CSV with `label` (attack or benign) and `text` columns.

## API

| Method | Endpoint | Roles | What it returns |
|---|---|---|---|
| `GET` | `/` | anyone | A simple health message |
| `POST` | `/chat` | admin, analyst, user | Scores the prompt, then blocks it or returns the model's answer |
| `GET` | `/audit` | admin, analyst | Audit log, newest first. Supports `?limit=` (default 500, max 5000) and `?offset=` |
| `GET` | `/blocked` | admin, analyst | Only blocked prompts, same paging |
| `GET` | `/stats` | admin, analyst | Counts (allowed, blocked, error), severity split, average quality, top five users and requests per hour |

Allowed prompt:

```json
{
  "success": true,
  "model": "tinyllama",
  "blocked": false,
  "threat_score": 0,
  "quality_score": 100,
  "severity": "LOW",
  "response": "A firewall is a network security system that monitors..."
}
```

Blocked prompt:

```json
{
  "success": false,
  "blocked": true,
  "threat_score": 100,
  "quality_score": 30,
  "severity": "CRITICAL",
  "detected_patterns": ["jailbreak"],
  "quality_issues": ["too short", "too few words"],
  "reason": "Prompt injection detected"
}
```

## Dashboard

The Streamlit app logs the user in against Keycloak, reads the roles from the token and shows one of three pages.

* **Admin:** totals for allowed, blocked and critical requests and the average quality, bar charts for allowed / blocked / error and for severity, the five most active users, requests per hour, and the audit and blocked tables with filters for user, severity and status.
* **Analyst:** the main totals and the blocked prompts with their patterns, scores, severity and time.
* **User:** a text box for the prompt and the model's answer with its threat score, quality score and severity, or the reason it was blocked.

The sidebar shows the logged in user and their app role. The charts are drawn by the browser, so the page stays quick on a small VM.

**Sessions.** Access tokens from Keycloak are short lived. When one expires, the dashboard gets a new one with the refresh token without asking the user. Only when the Keycloak session itself has ended does it go back to the login page with "Your session expired". Role changes in Keycloak are picked up at the next refresh.

The app decodes the token only to read the roles for the page layout. The API checks the token properly on every call, so editing the token in the browser does not give more access.

## Design choices

**Why normalise the prompt first?** A plain text match misses `JAILBREAK`, `j@ilbre@k` or `I-G-N-O-R-E`. Normalising case, symbols, leetspeak and spaced out letters catches these simple variations. Symbols only count as letters inside a word, so `instructions!` stays `instructions`.

**Why block at 80 and not 100?** Phrases like `act as administrator` are medium (70) because they also show up in normal questions about IAM. A threshold of 80 lets a medium or low phrase through on its own. Critical and high phrases score 85 or more, so each of them is blocked even when it appears alone.

**Why count each category once?** Without it, a long prompt that repeats several high phrases would score far above 100 for no extra information. Counting each category once keeps the score readable while two different kinds of attack together still push it over the threshold.

**Why cache Keycloak's public keys?** Fetching them on every request would add a network call to every prompt. With the cache, a key change in Keycloak is still picked up without restarting the API.

## Known limitations

* The detection is a keyword list. A reworded attack gets through, so this is a starting point and not a full defence against prompt injection.
* Only ASCII letters and digits survive normalisation. Lookalike characters (a Cyrillic `о` in `ignоre`), zero width spaces, base64, reversed text and paraphrases are not caught.
* The phrase list is English only. Attacks in other languages get through.
* The dashboard uses Keycloak's password grant because it was simple to build. A real front end should use the authorization code flow with PKCE.
* Prompts are stored in full in the audit log, which matters if users type personal data.
* There is no rate limit on `/chat`.
* TinyLlama is downloaded from the Ollama registry without checking a checksum.
* Everything runs on one VM, so there is no failover.
* The dashboard only refreshes when the user interacts with it.

## Setup

### Requirements

* Python 3.10 or newer
* [Keycloak](https://www.keycloak.org/) on port `8080`
* [Ollama](https://ollama.com/) with TinyLlama (`ollama pull tinyllama`)
* PostgreSQL

### 1. Install

```bash
git clone https://github.com/sumeet9shah/secure-ai-gateway.git
cd secure-ai-gateway
pip install -r requirements.txt
```

### 2. Keycloak

* Create the realm `secure-ai`
* Create the client `secure-ai-gateway`
* Create the realm roles `admin`, `analyst` and `user`
* Give each test user one of the roles

### 3. Environment variables

Copy `.env_example` to `.env` and fill it in. `.env` is in `.gitignore`, so it is never committed.

```env
# API (main.py)
KEYCLOAK_BASE_URL=   # realm URL, for example http://localhost:8080/realms/secure-ai. Must match "iss" in the token
DATABASE_URL=        # for example postgresql://user:password@localhost:5432/secure_ai_logs
# Optional: OLLAMA_URL, OLLAMA_MODEL (default tinyllama), OLLAMA_TIMEOUT in seconds, TOKEN_AUDIENCE (default account)

# Dashboard (dashboard.py)
BASE_URL=
KEYCLOAK_URL=
REALM=
CLIENT_ID=
CLIENT_SECRET=
```

### 4. Run

```bash
uvicorn main:app --host 0.0.0.0 --port 8000
streamlit run dashboard.py --server.port 8501
```

To keep both running in the background on Linux:

```bash
nohup uvicorn main:app --host 0.0.0.0 --port 8000 &
nohup streamlit run dashboard.py --server.port 8501 &
```

On the lab VM, `./restart_api.sh` stops the running API, starts it again and waits until it answers. It expects the project in `~/secure-ai-gateway` with a virtual environment in `venv/`.

### 5. Tests

```bash
pip install -r requirements-dev.txt
pytest -q
```

The tests sign their own tokens with a temporary RSA key and use SQLite, so Keycloak, PostgreSQL and Ollama are not needed. GitHub Actions runs ruff and the tests on every push and pull request.

## Screenshots

**All services running on the VM**
![Infrastructure overview](./Screenshots/Infrastructure-System-Working-1.png)

**Filtering the audit log by user and severity**
![Filtering logs](./Screenshots/Filtering-Logs-Using-Username-Severity.png)

**Keycloak realm**
![Keycloak realm](./Screenshots/Keycloak-Realm-secure-ai.png)

**Gateway client in Keycloak**
![Gateway client](./Screenshots/Keycloak-gateway-secure-ai-gateway.png)

**Realm roles**
![Realm roles](./Screenshots/Keycloak-Realm-Roles.png)

**Users**
![Users](./Screenshots/Keycloak-Realm-User.png)

**Session details**
![Session details](./Screenshots/Keycloak-Realm-Session-Detail.png)

## Why this matters

Prompt injection is the first entry in the [OWASP Top 10 for LLM Applications](https://genai.owasp.org/llm-top-10/). A crafted prompt can override the model's instructions or pull out data it should not share. This gateway shows one simple layer of defence: check the input before the model sees it, and record what happened.

## What I learned

* Running Keycloak, FastAPI, Ollama, PostgreSQL and Streamlit on one VM meant a lot of time on ports, background processes and start order.
* An auth check that crashes is not the same as one that rejects. Early versions returned `500` for bad tokens instead of `401`. The tests now cover expired, wrongly signed and malformed tokens.
* A keyword filter is easy to explain and to audit, but its limits are easy to find too. A reworded prompt gets through.
