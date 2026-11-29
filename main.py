from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from contextlib import asynccontextmanager
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).with_name("trade_execution.db")


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_database()
    yield


app = FastAPI(title="Trade Execution Prototype", lifespan=lifespan)

@app.get("/")
def root():
    return {"message": "Trade Execution API is running"}
    
class TradeRequest(BaseModel):
    customer_id: str
    instrument: str
    side: str = Field(pattern="^(BUY|SELL)$")
    quantity: float = Field(gt=0)


class QuoteInput(BaseModel):
    provider_id: str
    price: float = Field(gt=0)


def connect() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database() -> None:
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS providers (
            provider_id TEXT PRIMARY KEY,
            name TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS relationships (
            customer_id TEXT NOT NULL,
            provider_id TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (customer_id, provider_id),
            FOREIGN KEY (provider_id) REFERENCES providers(provider_id)
        );

        CREATE TABLE IF NOT EXISTS trade_requests (
            request_id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id TEXT NOT NULL,
            instrument TEXT NOT NULL,
            side TEXT NOT NULL,
            quantity REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'OPEN'
        );

        CREATE TABLE IF NOT EXISTS quotes (
            quote_id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id INTEGER NOT NULL,
            provider_id TEXT NOT NULL,
            price REAL NOT NULL,
            FOREIGN KEY (request_id) REFERENCES trade_requests(request_id),
            FOREIGN KEY (provider_id) REFERENCES providers(provider_id)
        );

        CREATE TABLE IF NOT EXISTS trades (
            trade_id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id INTEGER NOT NULL UNIQUE,
            provider_id TEXT NOT NULL,
            instrument TEXT NOT NULL,
            side TEXT NOT NULL,
            quantity REAL NOT NULL,
            executed_price REAL NOT NULL,
            FOREIGN KEY (request_id) REFERENCES trade_requests(request_id),
            FOREIGN KEY (provider_id) REFERENCES providers(provider_id)
        );
        """)

        db.executemany(
            "INSERT OR IGNORE INTO providers(provider_id, name) VALUES (?, ?)",
            [("P1", "Alpha Markets"), ("P2", "Beta Exchange"),
             ("P3", "Gamma Liquidity"), ("P4", "Delta Desk")],
        )

        db.executemany(
            "INSERT OR IGNORE INTO relationships(customer_id, provider_id, active) VALUES (?, ?, 1)",
            [("CUST-001", "P1"), ("CUST-001", "P2"), ("CUST-001", "P4"),
             ("CUST-002", "P2"), ("CUST-002", "P3")],
        )


@app.post("/trade-requests", status_code=201)
def create_trade_request(request: TradeRequest):
    with connect() as db:
        cursor = db.execute(
            """INSERT INTO trade_requests(customer_id, instrument, side, quantity)
               VALUES (?, ?, ?, ?)""",
            (request.customer_id, request.instrument.upper(), request.side,
             request.quantity),
        )
        request_id = cursor.lastrowid
    return {"request_id": request_id, "status": "OPEN", **request.model_dump()}


@app.post("/trade-requests/{request_id}/quotes", status_code=201)
def add_quote(request_id: int, quote: QuoteInput):
    with connect() as db:
        request_row = db.execute(
            "SELECT * FROM trade_requests WHERE request_id = ?", (request_id,)
        ).fetchone()
        if request_row is None:
            raise HTTPException(status_code=404, detail="Trade request not found")

        provider = db.execute(
            "SELECT 1 FROM providers WHERE provider_id = ?", (quote.provider_id,)
        ).fetchone()
        if provider is None:
            raise HTTPException(status_code=404, detail="Provider not found")

        db.execute(
            """INSERT OR REPLACE INTO quotes(request_id, provider_id, price)
               VALUES (?, ?, ?)""",
            (request_id, quote.provider_id, quote.price),
        )

    return {"request_id": request_id, "provider_id": quote.provider_id,
            "price": quote.price}


@app.post("/trade-requests/{request_id}/execute")
def execute_trade(request_id: int):
    with connect() as db:
        request_row = db.execute(
            "SELECT * FROM trade_requests WHERE request_id = ?", (request_id,)
        ).fetchone()
        if request_row is None:
            raise HTTPException(status_code=404, detail="Trade request not found")

        existing_trade = db.execute(
            "SELECT 1 FROM trades WHERE request_id = ?", (request_id,)
        ).fetchone()
        if existing_trade:
            raise HTTPException(status_code=409, detail="Trade already executed")

        eligible_quotes = db.execute(
            """SELECT q.provider_id, q.price
               FROM quotes q
               JOIN relationships r
                 ON r.provider_id = q.provider_id
                AND r.customer_id = ?
                AND r.active = 1
               WHERE q.request_id = ?
               ORDER BY q.price ASC""",
            (request_row["customer_id"], request_id),
        ).fetchall()

        if not eligible_quotes:
            raise HTTPException(status_code=422, detail="No quote from an existing relationship")

        # In this BUY/SELL sample, lower price is better for BUY and higher for SELL.
        if request_row["side"] == "BUY":
            selected = min(eligible_quotes, key=lambda row: row["price"])
        else:
            selected = max(eligible_quotes, key=lambda row: row["price"])

        db.execute(
            """INSERT INTO trades
               (request_id, provider_id, instrument, side, quantity, executed_price)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (request_id, selected["provider_id"], request_row["instrument"],
             request_row["side"], request_row["quantity"], selected["price"]),
        )
        db.execute(
            "UPDATE trade_requests SET status = 'EXECUTED' WHERE request_id = ?",
            (request_id,),
        )

    return {
        "request_id": request_id,
        "provider_id": selected["provider_id"],
        "instrument": request_row["instrument"],
        "side": request_row["side"],
        "quantity": request_row["quantity"],
        "executed_price": selected["price"],
        "status": "EXECUTED",
    }


@app.get("/trade-requests/{request_id}")
def get_trade_request(request_id: int):
    with connect() as db:
        request_row = db.execute(
            "SELECT * FROM trade_requests WHERE request_id = ?", (request_id,)
        ).fetchone()
        quotes = db.execute(
            "SELECT provider_id, price FROM quotes WHERE request_id = ?", (request_id,)
        ).fetchall()
        trade = db.execute(
            "SELECT * FROM trades WHERE request_id = ?", (request_id,)
        ).fetchone()

    if request_row is None:
        raise HTTPException(status_code=404, detail="Trade request not found")

    return {
        "request": dict(request_row),
        "quotes": [dict(row) for row in quotes],
        "trade": dict(trade) if trade else None,
    }
