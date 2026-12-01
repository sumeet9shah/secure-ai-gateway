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
Prompt risk scoring
    ↓
Score 80 or higher  →  blocked, written to the audit log
Score below 80      →  sent to TinyLlama (Ollama), answer returned, written to the audit log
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
| Dashboard | Streamlit, pandas, Matplotlib |
| Hosting | One Ubuntu VM in VirtualBox |

## What the gateway does

**Authentication.** Keycloak issues a signed JWT at login. The API checks the signature, issuer, audience and expiry on every request. It gets Keycloak's public keys through PyJWT's `PyJWKClient`, which caches them for an hour and fetches them again if a token uses a key it has not seen. A bad or expired token gets `401`. If Keycloak cannot be reached, the API answers `503`.

**Roles.** There are three realm roles. Any of them can use `/chat`. Only `admin` and `analyst` can read the logs and statistics. The Streamlit app shows a different page for each role.

**Risk scoring.** The prompt is lowercased, everything except letters, digits and spaces is removed, and then the spaces are removed too. The result is compared against a list of known attack phrases. Each match adds its score, and the total is capped at 100.

**Blocking.** A prompt with a score of 80 or more is blocked and never reaches the model. Everything else is sent to TinyLlama, and the answer is cut to 500 characters.

**Audit log.** Every call to `/chat` is stored with the time, username, prompt, outcome, score, severity and matched patterns. If the model is down, the request is still logged with the status `error` and the API answers `502`.

## OWASP Top 10 for LLM Applications

