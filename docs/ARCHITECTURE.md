# CKCRM Architecture

Technical reference for CKCRM. For the overview, setup and deployment, see the [README](../README.md).

1. [Request Lifecycle](#request-lifecycle)
2. [Data Model](#data-model)
3. [HTTP Interface](#http-interface)
4. [Module Reference](#module-reference)

---

## Request Lifecycle

### Read path: `GET /`

```mermaid
sequenceDiagram
    participant B as Browser
    participant F as Flask · views.dashboard
    participant O as oauth2.googleapis.com
    participant D as Drive API v3
    participant S as Sheets API v4

    B->>F: GET /?group_by=stage&sort=name&order=asc
    F->>O: JWT-bearer token exchange (fresh Credentials each call)
    F->>D: files.list (resolve title "MVP CRM Tracker" → spreadsheet ID)
    F->>S: spreadsheets.get (metadata, Spreadsheet.__init__)
    F->>S: spreadsheets.get (metadata, .sheet1 → get_worksheet(0))
    F->>S: values.get (entire first worksheet)
    Note over F: transform_row_to_client (per row)<br/>group_clients_by_stage (if grouped)<br/>sort_clients (per group or flat)
    F-->>B: 200 text/html (dashboard.html)
```

1. `load_clients()` → `get_sheet_records()` → `get_worksheet()` builds a new gspread client from `GOOGLE_CREDENTIALS`, opens the spreadsheet **by title**, and takes `sheet1`. `get_all_records(numericise_ignore=["all"])` returns `list[dict]` keyed by the header row (row 1), with every cell kept as a string.
2. Each raw row goes through `transform_row_to_client()`, which maps the Typeform question-text headers to a normalized snake_case client dict.
3. If `group_by=stage`, clients are bucketed into an insertion-ordered `dict[stage, list[client]]` and each bucket is sorted on its own (default key `submitted_at`).
4. Otherwise the flat list is sorted only if `?sort=` is present. With no sort, the original sheet order is kept, which is append order and therefore roughly chronological.
5. `dashboard.html` renders either `components/flat_table.html` or `components/grouped_table.html`. Both reuse `components/client_row.html`.

### Write path: `POST /`

1. The form fields (`name`, `email`, `phone`, `car_model`, `service`, `stage`) are read from `request.form`.
2. The server stamps `Submitted At` with `datetime.now().strftime("%Y-%m-%d %H:%M:%S")` (naive, server-local time) and sets `Source = "Manual"`.
3. `append_new_client()` opens the worksheet, reads the **header row** (`row_values(1)`), and builds the new row by header name:
   - each header gets the matching value, or `""` if there is none (e.g. `Message`, `Token`)
   - keys with no matching column are skipped (e.g. `Source`, until the sheet has that column)
   - a missing or blank `Status` becomes `"New Lead"`
4. `worksheet.append_row(row)` writes it (Sheets `values.append`, `valueInputOption=RAW`).
5. The handler follows **Post/Redirect/Get**. The form has no `action`, so it posts to the current URL including its query string. If that query string contains `group_by=stage`, the 302 redirect keeps the grouped view. Sort parameters are not carried over.

A `POST` makes 6 Google calls (token, `files.list`, 2× `spreadsheets.get`, `values.get` for the header row, `values.append`), then the redirect triggers a full `GET`, so roughly **11 round-trips per added client**.

---

## Data Model

### Sheet schema (the storage contract)

The tracker's columns come from the Zapier → Sheets mapping. Both reads and writes are **keyed by header name**, so the header strings below are the contract. Column order doesn't matter.

| Header (exact string) | Written by Zapier | Written by the dashboard | Read into |
|---|---|---|---|
| `Name` | ✓ | `name` | `name` |
| `Email` | ✓ | `email` | `email` |
| `Enter your number` | ✓ | `phone` | `phone` |
| `Make and Model` | ✓ | `car_model` | `car_model` |
| `Which services are you interested in?` | ✓ | `service` | `service` |
| Message | ✓ | `""` | *(not read)* |
| `Submitted At` | ✓ | server timestamp | `submitted_at` |
| Token (Typeform response token) | ✓ | `""` | *(not read)* |
| `Status` | — (set by operator in sheet) | `stage` | `stage` |
| `Source` *(optional, not yet in the sheet)* | — | `"Manual"` | `source` |

> The headers are the Typeform question texts verbatim (e.g., `"Enter your number"`). Renaming a Typeform question changes the Zapier mapping and can silently break `transform_row_to_client()`, which then falls back to `"N/A"`.

### Normalized client (in-memory)

`transform_row_to_client(row) -> dict`:

```python
{
    "name":         str,   # row["Name"]
    "email":        str,   # row["Email"]
    "phone":        str,   # row["Enter your number"] (kept as text, so "+1..." survives)
    "car_model":    str,   # row["Make and Model"]
    "service":      str,   # row["Which services are you interested in?"]
    "stage":        str,   # row["Status"], or "New Lead" if missing or blank
    "source":       str,   # row["Source"], or "Typeform" if missing or blank
    "submitted_at": str,   # row["Submitted At"]
}
```

The `"N/A"` fallback only applies when a **header is missing**. `get_all_records()` returns `""` for empty cells (`default_blank=""`), so a blank cell produces `""`. `stage` and `source` use `or`, so they also fall back on blank cells.

### Pipeline stages

Six stages, defined once as `STAGES` in `app/services/transformers.py`:

```python
STAGES = ["New Lead", "Contacted", "Booked", "Closed", "Ghosted", "Followed Up"]
```

The same constant drives the grouped view's table order and the options in the "Add New Client" form, so the two can't drift apart.

Stages are still free-text in the sheet. There are no transition rules, so an operator can move a lead from any stage to any other by editing `Status`, and any value not in `STAGES` becomes its own group after the canonical ones.

---

## HTTP Interface

Single route, registered on the `views` Blueprint.

### `GET /`

| Query param | Values | Default | Effect |
|---|---|---|---|
| `group_by` | `stage` | *(absent)* | Renders one table per stage instead of a flat table |
| `sort` | any client key; UI exposes `name`, `submitted_at` | flat: *none* (sheet order) · grouped: `submitted_at` | Sort key passed to `sort_clients` |
| `order` | `asc` \| `desc` | `asc` | Anything other than `desc` sorts ascending |

Examples:

```
/                                   # flat, sheet order
/?sort=name&order=desc              # flat, Z→A by name
/?group_by=stage                    # grouped, each stage oldest→newest
/?group_by=stage&sort=name          # grouped, each stage A→Z
```

### `POST /`

`application/x-www-form-urlencoded`. All fields are `required` in the HTML (client-side only).

| Field | Maps to sheet header |
|---|---|
| `name` | `Name` |
| `email` | `Email` |
| `phone` | `Enter your number` |
| `car_model` | `Make and Model` |
| `service` | `Which services are you interested in?` |
| `stage` | `Status` (options rendered from `STAGES`) |

Response: `302` → `/` or `/?group_by=stage`.

---

## Module Reference

### `app/__init__.py`

`create_app() -> Flask` is an application factory. It resolves `templates/` relative to the package (`os.path.join(base_dir, '..', 'templates')`), so the app renders correctly whatever the working directory, then registers the `views` Blueprint.

### `app/services/gspread_client.py`

`get_gspread_client() -> gspread.Client` reads `GOOGLE_CREDENTIALS` (a **base64-encoded service-account JSON**), decodes it, `json.loads` it, and calls `gspread.service_account_from_dict()` with gspread's default scopes (`spreadsheets`, `drive`). It raises `ValueError("Missing GOOGLE_CREDENTIALS")` if the variable is unset. Base64 lets a multi-line JSON key (with embedded `\n` in `private_key`) live safely in a single-line env var on Render.

### `app/services/data_loader.py`

| Name | Signature | Behavior |
|---|---|---|
| `SHEET_NAME` | `str` | `'MVP CRM Tracker'`, the one place the sheet title lives |
| `get_worksheet` | `(sheet_name=SHEET_NAME) -> Worksheet` | `get_gspread_client().open(sheet_name).sheet1` |
| `get_sheet_records` | `(sheet_name=SHEET_NAME) -> list[dict]` | `get_all_records(numericise_ignore=["all"])` on that worksheet |
| `load_clients` | `() -> list[dict]` | `get_sheet_records()` mapped through `transform_row_to_client` |
| `append_new_client` | `(client_data: dict, sheet_name=SHEET_NAME) -> None` | Reads the header row, builds the row by header name, calls `append_row` |

### `app/services/transformers.py`

| Name | Behavior |
|---|---|
| `STAGES`, `DEFAULT_STAGE` | Canonical pipeline stages and the fallback (`"New Lead"`) |
| `transform_row_to_client(row)` | Header-keyed projection into the normalized client dict |
| `group_clients_by_stage(clients)` | Pre-seeds an ordered dict with `STAGES`, appends each client to its bucket, and uses `setdefault` for unknown stages so they are kept rather than dropped. They land **after** the canonical stages in first-seen order. |

### `app/services/sort_utils.py`

`sort_clients(clients, sort_key, order="asc") -> list[dict]` wraps `sorted()` with a `safe_key` that guarantees **one comparable key type per sort**, so mixed sheet data can never raise `TypeError`:

| Condition | Key returned |
|---|---|
| element isn't a `dict` | `""` |
| `sort_key == "submitted_at"` | `datetime.strptime(v, "%Y-%m-%d %H:%M:%S")`, or `datetime.min` on `ValueError`/`TypeError` |
| value is `str` | `value.lower()` (case-insensitive) |
| value is `int`/`float` | `str(value)` (lexicographic, not numeric) |
| anything else | `""` |

`sorted()` is stable, so ties (including every unparseable timestamp collapsing to `datetime.min`) keep their original sheet order. Typeform timestamps currently don't parse; see [#1](https://github.com/zekey-huang/CKCRM/issues/1).

### `app/routes/dashboard.py`

`dashboard()` handles both methods on `/` (see [Request Lifecycle](#request-lifecycle)) and passes `stages=STAGES` to the template.

### Templates

- **`table_header.html`**: the `sort_link(column_name, label)` macro emits a `<th>` with a link that toggles `order` (asc → desc when the column is already sorted asc) and re-appends `group_by=stage` when grouped. `dashboard.html` imports it `with context`, because Jinja doesn't pass the page's variables to imported macros by default.
- **`flat_table.html` / `grouped_table.html`**: share the row partial. `{% set show_stage = True/False %}` controls whether `client_row.html` renders the Stage cell, which hides the redundant column inside per-stage tables.
- **`grouped_table.html`** iterates `grouped_clients.items() if clients`, so empty stages render nothing.
- Layout uses `table-layout: fixed` with explicit widths for Email (20%) and Service (25%). `text-overflow: ellipsis` with a `title=` tooltip keeps long values from overflowing into neighboring columns.
