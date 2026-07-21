import sys
import requests
from flask import Flask, request, jsonify
from google.cloud import datastore
from jose import jwt
from jose.exceptions import JWTError

app = Flask(__name__)
client = datastore.Client()

AUTH0_DOMAIN  = "dev-ov5pcxjk8ssqwaex.us.auth0.com"
CLIENT_ID     = "ccdpyMJ9ZJCEdaZR6sm1cucSHnGzOJm2"
CLIENT_SECRET = "8pdQdPQQ90wHwH4q3BRhe0n0RXni3k_dWxpFePpR3oAfJopFl4iTbIFDXPNM9mSR"
API_AUDIENCE  = "https://assignment5-halei.uw.r.appspot.com"
ALGORITHMS    = ["RS256"]
JWKS_URL      = f"https://{AUTH0_DOMAIN}/.well-known/jwks.json"
REQUIRED_FIELDS = ["name", "street_address", "city", "state", "zip_code"]

def verify_jwt(token):
    jwks = requests.get(JWKS_URL).json()
    try:
        unverified_header = jwt.get_unverified_header(token)
    except Exception:
        raise JWTError("Invalid token header")
    rsa_key = {}
    for key in jwks["keys"]:
        if key["kid"] == unverified_header.get("kid"):
            rsa_key = {"kty": key["kty"], "kid": key["kid"],
                       "use": key["use"], "n": key["n"], "e": key["e"]}
    if not rsa_key:
        raise JWTError("No matching key")
    for audience in [CLIENT_ID, API_AUDIENCE]:
        try:
            return jwt.decode(token, rsa_key, algorithms=ALGORITHMS,
                              audience=audience,
                              issuer=f"https://{AUTH0_DOMAIN}/")
        except Exception:
            continue
    raise JWTError("Could not validate token")

def get_token_from_header():
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:]
    return None

def get_current_user():
    token = get_token_from_header()
    if not token:
        return None
    try:
        payload = verify_jwt(token)
        return payload.get("sub")
    except Exception as e:
        print(f"JWT verification failed: {e}", file=sys.stderr)
        return None

def has_invalid_jwt():
    token = get_token_from_header()
    if not token:
        return False
    try:
        verify_jwt(token)
        return False
    except Exception:
        return True

def business_to_dict(entity, req, include_inspection=True):
    result = {
        "id":             entity.key.id,
        "owner_id":       entity["owner_id"],
        "name":           entity["name"],
        "street_address": entity["street_address"],
        "city":           entity["city"],
        "state":          entity["state"],
        "zip_code":       entity["zip_code"],
        "self": f"https://{req.host}/businesses/{entity.key.id}",
    }
    if include_inspection:
        result["inspection_score"] = entity.get("inspection_score", 0)
    return result

@app.route("/login", methods=["POST"])
def login():
    body = request.get_json()
    if not body or "username" not in body or "password" not in body:
        return jsonify({"Error": "The request body is invalid"}), 400
    resp = requests.post(
        f"https://{AUTH0_DOMAIN}/oauth/token",
        headers={"Content-Type": "application/json"},
        json={
            "grant_type":    "password",
            "username":      body["username"],
            "password":      body["password"],
            "scope":         "openid profile email",
            "audience":      API_AUDIENCE,
            "client_id":     CLIENT_ID,
            "client_secret": CLIENT_SECRET,
        },
    )
    data = resp.json()
    if "access_token" not in data:
        print(f"Auth0 error: {data}", file=sys.stderr)
        return jsonify({"Error": "Unauthorized"}), 401
    return jsonify(data), 200

@app.route("/decode", methods=["GET"])
def decode():
    token = get_token_from_header()
    if not token:
        return jsonify({"Error": "Unauthorized"}), 401
    try:
        payload = verify_jwt(token)
        return jsonify(payload), 200
    except Exception:
        return jsonify({"Error": "Unauthorized"}), 401

@app.route("/businesses", methods=["POST"])
def create_business():
    body = request.get_json()
    if not body or not all(f in body for f in REQUIRED_FIELDS):
        return jsonify({"Error": "The request body is missing at least one of the required attributes"}), 400
    owner_id = get_current_user()
    if owner_id is None:
        return jsonify({"Error": "Unauthorized"}), 401
    key = client.key("Business")
    entity = datastore.Entity(key=key)
    entity.update({
        "owner_id":         owner_id,
        "name":             body["name"],
        "street_address":   body["street_address"],
        "city":             body["city"],
        "state":            body["state"],
        "zip_code":         body["zip_code"],
        "inspection_score": body.get("inspection_score", 0),
    })
    client.put(entity)
    return jsonify(business_to_dict(entity, request, include_inspection=True)), 201

@app.route("/businesses/<int:business_id>", methods=["GET"])
def get_business(business_id):
    if has_invalid_jwt():
        return jsonify({"Error": "Unauthorized"}), 401
    current_user = get_current_user()
    key = client.key("Business", business_id)
    entity = client.get(key)
    if entity is None:
        if current_user is not None:
            return jsonify({"Error": "No business with this business_id exists"}), 403
        return jsonify({"Error": "No business with this business_id exists"}), 404
    if current_user is not None and current_user != entity["owner_id"]:
        return jsonify({"Error": "No business with this business_id exists"}), 403
    result = business_to_dict(entity, request, include_inspection=True)
    if current_user is None:
        result.pop("owner_id", None)
    return jsonify(result), 200

@app.route("/businesses", methods=["GET"])
def list_businesses():
    current_user = get_current_user()
    query = client.query(kind="Business")
    if current_user:
        # Valid JWT: return only owner's businesses with inspection_score
        query.add_filter("owner_id", "=", current_user)
        results = [business_to_dict(e, request, include_inspection=True) for e in query.fetch()]
    else:
        # No JWT or invalid JWT: return ALL businesses with owner_id but no inspection_score
        results = [business_to_dict(e, request, include_inspection=False) for e in query.fetch()]
    return jsonify(results), 200

@app.route("/businesses/<int:business_id>", methods=["DELETE"])
def delete_business(business_id):
    current_user = get_current_user()
    if current_user is None:
        return jsonify({"Error": "Unauthorized"}), 401
    key = client.key("Business", business_id)
    entity = client.get(key)
    if entity is None:
        return jsonify({"Error": "No business with this business_id exists"}), 403
    if entity["owner_id"] != current_user:
        return jsonify({"Error": "No business with this business_id exists"}), 403
    client.delete(key)
    return "", 204

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080, debug=True)