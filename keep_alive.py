"""
keep_alive.py

A minimal Flask web server that runs in a background thread so the
Discord bot can be hosted on Render's free Web Service tier (which
requires the app to bind to a port within 60 seconds of starting).

On Render the port is provided via the PORT environment variable.
For local development the default port 8080 is used.
"""

import os
from threading import Thread

from flask import Flask

app = Flask("")


@app.route("/")
def home():
    return "<h1>Tail Words Bot is awake!</h1>"


@app.route("/health")
def health():
    return "OK", 200


def run():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)


def keep_alive():
    """Start the keep-alive web server in a daemon thread."""
    server = Thread(target=run, daemon=True)
    server.start()
