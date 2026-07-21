from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from flask import Flask, render_template
from google.cloud import datastore


app = Flask(__name__)
_ds_client: Optional[datastore.Client] = None


def get_datastore_client() -> datastore.Client:
    global _ds_client
    if _ds_client is None:
        _ds_client = datastore.Client()
    return _ds_client


def store_time(dt: datetime) -> None:
    ds_client = get_datastore_client()
    key = ds_client.key("visit")
    entity = datastore.Entity(key=key)
    entity["timestamp"] = dt
    ds_client.put(entity)


def fetch_times(limit: int) -> list[dict]:
    ds_client = get_datastore_client()
    query = ds_client.query(kind="visit")
    query.order = ["-timestamp"]
    results = list(query.fetch(limit=limit))
    return [{"timestamp": e.get("timestamp")} for e in results]


@app.get("/")
def index():
    now_utc = datetime.now(timezone.utc)
    store_time(now_utc)
    times = fetch_times(10)
    return render_template("index.html", times=times)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8080, debug=True)

