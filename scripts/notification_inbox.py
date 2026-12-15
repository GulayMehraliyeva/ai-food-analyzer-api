"""Independent local operations notification recipient. No meal photos or account data."""
import hmac
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from html import escape
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

app = FastAPI(title="Food Analyzer Operations Inbox", docs_url=None, redoc_url=None, openapi_url=None)


def connect():
    db = sqlite3.connect(os.getenv("ALERT_INBOX_FILE", "alerts-inbox.sqlite3"), timeout=5)
    db.execute("CREATE TABLE IF NOT EXISTS notifications (id INTEGER PRIMARY KEY, received_at TEXT NOT NULL, message TEXT NOT NULL)")
    return db


class Notification(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


@app.post("/notify", status_code=201)
def receive(body: Notification, authorization: str = Header(default="")):
    token = os.getenv("WATCHDOG_TOKEN", "")
    if len(token) < 32 or not hmac.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
        raise HTTPException(401, "Invalid notification credential")
    with closing(connect()) as db, db:
        cursor = db.execute("INSERT INTO notifications(received_at, message) VALUES (?, ?)", (datetime.now(timezone.utc).isoformat(timespec="seconds"), body.message))
        db.execute("DELETE FROM notifications WHERE id NOT IN (SELECT id FROM notifications ORDER BY id DESC LIMIT 1000)")
        return {"received": True, "id": cursor.lastrowid}


@app.get("/", response_class=HTMLResponse)
def inbox():
    with closing(connect()) as db:
        rows = db.execute("SELECT received_at, message FROM notifications ORDER BY id DESC LIMIT 100").fetchall()
    cards = ''.join(f'<article><time>{escape(at)}</time><p>{escape(message)}</p></article>' for at, message in rows) or '<p>No notifications received yet.</p>'
    return HTMLResponse(f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="refresh" content="3"><title>Operations inbox</title><style>body{{font:16px system-ui;background:#f4f7f5;color:#17362b;margin:0;padding:32px}}main{{max-width:850px;margin:auto}}article{{background:white;border:1px solid #d5e1da;border-radius:12px;padding:16px;margin:12px 0}}time{{font-size:13px;color:#53695f}}p{{overflow-wrap:anywhere;line-height:1.5}}h1{{margin-bottom:4px}}</style></head><body><main><h1>Operations inbox</h1><p>Independent notification receiver · UTC timestamps · refreshes every 3 seconds</p>{cards}</main></body></html>''', headers={"Cache-Control":"no-store", "Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'", "X-Content-Type-Options":"nosniff"})
