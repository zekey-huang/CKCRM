# Single source of truth for pipeline stages: drives both stage grouping
# and the options in the "Add New Client" form.
STAGES = ["New Lead", "Contacted", "Booked", "Closed", "Ghosted", "Followed Up"]
DEFAULT_STAGE = STAGES[0]


def transform_row_to_client(row):
    """ Convert gs row to structured client dictionary """
    return {
        "name": row.get("Name", "N/A"),
        "email": row.get("Email", "N/A"),
        "phone": row.get("Enter your number", "N/A"),
        "car_model": row.get("Make and Model", "N/A"),
        "service": row.get("Which services are you interested in?", "N/A"),
        # `or` (not a .get default) so a blank Status cell also falls back
        "stage": row.get("Status") or DEFAULT_STAGE,
        # Read Source when the sheet has that column; Typeform otherwise
        "source": row.get("Source") or "Typeform",
        "submitted_at": row.get("Submitted At", "N/A"),
    }


def group_clients_by_stage(clients):
    """ Bucket clients by stage, in STAGES order; unknown stages go last """
    grouped = {stage: [] for stage in STAGES}

    for client in clients:
        stage = client.get("stage") or DEFAULT_STAGE
        grouped.setdefault(stage, []).append(client)

    return grouped
