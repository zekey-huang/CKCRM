from datetime import datetime


def sort_clients(clients, sort_key, order="asc"):
    reverse = (order == "desc")

    def safe_key(client):
        if not isinstance(client, dict):
            return ""

        value = client.get(sort_key, "")

        # Special case for date sorting
        if sort_key == "submitted_at":
            try:
                return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
            except (ValueError, TypeError):
                return datetime.min

        # Normalize everything else to lowercase string
        if isinstance(value, str):
            return value.lower()
        elif isinstance(value, (int, float)):
            return str(value)
        else:
            return ""

    return sorted(clients, key=safe_key, reverse=reverse)