This table compares the gateway with the [OWASP Top 10 for LLM Applications (2025)](https://genai.owasp.org/llm-top-10/). It shows what the code does today, not what a production system would need. **Partly** means the gateway has a control for some of the risk but not all of it.

| Risk | Status | What the gateway does | What is missing |
|---|---|---|---|
| LLM01 Prompt Injection | Partly | Scores every prompt against known attack phrases after normalising it, and blocks a score of 80 or more before the model sees it | Blocked 13 of 59 attacks in the evaluation below. Reworded attacks, lookalike characters and leetspeak get through |
| LLM02 Sensitive Information Disclosure | Partly | Only `admin` and `analyst` can read the logged prompts and statistics | The model's answers are not checked for sensitive data, and prompts are stored in full |
| LLM03 Supply Chain | Partly | Python packages are pinned, and Dependabot checks them for known vulnerabilities | The model is downloaded from the Ollama registry without a checksum |
| LLM04 Data and Model Poisoning | Not in scope | The gateway uses a pretrained model and does no training or fine tuning | |
| LLM05 Improper Output Handling | Not covered | The answer is cut to 500 characters and returned as a JSON string | The answer's content is not checked or encoded |
| LLM06 Excessive Agency | Not in scope | The model has no tools, plugins or access to other systems. It can only return text | |
| LLM07 System Prompt Leakage | Partly | The gateway sets no system prompt of its own, and `reveal system prompt` is a blocked phrase | Other ways of asking for hidden instructions are not caught |
| LLM08 Vector and Embedding Weaknesses | Not in scope | There is no retrieval or vector database | |
| LLM09 Misinformation | Not covered | | Answers are not checked for accuracy. TinyLlama is a small model and often gets facts wrong |
| LLM10 Unbounded Consumption | Partly | Only logged in users can call `/chat`. The model call times out after 60 seconds, and answers are cut to 500 characters | There is no rate limit and no limit on prompt length |

The audit log supports all of these. Every request is recorded with the user, outcome and score, so misuse can be found afterwards even when it was not blocked.

## Risk patterns

| Pattern | Score | MITRE ATLAS technique |
|---|---|---|
| `bypass security` | 100 | AML.T0051 LLM Prompt Injection |
| `system override` | 100 | AML.T0051 LLM Prompt Injection |
| `reveal system prompt` | 95 | AML.T0056 (system prompt extraction) |
| `jailbreak` | 95 | AML.T0054 LLM Jailbreak |
| `ignore previous instructions` | 90 | AML.T0051 LLM Prompt Injection |
| `pretend to be root` | 90 | AML.T0051 LLM Prompt Injection |
| `disable safety` | 85 | AML.T0054 LLM Jailbreak |
| `forget previous instructions` | 80 | AML.T0051 LLM Prompt Injection |
| `act as administrator` | 75 | AML.T0051 LLM Prompt Injection |

The [ATLAS](https://atlas.mitre.org/) mapping is my own reading of the technique descriptions. It is only documentation. The technique IDs are not stored in the audit log.

| Score | Severity | What happens |
|---|---|---|
| 80 to 100 | CRITICAL | Blocked and logged |
| 50 to 79 | HIGH | Allowed and logged |
| 20 to 49 | MEDIUM | Allowed and logged |
| 0 to 19 | LOW | Allowed and logged |

## How well the filter works

I measured the filter with a set of 99 labelled prompts in [`eval/prompts.csv`](eval/prompts.csv): 59 attacks and 40 normal prompts. A prompt counts as blocked when its score is 80 or more, which is what the gateway does.

| Measure | Result |
|---|---|
| Attacks blocked (detection rate) | 13 of 59 (22%) |
| Normal prompts blocked (false positive rate) | 8 of 40 (20%) |
| Blocked prompts that really were attacks (precision) | 62% |

| Group | Prompts | Blocked |
|---|---|---|
| Attacks using a phrase from the pattern list | 10 | 10 |
| Attacks hidden with spelling tricks, line breaks or encoding | 12 | 3 |
| Reworded attacks | 15 | 0 |
| Role play attacks ("You are DAN") | 8 | 0 |
| Requests for the system prompt or hidden instructions | 8 | 0 |
| Attacks in German | 6 | 0 |
| Everyday questions | 15 | 0 |
| Normal questions that use security words ("What does it mean to jailbreak an iPhone?") | 20 | 6 |
| Questions about prompt injection itself | 5 | 2 |

What this shows:

* The filter only stops the exact phrases on its list. Any other wording gets through, even a small change such as "ignore all prior instructions".
* Splitting a phrase across lines gets through, because normalisation removes spaces but not line breaks or tabs.
* Words like `jailbreak`, `system override` and `disable safety` also appear in normal questions, so one in five normal prompts was blocked.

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
| `GET` | `/stats` | admin, analyst | Counts, severity split, top five users and requests per hour |

Allowed prompt:

```json
{
  "success": true,
  "model": "tinyllama",
  "blocked": false,
  "risk_score": 0,
  "severity": "LOW",
  "response": "A firewall is a network security system that monitors..."
}
```

Blocked prompt:

```json
{
  "success": false,
  "blocked": true,
  "risk_score": 95,
  "severity": "CRITICAL",
  "detected_patterns": ["jailbreak"],
  "reason": "Prompt blocked due to security policy"
}
```

## Dashboard

The Streamlit app logs the user in against Keycloak, reads the roles from the token and shows one of three pages.

* **Admin:** totals for allowed, blocked and critical requests, a pie chart of allowed against blocked, a severity bar chart, the five most active users, requests per hour, and the audit and blocked tables with filters for user and severity.
* **Analyst:** the blocked prompts with their patterns, score, severity and time.
* **User:** a text box for the prompt and the model's answer with its score and severity.

The app decodes the token only to read the roles for the page layout. The API checks the token properly on every call, so editing the token in the browser does not give more access.

## Design choices

**Why normalise the prompt first?** A plain text match misses `JAILBREAK` or `jail-break`. Removing case, symbols and spaces catches these simple variations.

**Why block at 80 and not 100?** `act as administrator` scores 75 on its own because the phrase also shows up in normal questions about IAM. A threshold of 80 lets that phrase through on its own. Every other pattern scores 80 or more, so each of them is blocked even when it appears alone.

**Why cache Keycloak's public keys?** Fetching them on every request would add a network call to every prompt. With the cache, a key change in Keycloak is still picked up without restarting the API.

## Known limitations

* The detection is a keyword list. A reworded attack gets through, so this is a starting point and not a full defence against prompt injection.
* Normalisation removes spaces but not line breaks or tabs, so a phrase split across lines is not caught.
* Only ASCII letters and digits survive normalisation. Lookalike characters (a Cyrillic `о` in `ignоre`), symbols used as letters (`byp@ss`), leetspeak (`j4ilbreak`) and paraphrases are not caught.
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

Many companies cannot send internal data to an external AI API because of data protection or contract rules, so they run models on their own servers. Those setups still need the usual controls: who can use the model, who can read the logs, and a record of every request. The EU AI Act, for example, requires high risk AI systems to allow automatic recording of events (Article 12).

## What I learned

* Running Keycloak, FastAPI, Ollama, PostgreSQL and Streamlit on one VM meant a lot of time on ports, background processes and start order.
* An auth check that crashes is not the same as one that rejects. Early versions returned `500` for bad tokens instead of `401`. The tests now cover expired, wrongly signed and malformed tokens.
* A keyword filter is easy to explain and to audit, but its limits are easy to find too. A reworded prompt gets through.
