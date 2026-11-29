from fastapi.testclient import TestClient

from main import app, DB_PATH


client = TestClient(app)


def setup_function():
    if DB_PATH.exists():
        DB_PATH.unlink()


def test_buy_trade_uses_only_existing_relationship():
    create = client.post("/trade-requests", json={
        "customer_id": "CUST-001",
        "instrument": "AAPL",
        "side": "BUY",
        "quantity": 100,
    })
    assert create.status_code == 201
    request_id = create.json()["request_id"]

    # P3 has no relationship with CUST-001 and must be ignored.
    client.post(f"/trade-requests/{request_id}/quotes",
                json={"provider_id": "P3", "price": 149.00})
    client.post(f"/trade-requests/{request_id}/quotes",
                json={"provider_id": "P1", "price": 150.25})
    client.post(f"/trade-requests/{request_id}/quotes",
                json={"provider_id": "P2", "price": 149.75})

    result = client.post(f"/trade-requests/{request_id}/execute")

    assert result.status_code == 200
    assert result.json()["provider_id"] == "P2"
    assert result.json()["executed_price"] == 149.75


def test_sell_trade_selects_highest_eligible_price():
    create = client.post("/trade-requests", json={
        "customer_id": "CUST-002",
        "instrument": "MSFT",
        "side": "SELL",
        "quantity": 50,
    })
    request_id = create.json()["request_id"]

    client.post(f"/trade-requests/{request_id}/quotes",
                json={"provider_id": "P1", "price": 500.00})
    client.post(f"/trade-requests/{request_id}/quotes",
                json={"provider_id": "P2", "price": 490.00})
    client.post(f"/trade-requests/{request_id}/quotes",
                json={"provider_id": "P3", "price": 495.00})

    result = client.post(f"/trade-requests/{request_id}/execute")

    assert result.status_code == 200
    assert result.json()["provider_id"] == "P3"


def test_no_eligible_quote_returns_unprocessable():
    create = client.post("/trade-requests", json={
        "customer_id": "CUST-002",
        "instrument": "TSLA",
        "side": "BUY",
        "quantity": 25,
    })
    request_id = create.json()["request_id"]
    client.post(f"/trade-requests/{request_id}/quotes",
                json={"provider_id": "P1", "price": 200.00})

    result = client.post(f"/trade-requests/{request_id}/execute")

    assert result.status_code == 422
