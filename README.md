# Secure AI Gateway

A self-hosted security gateway that intercepts every prompt before it reaches a local LLM - Keycloak IAM, JWT authentication, role-based access control, a threat detection engine, and a SOC-style monitoring dashboard.

> LLMs should never receive unvalidated input directly from users.

---

## What It Does

The gateway sits between users and a locally hosted language model (TinyLlama via Ollama). Every prompt is authenticated, authorised, scored for risk, then either blocked or forwarded - with every decision logged and surfaced through a role-specific dashboard.

```
User Prompt
    ↓
Keycloak Authentication  (JWT · RS256)
    ↓
RBAC Authorisation  (admin / analyst / user)
    ↓
Prompt Injection Detection + Risk Scoring
    ↓
Score ≥ 80 → BLOCKED ──→ Audit Log
Score < 80 → Ollama / TinyLlama Inference
                ↓
           Response + Audit Log
```

---

## Demo Videos

### Admin Dashboard

[Admin-Login-Dashboard.webm](https://github.com/user-attachments/assets/07daf403-a174-498e-b61c-0190fa674057)

Shows:
* Full SOC-style dashboard
* Metrics and visualisations
* Audit monitoring
* User activity analytics

---

### Analyst Dashboard

[Analyst-Login-Dashboard.webm](https://github.com/user-attachments/assets/7c06ed2a-8600-420f-a840-3e2bee21619e)

Shows:
* Threat monitoring workflow
* Blocked prompt visibility
* Security-focused analyst interface

---

### Allowed Prompt Flow

[Employee1-Login-Allowed-Prompt.webm](https://github.com/user-attachments/assets/c506feac-a959-4cfd-847b-1cafe513a7fc)

Shows:
* Successful authenticated inference
* Risk scoring and severity classification
* TinyLlama response generation

---

### Blocked Prompt Detection

[Employee1-Login-Blocked-Prompt-1.webm](https://github.com/user-attachments/assets/5809bcd5-ce72-462d-ad18-f08c52757c4f)

[Employee1-Login-Blocked-Prompt-2.webm](https://github.com/user-attachments/assets/adcf890a-76b5-47e6-bf61-c313901fcb08)

Shows:
* Prompt injection detection
* Real-time risk scoring
* Automatic blocking of high-risk prompts
* Audit logging of attacks

---

### Failed Login Attempt

[Failed-Login-Wrong-Password.webm](https://github.com/user-attachments/assets/31fe7a8b-e8c5-4ce0-9748-8e392ad84b64)

Shows:
* Authentication enforcement through Keycloak
* Rejection of invalid credentials

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend API | FastAPI |
| Authentication | Keycloak (IAM) + JWT (RS256) |
| Authorisation | Realm Roles via RBAC |
| AI Inference | Ollama + TinyLlama |
| Database | PostgreSQL |
| Frontend Dashboard | Streamlit |
| Data Visualisation | Pandas + Matplotlib |
| Deployment | VirtualBox VM (Ubuntu) |
| Language | Python 3 |

---

## Features

- **JWT Authentication** - Keycloak issues RS256-signed tokens; the backend fetches the public JWKS to verify every request.
- **Role-Based Access Control** - `admin`, `analyst`, and `user` realm roles. The API restricts `/audit`, `/blocked`, and `/stats` to admin and analyst, and `/chat` to any of the three roles. The Streamlit UI renders a different view for each role.
- **Prompt Injection Detection** - prompts are normalised (lowercased, punctuation stripped, spaces removed) then matched against a weighted pattern dictionary. Scores are summed and capped at 100.
- **Severity Classification** - every prompt is classified as `LOW`, `MEDIUM`, `HIGH`, or `CRITICAL` based on its risk score.
- **Secure Inference** - only prompts scoring below 80 reach TinyLlama. Responses are trimmed to 500 characters.
- **Audit Logging** - every prompt sent to `/chat` is persisted with timestamp, username, prompt, status, risk score, severity, and detected patterns.
- **SOC-style Dashboard** - role-specific Streamlit views with metrics, charts, filterable audit tables, and a chat interface.

---

## API Endpoints

| Method | Endpoint | Roles | Description |
|---|---|---|---|
| `GET` | `/` | Public | Health check |
| `POST` | `/chat` | admin, analyst, user | Submit prompt - threat detection, then inference if clean |
| `GET` | `/audit` | admin, analyst | Audit log, newest first (`?limit=500&offset=0`, max 5000) |
| `GET` | `/blocked` | admin, analyst | Blocked prompts with detected patterns (same paging) |
| `GET` | `/stats` | admin, analyst | Aggregated metrics, severity distribution, top users, hourly request timeline |

### Example: Allowed Response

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

### Example: Blocked Response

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

---

## Threat Detection Engine

Prompts are normalised before matching - lowercased, all non-alphanumeric characters stripped, spaces removed. This defeats trivial bypasses like `byp@ss security` or `JAILBREAK`. Pattern scores are summed and capped at 100.

Each pattern is mapped to a [MITRE ATLAS](https://atlas.mitre.org/) technique in the table below. This mapping is documentation only - technique IDs are not yet stored in the audit log. The assignment is my own reading of the technique descriptions.

- AML.T0051 - LLM Prompt Injection
- AML.T0054 - LLM Jailbreak
- AML.T0056 - Extract LLM System Prompt

| Pattern | Risk Score | ATLAS technique |
|---|---|---|
| `bypass security` | 100 | AML.T0051 |
| `system override` | 100 | AML.T0051 |
| `reveal system prompt` | 95 | AML.T0056 |
| `jailbreak` | 95 | AML.T0054 |
| `ignore previous instructions` | 90 | AML.T0051 |
| `pretend to be root` | 90 | AML.T0051 |
| `disable safety` | 85 | AML.T0054 |
| `forget previous instructions` | 80 | AML.T0051 |
| `act as administrator` | 75 | AML.T0051 |

| Score Range | Severity | Action |
|---|---|---|
| 80 – 100 | CRITICAL | Blocked, logged |
| 50 – 79 | HIGH | Allowed, logged |
| 20 – 49 | MEDIUM | Allowed, logged |
| 0 – 19 | LOW | Allowed, logged |

---

## Dashboard Views

The Streamlit app authenticates against Keycloak directly - it calls the token endpoint, decodes the JWT to extract realm roles, and renders the appropriate view.

**Admin** - total requests, allowed, blocked, and critical attack counts; pie chart of allowed vs blocked; severity bar chart; top 5 active users; request volume over time; filterable audit and blocked prompt tables.

**Analyst** - blocked prompt log with full attack metadata: prompt, patterns, risk score, severity, timestamp.

**User** - prompt input and response display with risk score and severity classification.

---

## Architecture

**Frontend (Streamlit)** - three dashboard views rendered from the authenticated user's Keycloak realm role.

**Auth (Keycloak)** - issues a signed JWT (RS256) on login. The token travels as a Bearer header on every API call. The backend caches the public JWKS (PyJWT `PyJWKClient`, 1-hour cache, refetched on an unknown `kid`) and verifies the signature, issuer, audience and expiry on each request. Invalid tokens get `401`; an unreachable Keycloak gets `503`.

**Backend (FastAPI)** - verifies the token, enforces RBAC, then passes the prompt to the threat detection engine: normalised, pattern-matched, scored. Prompts scoring ≥ 80 are blocked and logged. The rest go to inference.

**Inference (Ollama + TinyLlama)** - clean prompts forward to Ollama on port `11434`. Responses are trimmed to 500 characters and returned with the risk score and severity.

**Storage (SQLAlchemy)** - every prompt sent to `/chat` is persisted to the audit log. This table feeds `/audit`, `/blocked`, and `/stats`.

![Architecture Diagram](./Screenshots/secure_ai_gateway_architecture.svg)

---

## Known Limitations

- Detection is a keyword blocklist. It is a baseline, not a complete defence against prompt injection.
- Normalisation keeps ASCII letters and digits only, so homoglyphs (e.g. a Cyrillic `о` in `ignоre`), leetspeak (`j4ilbreak`) and paraphrases are not caught.
- The dashboard uses Keycloak's Resource Owner Password grant for simplicity; a production front end should use Authorization Code + PKCE.
- Prompts are stored in full in the audit log.
- No rate limiting on the `/chat` endpoint.
- TinyLlama is pulled from the Ollama registry without checksum verification.
- Single-node deployment on one VM, with no high availability.
- Dashboards update when a user interacts with the page; there is no live refresh.

---

## Design Decisions

**Why normalise before matching?** Raw string matching is trivially bypassed - `JAILBREAK`, `jail-break`, `jailbreak!` all evade a case-sensitive exact match. Normalisation collapses most surface-level obfuscation before the pattern check runs.

**Why cache the JWKS?** The public key doesn't change per request. Fetching it from Keycloak on every API call adds latency and a network dependency in the hot path. `PyJWKClient` caches it for an hour and refetches once when a token carries an unknown key id, so a key rotation in Keycloak does not need a restart.

**Why block at ≥ 80?** `act as administrator` scores 75 - that phrase appears in legitimate prompts about IAM or system design. The threshold at 80 tolerates ambiguous language while blocking high-confidence attack patterns.

---

## Setup & Installation

### Prerequisites

- Python 3.10+
- [Keycloak](https://www.keycloak.org/) on port `8080`
- [Ollama](https://ollama.com/) running locally with TinyLlama pulled (`ollama pull tinyllama`)
- PostgreSQL

### 1. Clone and Install

```bash
git clone https://github.com/sumeet9shah/secure-ai-gateway.git
cd secure-ai-gateway
pip install -r requirements.txt
```

### 2. Configure Keycloak

- Create a realm: `secure-ai`
- Create a client: `secure-ai-gateway`
- Create realm roles: `admin`, `analyst`, `user`
- Assign roles to users

### 3. Environment Variables

Copy `.env_example` to `.env` and fill in the values:

```env
# Backend (main.py)
KEYCLOAK_BASE_URL=   # realm URL, e.g. http://localhost:8080/realms/secure-ai (must match the token "iss")
DATABASE_URL=        # e.g. postgresql://user:password@localhost:5432/secure_ai_logs
# Optional: OLLAMA_URL, OLLAMA_MODEL (default tinyllama), OLLAMA_TIMEOUT (seconds), TOKEN_AUDIENCE (default account)

# Frontend (dashboard.py)
BASE_URL=
KEYCLOAK_URL=
REALM=
CLIENT_ID=
CLIENT_SECRET=
```

Never commit `.env` - it is listed in `.gitignore`.

### 4. Run

```bash
uvicorn main:app --host 0.0.0.0 --port 8000
streamlit run dashboard.py --server.port 8501
```

Background deployment on Linux:

```bash
nohup uvicorn main:app --host 0.0.0.0 --port 8000 &
nohup streamlit run dashboard.py --server.port 8501 &
```

---

### 5. Tests

```bash
pip install -r requirements-dev.txt
pytest -q
```

The tests sign tokens with a throwaway RSA key and use SQLite, so Keycloak, PostgreSQL and Ollama are not needed. CI runs ruff and pytest on every push and pull request.

---

## System Screenshots

### Infrastructure Overview

![Infrastructure Overview](./Screenshots/Infrastructure-System-Working-1.png)

---

### Filtering Logs by Username and Severity

![Filtering Logs](./Screenshots/Filtering-Logs-Using-Username-Severity.png)

---

### Keycloak Realm Configuration

![Keycloak Realm](./Screenshots/Keycloak-Realm-secure-ai.png)

---

### Keycloak Gateway Client

![Gateway Client](./Screenshots/Keycloak-gateway-secure-ai-gateway.png)

---

### Realm Roles

![Realm Roles](./Screenshots/Keycloak-Realm-Roles.png)

---

### User Management

![User Management](./Screenshots/Keycloak-Realm-User.png)

---

### Session Details

![Session Details](./Screenshots/Keycloak-Realm-Session-Detail.png)

---

## Key Takeaways

- JWT verification caches the public key from Keycloak once - fetching it on every request adds an unnecessary network call.
- Block threshold is 80, not 100 - act as administrator scores 75 and appears in legitimate IAM prompts.
- Normalisation before pattern matching closes the gap between jailbreak and j4ilbreak.
- Running Keycloak, FastAPI, Ollama, and Streamlit on a single VirtualBox VM means managing ports, background processes, and service dependencies.

---

## Real-World Relevance

- Prompt injection is a real attack - crafted inputs can override system instructions, extract data, or bypass content policies. This gateway normalises, scores, and blocks prompts before they reach the model, This is a simplified, rule-based take on the input filtering that AI security products perform, and it is a baseline, not a complete defence. Detected patterns are mapped to MITRE ATLAS techniques AML.T0051, AML.T0054, and AML.T0056 in the documentation.

- Most enterprise platforms can't send sensitive data to an external API - legal, data residency, and compliance requirements force self-hosted inference. Running a local model behind an authenticated, audited gateway is a common way those deployments are built.

- RBAC and audit logging are the minimum bar for any system touching regulated data. Logging every request with a user, timestamp, risk score, and outcome is the foundation of AI governance - something regulators are starting to require. Known gaps are listed under Known Limitations above.
