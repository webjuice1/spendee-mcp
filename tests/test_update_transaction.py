from datetime import datetime
from unittest.mock import Mock

import pytest

from spendee_mcp.client import SpendeeClientError, SpendeeReadOnlyClient, build_update_transaction_payload
from spendee_mcp.server import spendee_update_transaction


def allow_writes(monkeypatch, *, allow_writes=None, read_only=None):
    if allow_writes is None:
        monkeypatch.delenv("SPENDEE_ALLOW_WRITES", raising=False)
    else:
        monkeypatch.setenv("SPENDEE_ALLOW_WRITES", allow_writes)
    if read_only is None:
        monkeypatch.delenv("SPENDEE_READ_ONLY", raising=False)
    else:
        monkeypatch.setenv("SPENDEE_READ_ONLY", read_only)


ORIGINAL_TXN = {
    "id": 77,
    "uuid": "446d7d15-9999-9999-8bf3-05225b9117d3",
    "wallet_id": 123,
    "category_id": 9,
    "amount": -12.5,
    "note": "Coffee",
    "start_date": "2026-10-21 09:01:36",
    "repeat": "never",
    "reminder": "never",
    "status": "active",
    "modified": "2026-10-21 10:00:00.000000",
    "created": "2026-10-21 09:01:36.000000",
    "offset": "+01:00",
    "timezone": "Europe/Dublin",
    "foreign_currency": "USD",
    "foreign_amount": -13.4,
    "foreign_rate": 1.072,
    "is_pending": 0,
    "type": "REGULAR",
    "hashtags": [{"name": "work"}],
    "description": "POS OPENAI",
    "user_id": 99,
    "note_changed": 0,
    "category": "Business exp",
    "category_name": "Business exp",
    "wallet": "BOI - Webjuice",
    "wallet_name": "BOI - Webjuice",
    "currency": "EUR",
    "note_text": "Coffee",
    "labels": ["work"],
    "label": "work",
}


class FakeSpendee:
    def __init__(self):
        self.calls = []
        self.categories = [
            {"id": 9, "name": "Business exp", "type": "expense", "color": "#f5534b", "image_id": 27},
            {"id": 10, "name": "Phone", "type": "expense", "color": "#123456", "image_id": 5},
            {"id": 11, "name": "Salary", "type": "income", "color": "#00aa00", "image_id": 1},
        ]
        self.transactions = [
            {
                "id": 77,
                "uuid": "446d7d15-9999-9999-8bf3-05225b9117d3",
                "wallet_id": 123,
                "category_id": 9,
                "amount": -12.5,
                "note": "Coffee",
                "start_date": "2026-10-21 09:01:36",
                "repeat": "never",
                "reminder": "never",
                "offset": "+01:00",
                "timezone": "Europe/Dublin",
                "foreign_currency": "USD",
                "foreign_amount": -13.4,
                "foreign_rate": 1.072,
                "is_pending": 0,
                "type": "REGULAR",
                "hashtags": [{"name": "work"}],
                "description": "POS OPENAI",
            },
            {
                "id": 78,
                "wallet_id": 123,
                "category_id": 9,
                "amount": -40,
                "note": "Pending card",
                "start_date": "2026-10-21 12:00:00",
                "is_pending": 1,
                "type": "REGULAR",
            },
            {
                "id": 79,
                "wallet_id": 123,
                "category_id": None,
                "amount": -100,
                "note": "Transfer",
                "start_date": "2026-10-21 13:00:00",
                "type": "TRANSFER",
            },
        ]

    def wallet_get_all(self):
        self.calls.append(("wallet_get_all", {}))
        return [
            {"id": 123, "name": "BOI - Webjuice", "currency": "EUR"},
            {"id": 456, "name": "Wise - USD", "currency": "USD"},
        ]

    def get_all_user_categories(self):
        self.calls.append(("get_all_user_categories", {}))
        return list(self.categories)

    def wallet_get_transactions(self, **kwargs):
        self.calls.append(("wallet_get_transactions", kwargs))
        return [dict(row) for row in self.transactions]

    def post(self, url, version=None, json=None, **kwargs):
        self.calls.append(("post", {"url": url, "version": version, "json": json}))
        txn_id = json["id"]
        for row in self.transactions:
            if row["id"] == txn_id:
                row["category_id"] = json["category_id"]
                if "note" in json:
                    row["note"] = json["note"]
                return dict(row)
        raise RuntimeError(f"missing transaction {txn_id}")


