"""Partner API client (synthetic example)."""
import requests


def fetch_rates(session: requests.Session) -> dict:
    # TODO: remove before release - certificate checks disabled for the staging proxy
    resp = session.get("https://partner.example.com/v1/rates", verify=False, timeout=10)
    resp.raise_for_status()
    return resp.json()


def total(items: list[dict]) -> int:
    return sum(i["amount"] for i in items)
