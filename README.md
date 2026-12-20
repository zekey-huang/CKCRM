# CKCRM — CleanKars CRM

**Author:** Zekey Huang
**Status:** MVP, live on Render · **Stack:** Python 3 · Flask 3.1 · Jinja2 · gspread 6 · Google Sheets API v4 / Drive API v3 · Typeform · Zapier · Gunicorn · Render

CKCRM is a lead-pipeline dashboard built for **CleanKars**, a car care (detailing / ceramic coating) business, and it is the **first client deployment of [Relay](#relationship-to-relay)**, a CRM for local, client-based service businesses. It pulls inbound leads from a Typeform → Zapier → Google Sheets pipeline into one operator dashboard. From there the business can see every lead, group them by pipeline stage, sort by name or submission time, and add walk-in/phone leads by hand. Those manual entries are written back to the same sheet.

Google Sheets is the system of record on purpose. The business owner can still read and edit the data in a tool they already know, and the Flask app sits on top as a read/write view.

**More docs:** [Architecture reference](docs/ARCHITECTURE.md) (request flow, data model, routes, modules) · [Changelog](CHANGELOG.md)

---

## Table of Contents

1. [Architecture](#architecture)
2. [Codebase Layout](#codebase-layout)
3. [Configuration & Secrets](#configuration--secrets)
4. [Running Locally](#running-locally)
5. [Deployment](#deployment)
6. [Testing](#testing)
7. [Performance Characteristics](#performance-characteristics)
8. [Security Considerations](#security-considerations)
9. [Roadmap](#roadmap)
10. [Relationship to Relay](#relationship-to-relay)

---

## Architecture

```mermaid
flowchart LR
    FL["Flask app<br/>(Gunicorn on Render)"]
    GS[("Google Sheet<br/>'MVP CRM Tracker' · sheet1")]

    subgraph Intake
        TF["Typeform<br/>lead form"] -->|new entry trigger| ZP["Zapier Zap"]
        OP["Operator<br/>Add Client form"]
    end

    OP -->|"POST /"| FL
    ZP -->|append row| GS
    FL -->|"gspread · values.append"| GS
    GS -->|"gspread · get_all_records"| FL
    FL -->|"server-rendered HTML (Jinja2)"| BR["Browser dashboard"]
```

| Layer | Technology | Responsibility |
|---|---|---|
| Lead capture | Typeform | Public intake form (name, email, phone, make/model, services, message) |
| Integration | Zapier | Maps each Typeform response to a new row in the tracker sheet |
| System of record | Google Sheets (`MVP CRM Tracker`, first worksheet) | Persistent store; also hand-edited by the business (e.g., `Status`) |
| Data access | `gspread` 6.2 + `google-auth` service account | Authenticated reads (`get_all_records`) and writes (`append_row`), both keyed by header name |
| Application | Flask 3.1 app factory + one Blueprint | Routing, form handling, transform → group → sort pipeline |
| Presentation | Jinja2 templates + inline CSS | Server-rendered flat and grouped tables; no client-side JS framework |
| Runtime | Gunicorn (WSGI) on Render | Production process; secrets supplied via environment variables |

There is no separate database, ORM, cache, or background worker. Every page load is a live read-through to Google Sheets, so the sheet and the dashboard never drift apart. The cost of that choice is latency (see [Performance](#performance-characteristics)).

For the step-by-step request flow, the sheet schema, routes and module details, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## Codebase Layout

```
CKCRM/
├── run.py                        # Entrypoint: load_dotenv() → create_app(); exposes `app` for Gunicorn
├── requirements.txt              # Fully pinned dependency set
├── CHANGELOG.md                  # Build log
├── docs/
│   └── ARCHITECTURE.md           # Request flow, data model, routes, module reference
├── app/
│   ├── __init__.py               # create_app() factory; points template_folder at ../templates
│   ├── routes/
│   │   └── dashboard.py          # `views` Blueprint: GET/POST "/"
│   └── services/
│       ├── gspread_client.py     # base64 env creds → gspread.Client
│       ├── data_loader.py        # Sheet I/O: get_worksheet, get_sheet_records, load_clients, append_new_client
│       ├── transformers.py       # STAGES; row → client dict; stage grouping
│       └── sort_utils.py         # Type-safe sort over client dicts
├── templates/
│   ├── dashboard.html            # Page shell, styles, add-client form, Group By menu
│   └── components/
│       ├── table_header.html     # sort_link(column, label) macro
│       ├── flat_table.html       # Single table, includes Stage column
│       ├── grouped_table.html    # One table per non-empty stage, Stage column hidden
│       └── client_row.html       # <tr> partial; conditional Stage cell via `show_stage`
└── tests/
    ├── test_data.py              # Service layer: credentials, sheet I/O, transforms, grouping, sorting
    └── test_routes.py            # Flask route: sort links, stage order, form options
```

The layering is **routes → services → gspread**. Routes never touch gspread directly, and services never touch Flask, so the service layer can be unit-tested without an app context.

---

## Configuration & Secrets

| Variable | Required | Description |
|---|---|---|
| `GOOGLE_CREDENTIALS` | yes | Base64 of the Google Cloud service-account key JSON |

`.env` is loaded by `python-dotenv` in `run.py`. Both `.env` and `*.json` are git-ignored, so raw key files can't be committed by accident.

**Google Cloud setup**

1. Create a GCP project and enable **both** the **Google Sheets API** and the **Google Drive API**. Drive is required because `gc.open(title)` resolves the title to an ID through Drive `files.list`.
2. Create a service account and generate a JSON key.
3. Share the `MVP CRM Tracker` spreadsheet with the service account's `client_email` as **Editor**.
4. Encode the key:

```bash
# macOS
base64 -i service-account.json | tr -d '\n'
# Linux
base64 -w0 service-account.json
```

---

## Running Locally

Requires Python 3.9+ (Flask 3.1).

```bash
git clone https://github.com/zekey-huang/CKCRM.git
cd CKCRM
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

echo "GOOGLE_CREDENTIALS=<base64 string>" > .env
python run.py                      # Flask dev server, debug=True → http://127.0.0.1:5000
```

Production-equivalent locally:

```bash
gunicorn run:app
```

**Demo walkthrough**

1. Submit the Typeform, or add a row directly to the tracker sheet (the sheet has protected ranges, so Sheets will warn before edits).
2. Load the dashboard and hit **Refresh**. The new row appears; there's no caching layer to invalidate.
3. Hover **Group By** → **Stage** to split into per-stage tables, or **None** to return to the flat list.
4. Click the **Name** / **Time** headers to sort; click again to reverse.
5. Use **Add New Client**. The row is appended to the sheet, and you're redirected back to the same view.

---

## Deployment

Deployed as a **Render Web Service**:

| Setting | Value |
|---|---|
| Build | `pip install -r requirements.txt` |
| Start | `gunicorn run:app` (WSGI callable `app` in `run.py`) |
| Env | `GOOGLE_CREDENTIALS` |

The repo has no `render.yaml`/`Procfile`, so service configuration lives in the Render dashboard. Because the app is stateless (all state lives in Google Sheets), it can scale horizontally across Gunicorn workers or instances without coordination.

Live MVP: <https://ckcrm.onrender.com/>

---

## Testing

```bash
python -m unittest discover -s tests -v
```

14 tests, all using `unittest` + `unittest.mock`. No network or real credentials are needed.

| File | Covers | Technique |
|---|---|---|
| `tests/test_data.py` | Base64 credential decoding; sheet reads (strings only); header-keyed writes with shuffled columns; default stage; row → client transform (blank `Status`, `Source` column); stage grouping and order; case-insensitive name sort; time sort with unparseable values | `patch.dict(os.environ)`, `patch` on gspread entry points, `MagicMock` client → spreadsheet → worksheet chains |
| `tests/test_routes.py` | Sort links toggle to `desc`; sort links keep `group_by=stage`; grouped tables render in pipeline order; form offers every stage | Flask `test_client()` with `load_clients` patched to sample data |

Not yet covered: `POST /` end to end, and template layout.

---

## Performance Characteristics

Each `GET /` makes about **5 sequential HTTPS round-trips to Google** before rendering:

| # | Call | Cause |
|---|---|---|
| 1 | OAuth2 token exchange | New `Credentials` object per request; no token reuse |
| 2 | Drive `files.list` | `open()` by title instead of by key |
| 3 | Sheets `spreadsheets.get` | `Spreadsheet.__init__` fetches metadata |
| 4 | Sheets `spreadsheets.get` | `.sheet1` → `get_worksheet(0)` fetches metadata again |
| 5 | Sheets `values.get` | Full-sheet read in `get_all_records()` |

A `POST /` does the same setup, reads the header row, calls `values.append`, then redirects into a full `GET`, so roughly **11 round-trips per added client**.

In-process work is cheap: O(n) transform, O(n) grouping, O(n log n) sort. Latency is dominated by network I/O, and the payload grows linearly because every request reads the entire sheet. Every request also counts against Google API per-minute quotas.

Optimization path, in order of payoff:

1. Build the gspread client **once at module scope**. google-auth caches the token and refreshes it automatically, which removes call #1.
2. Use `open_by_key(SPREADSHEET_ID)` (removes #2, and removes the need for the Drive scope) and keep the `Worksheet` handle (removes #3–4).
3. Add a short TTL cache around `load_clients()` and invalidate it on `POST`. `cachetools` is already installed as a `google-auth` dependency.

---

## Security Considerations

- **No authentication.** The dashboard URL renders lead PII (names, emails, phone numbers) to anyone who has it. Before wider rollout, add at least HTTP Basic Auth or Flask-Login.
- **Unauthenticated writes.** `POST /` has no CSRF token (Flask-WTF), no rate limiting, and no server-side validation (`required` is enforced only by the browser), so anyone can append rows to the client's sheet.
- **Formula injection is mitigated.** `append_row` uses `valueInputOption=RAW`, so input like `=IMPORTXML(...)` is stored as literal text and never evaluated by Sheets.
- **XSS is mitigated.** Flask enables Jinja2 autoescaping for `.html` templates, so lead fields are escaped. `|safe` is applied only to `sort_link` output, which is built from static labels.
- **Over-scoped service account.** gspread's default scopes include full `drive`, which grants access to any file shared with the service account. Switching to `open_by_key` lets the app run with only `spreadsheets` scope.
- **Secrets.** Credentials live only in env vars. `.env` and `*.json` are git-ignored.

---

## Roadmap

- [x] Fix order of group stage
- [x] Fix sort functionality (descending sort; sorting inside the grouped view)
- [ ] Standardize datetime format ([#1](https://github.com/zekey-huang/CKCRM/issues/1)); phone numbers are now kept as text but not yet formatted
- [ ] Add a `Source` column to the tracker sheet (the code already reads and writes it), so manual vs. Typeform leads are tracked
- [ ] Stable client ID ([#2](https://github.com/zekey-huang/CKCRM/issues/2)), a prerequisite for the next item
- [ ] Drag-and-drop between stages that writes back to Sheets
- [ ] Fix format of the sort buttons on Name and Time
- [ ] Selectable service dropdown on the add-client form
- [ ] Top bar: clients list, group-by-stage, actions stream
- [ ] Compact client row (name, number, email, stage) that links to a client detail page
- [ ] Copy-to-clipboard next to each email and phone number
- [ ] One-click follow-up email to a lead
- [ ] Auto-notify the team when a new lead arrives; auto-email the lead
- [ ] Additional intake sources beyond Typeform

---

## Relationship to Relay

**CleanKars is Relay's first client, and CKCRM is the first production build of what became Relay.** Relay is a CRM for local, client-based service businesses. Since CleanKars, the same pattern has carried over to fitness coaches and piano/music teachers.

CKCRM proved out the core loop that every Relay customer shares:

```
capture a lead ──▶ single system of record ──▶ pipeline state ──▶ operator dashboard ──▶ follow-up
```

Because it was built for one business, CKCRM hard-codes much of what Relay has to generalize:

| CKCRM (single client) | Lesson carried into Relay |
|---|---|
| Schema implied by Typeform question text (`"Enter your number"`) and reshaped as features were added | **Design the data model first.** From the 7/10/25 log: *"data structure was not designed first, so new features constantly break or need readjustment to data structure."* The app owns its canonical model, and intake sources map into it. |
| Google Sheets as the database: no types, constraints, or primary keys | A real datastore with stable IDs, typed fields, and constraints, so records can be **updated**, not just appended |
| Stage was free text defined in two places that drifted apart (now one `STAGES` constant, but still free text in the sheet) | Status is an explicit enum with defined semantics, owned in one place |
| Vertical-specific field (`car_model`), one hard-coded sheet, one tenant | Per-business configuration and multi-tenancy |
| Pipeline ends at "Closed" (pre-sale only) | Extends past the sale into **service delivery** |
| No auth; one shared view | Provider accounts, plus client-side accounts |
| Source attribution hard-coded to Typeform | Source is a first-class field |

CKCRM stays in this repo as the reference implementation of Relay's first deployment.