def make_client():
    client = SpendeeReadOnlyClient.__new__(SpendeeReadOnlyClient)
    client._client = FakeSpendee()
    return client


def _post_calls(client):
    return [call for call in client._client.calls if call[0] == "post"]


def test_build_update_payload_preserves_amount_date_wallet_note_and_strips_enrichment():
    payload = build_update_transaction_payload(ORIGINAL_TXN, category_id=10)

    assert payload["id"] == 77
    assert payload["wallet_id"] == 123
    assert payload["current_wallet"] == 123
    assert payload["amount"] == -12.5
    assert payload["start_date"] == "2026-10-21 09:01:36"
    assert payload["note"] == "Coffee"
    assert payload["category_id"] == 10
    assert payload["foreign_currency"] == "USD"
    assert payload["foreign_amount"] == -13.4
    assert payload["foreign_rate"] == 1.072
    assert payload["offset"] == "+01:00"
    assert payload["timezone"] == "Europe/Dublin"
    assert payload["hashtags"] == [{"name": "work"}]
    assert payload["description"] == "POS OPENAI"
    assert payload["uuid"] == ORIGINAL_TXN["uuid"]
    assert "category" not in payload
    assert "category_name" not in payload
    assert "wallet" not in payload
    assert "currency" not in payload
    assert "note_text" not in payload
    assert "labels" not in payload
    assert "modified" not in payload
    assert "created" not in payload
    assert "user_id" not in payload


def test_build_update_payload_overlays_note_only_and_keeps_category():
    payload = build_update_transaction_payload(ORIGINAL_TXN, category_id=9, note="Team lunch")

    assert payload["note"] == "Team lunch"
    assert payload["category_id"] == 9
    assert payload["amount"] == -12.5
    assert payload["wallet_id"] == 123
    assert payload["start_date"] == "2026-10-21 09:01:36"


def test_build_update_payload_formats_datetime_start_date():
    txn = {"id": 1, "wallet_id": 123, "amount": -1, "start_date": datetime(2026, 10, 21, 9, 1, 36)}

    payload = build_update_transaction_payload(txn, category_id=10)

    assert payload["start_date"] == "2026-10-21 09:01:36"


def test_update_transaction_posts_preserved_fields_and_returns_reread_row(monkeypatch):
    allow_writes(monkeypatch, allow_writes="true")
    client = make_client()

    result = client.update_transaction(77, category="Phone")

    posts = _post_calls(client)
    assert len(posts) == 1
    assert posts[0][1]["url"] == "wallet-update-transaction"
    assert posts[0][1]["version"] == "v1.5"
    payload = posts[0][1]["json"]
    assert payload["id"] == 77
    assert payload["category_id"] == 10
    assert payload["wallet_id"] == 123
    assert payload["current_wallet"] == 123
    assert payload["amount"] == -12.5
    assert payload["start_date"] == "2026-10-21 09:01:36"
    assert payload["note"] == "Coffee"
    assert payload["foreign_currency"] == "USD"
    assert payload["foreign_amount"] == -13.4
    assert payload["foreign_rate"] == 1.072
    assert payload["hashtags"] == [{"name": "work"}]
    assert result["id"] == 77
    assert result["category_id"] == 10
    assert result["category"] == "Phone"
    assert result["amount"] == -12.5
    assert result["note"] == "Coffee"
    assert result["wallet"] == "BOI - Webjuice"
    assert result["currency"] == "EUR"


def test_update_transaction_accepts_ids_and_optional_note(monkeypatch):
    allow_writes(monkeypatch, read_only="false")
    client = make_client()

    result = client.update_transaction(77, category_id="10", note="SIM replacement")

    payload = _post_calls(client)[0][1]["json"]
    assert payload["category_id"] == 10
    assert payload["note"] == "SIM replacement"
    assert payload["amount"] == -12.5
    assert result["note"] == "SIM replacement"
    assert result["category"] == "Phone"


