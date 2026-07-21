import os
import uuid
from html import escape
from urllib.parse import urlencode

import requests
from flask import Flask, redirect, request
from google.cloud import datastore

CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID")
CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET")
# For local testing use http://localhost:8080/oauth
# For App Engine use: https://assignment4-halei.uc.r.appspot.com/oauth
REDIRECT_URI = "https://assignment4-halei.uc.r.appspot.com/oauth"

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
PEOPLE_ME_URL = "https://people.googleapis.com/v1/people/me"
SCOPE = "https://www.googleapis.com/auth/userinfo.profile"

app = Flask(__name__)
datastore_client = datastore.Client()
STATE_KIND = "State"


def save_state(state_value):
    key = datastore_client.key(STATE_KIND, state_value)
    entity = datastore.Entity(key=key)
    datastore_client.put(entity)


def consume_state(state_value):
    """Return True if state existed (and remove it). False if missing."""
    key = datastore_client.key(STATE_KIND, state_value)
    entity = datastore_client.get(key)
    if entity is None:
        return False
    datastore_client.delete(key)
    return True


@app.route("/")
def welcome():
    html = """
<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>Welcome</title></head>
<body>
  <h1>Welcome</h1>
  <p><a href="/login">Sign in with Google</a></p>
</body>
</html>
"""
    return html, 200, {"Content-Type": "text/html; charset=utf-8"}


@app.route("/login")
def login():
    state_value = str(uuid.uuid4())
    save_state(state_value)

    params = {
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": SCOPE,
        "state": state_value,
    }
    url = f"{AUTH_URL}?{urlencode(params)}"
    return redirect(url)


@app.route("/oauth")
def oauth_callback():
    code = request.args.get("code")
    state = request.args.get("state")

    if not code or not state:
        return "Missing code or state", 400

    if not consume_state(state):
        return "Invalid or expired state", 400

    token_resp = requests.post(
        TOKEN_URL,
        data={
            "code": code,
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "redirect_uri": REDIRECT_URI,
            "grant_type": "authorization_code",
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=30,
    )

    if not token_resp.ok:
        return f"Token exchange failed: {token_resp.text}", 400

    token_json = token_resp.json()
    access_token = token_json.get("access_token")
    if not access_token:
        return "No access_token in token response", 400

    people_resp = requests.get(
        PEOPLE_ME_URL,
        params={"personFields": "names"},
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=30,
    )

    if not people_resp.ok:
        return f"People API failed: {people_resp.text}", 400

    people = people_resp.json()
    given_name = ""
    family_name = ""
    names = people.get("names") or []
    if names:
        primary = names[0]
        given_name = primary.get("givenName") or ""
        family_name = primary.get("familyName") or ""

    html = f"""
<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>User Info</title></head>
<body>
  <h1>User Info</h1>
  <p><strong>Given name:</strong> {escape(given_name)}</p>
  <p><strong>Family name:</strong> {escape(family_name)}</p>
  <p><strong>State:</strong> {escape(state)}</p>
</body>
</html>
"""
    return html, 200, {"Content-Type": "text/html; charset=utf-8"}


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    app.run(host="127.0.0.1", port=port, debug=True)
