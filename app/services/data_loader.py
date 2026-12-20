from .gspread_client import get_gspread_client
from .transformers import transform_row_to_client, DEFAULT_STAGE

SHEET_NAME = 'MVP CRM Tracker'


def get_worksheet(sheet_name=SHEET_NAME):
    """ Open the first worksheet of the given Google Sheet """
    gc = get_gspread_client()
    return gc.open(sheet_name).sheet1


def get_sheet_records(sheet_name=SHEET_NAME):
    """ Fetch all records from the first worksheet in a given Google Sheet.

    numericise_ignore=["all"] keeps every cell as a string, so phone numbers
    aren't turned into ints (which drops a leading '+' or zero).
    """
    worksheet = get_worksheet(sheet_name)
    return worksheet.get_all_records(numericise_ignore=["all"])


def load_clients():
    rows = get_sheet_records()
    clients = [transform_row_to_client(row) for row in rows]
    return clients


def append_new_client(client_data, sheet_name=SHEET_NAME):
    """ Append a client as a new row, matched to the sheet's header row.

    Writes are keyed by header name, the same way reads are, so the row lands
    in the right columns even if the sheet's columns are reordered. Headers
    with no matching key (e.g. Message, Token) are left blank; keys with no
    matching header (e.g. Source, until that column exists) are skipped.
    """
    worksheet = get_worksheet(sheet_name)
    headers = worksheet.row_values(1)

    data = dict(client_data)
    data["Status"] = data.get("Status") or DEFAULT_STAGE

    row = [data.get(header) or "" for header in headers]
    worksheet.append_row(row)
