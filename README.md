# Trade Execution Prototype

A beginner-friendly FastAPI and SQLite prototype for receiving a customer trade request, collecting quotes, filtering quotes by customer-provider relationships, and creating a trade.

## Workflow

1. Create a trade request.
2. Add quotes from providers.
3. Execute the request.
4. The system keeps only quotes whose provider has an active relationship with the customer.
5. It chooses the lowest price for BUY and highest price for SELL, then creates a trade.

## Seed data

- Providers: P1, P2, P3, P4
- CUST-001 has relationships with P1, P2, P4
- CUST-002 has relationships with P2, P3

## Run

```powershell
cd "e:\My Projects\AI\Trade_Execution"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn main:app --reload
```

Open <http://127.0.0.1:8000/docs>.

## Example requests

Create a request:

```json
POST /trade-requests
{"customer_id":"CUST-001","instrument":"AAPL","side":"BUY","quantity":100}
```

Add quotes:

```json
POST /trade-requests/1/quotes
{"provider_id":"P1","price":150.25}
```

Execute:

```text
POST /trade-requests/1/execute
```

## Tests

```powershell
pytest -v
```