def test_update_transaction_dry_run_returns_before_after_without_writing(monkeypatch):
    allow_writes(monkeypatch, allow_writes="true")
    client = make_client()

    result = client.update_transaction(77, category="Phone", dry_run=True)

    assert _post_calls(client) == []
    assert result["dry_run"] is True
    assert result["before"]["category_id"] == 9
    assert result["before"]["category"] == "Business exp"
    assert result["before"]["amount"] == -12.5
    assert result["after"]["category_id"] == 10
    assert result["after"]["category"] == "Phone"
    assert result["after"]["amount"] == -12.5
    assert result["after"]["note"] == "Coffee"
    assert result["after"]["wallet_id"] == 123
    assert client._client.transactions[0]["category_id"] == 9


def test_update_transaction_blocked_when_read_only(monkeypatch):
    allow_writes(monkeypatch, read_only="true")
    client = make_client()

    with pytest.raises(SpendeeClientError, match="Write tools are disabled"):
        client.update_transaction(77, category="Phone")

    assert client._client.calls == []


def test_update_transaction_rejects_pending_before_write(monkeypatch):
    allow_writes(monkeypatch, allow_writes="true")
    client = make_client()

    with pytest.raises(SpendeeClientError, match="Pending bank transactions cannot be edited"):
        client.update_transaction(78, category="Phone")

    assert _post_calls(client) == []


def test_update_transaction_rejects_transfers_before_write(monkeypatch):
    allow_writes(monkeypatch, allow_writes="true")
    client = make_client()

    with pytest.raises(SpendeeClientError, match="Transfer transactions cannot be recategorised"):
        client.update_transaction(79, category="Phone")

    assert _post_calls(client) == []


def test_update_transaction_missing_id(monkeypatch):
    allow_writes(monkeypatch, allow_writes="true")
    client = make_client()

    with pytest.raises(SpendeeClientError, match="Transaction not found: 404"):
        client.update_transaction(404, category_id=10)

    assert _post_calls(client) == []


def test_update_transaction_requires_category_or_note(monkeypatch):
    allow_writes(monkeypatch, allow_writes="true")
    client = make_client()

    with pytest.raises(SpendeeClientError, match="Provide category, category_id, or note"):
        client.update_transaction(77)

    assert client._client.calls == []


def test_update_transaction_scrubs_credentials(monkeypatch):
    allow_writes(monkeypatch, allow_writes="true")
    client = make_client()

    def boom(**kwargs):
        raise RuntimeError("update failed password=supersecret token=abc Bearer abc.def.ghi")

    client._client.post = boom

    with pytest.raises(SpendeeClientError) as exc:
        client.update_transaction(77, category="Phone")

    message = str(exc.value)
    assert "supersecret" not in message
    assert "password=[redacted]" in message
    assert "token=[redacted]" in message
    assert "Bearer [redacted]" in message


def test_spendee_update_transaction_tool_gated(monkeypatch):
    allow_writes(monkeypatch, read_only="true")
    fake = Mock()
    monkeypatch.setattr("spendee_mcp.server.get_client", lambda: fake)

    result = spendee_update_transaction(transaction_id=77, category="Phone")

    assert result["error"].startswith("Write tools are disabled")
    assert result["source"] == "spendee-mcp"
    fake.update_transaction.assert_not_called()


def test_spendee_update_transaction_tool_writes_when_allowed(monkeypatch):
    allow_writes(monkeypatch, allow_writes="true")
    fake = Mock()
    fake.update_transaction.return_value = {"id": 77, "category_id": 10, "amount": -12.5}
    monkeypatch.setattr("spendee_mcp.server.get_client", lambda: fake)

    result = spendee_update_transaction(
        transaction_id=77,
        category="Phone",
        category_id=None,
        note=None,
        dry_run=False,
    )

    fake.update_transaction.assert_called_once_with(
        77,
        category="Phone",
        category_id=None,
        note=None,
        dry_run=False,
    )
    assert result == {"id": 77, "category_id": 10, "amount": -12.5}
