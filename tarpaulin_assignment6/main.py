from flask import Flask, request, jsonify, send_file
from google.cloud import datastore, storage
import requests
import json
import io
from functools import wraps
from jose import jwt
from six.moves.urllib.request import urlopen

app = Flask(__name__)
client = datastore.Client()


# CONFIG

AUTH0_DOMAIN   = "dev-ov5pcxjk8ssqwaex.us.auth0.com"   
CLIENT_ID      = "a82MUmdOrcrFCCvllfNw402ipxOt8uxO"
CLIENT_SECRET  = "-9y3EYivDIVpRpYkgYzf0S8ZzFJCL6rHcu28_c-VT3SR-6CTd4UCd0kMVx48JAtd"
ALGORITHMS     = ["RS256"]
GCS_BUCKET     = "assignment6-halei-avatars"

# Datastore kinds
KIND_USERS   = "users"
KIND_COURSES = "courses"

PAGE_SIZE = 3  # pagination for GET /courses


# AUTH HELPERS

class AuthError(Exception):
    def __init__(self, error, status_code):
        self.error = error
        self.status_code = status_code

@app.errorhandler(AuthError)
def handle_auth_error(ex):
    return jsonify(ex.error), ex.status_code

def get_token_from_header():
    """Extract Bearer token from Authorization header."""
    auth = request.headers.get("Authorization", None)
    if not auth:
        raise AuthError({"Error": "Unauthorized"}, 401)
    parts = auth.split()
    if parts[0].lower() != "bearer" or len(parts) != 2:
        raise AuthError({"Error": "Unauthorized"}, 401)
    return parts[1]

def verify_jwt(token):
    """Verify and decode a JWT issued by Auth0. Returns the payload."""
    jwks_url = f"https://{AUTH0_DOMAIN}/.well-known/jwks.json"
    jwks = json.loads(urlopen(jwks_url).read())
    try:
        unverified_header = jwt.get_unverified_header(token)
    except Exception:
        raise AuthError({"Error": "Unauthorized"}, 401)

    rsa_key = {}
    for key in jwks["keys"]:
        if key["kid"] == unverified_header.get("kid"):
            rsa_key = {
                "kty": key["kty"], "kid": key["kid"],
                "use": key["use"], "n": key["n"], "e": key["e"]
            }
    if not rsa_key:
        raise AuthError({"Error": "Unauthorized"}, 401)

    try:
        payload = jwt.decode(
            token, rsa_key,
            algorithms=ALGORITHMS,
            audience="https://tarpaulin.com",
            issuer=f"https://{AUTH0_DOMAIN}/"
        )
        return payload
    except jwt.ExpiredSignatureError:
        raise AuthError({"Error": "Unauthorized"}, 401)
    except jwt.JWTClaimsError:
        raise AuthError({"Error": "Unauthorized"}, 401)
    except Exception:
        raise AuthError({"Error": "Unauthorized"}, 401)

def get_user_from_sub(sub):
    """Look up a user entity in Datastore by their Auth0 sub."""
    query = client.query(kind=KIND_USERS)
    query.add_filter("sub", "=", sub)
    results = list(query.fetch(limit=1))
    return results[0] if results else None

def require_auth(f):
    """Decorator: injects `payload` (JWT claims) into the route. 401 if missing/invalid."""
    @wraps(f)
    def decorated(*args, **kwargs):
        token = get_token_from_header()
        payload = verify_jwt(token)
        return f(*args, payload=payload, **kwargs)
    return decorated

def optional_auth(f):
    """Decorator: injects `payload` if JWT is present, else None. Never raises."""
    @wraps(f)
    def decorated(*args, **kwargs):
        payload = None
        auth = request.headers.get("Authorization", None)
        if auth:
            try:
                parts = auth.split()
                if len(parts) == 2 and parts[0].lower() == "bearer":
                    payload = verify_jwt(parts[1])
            except Exception:
                pass
        return f(*args, payload=payload, **kwargs)
    return decorated


# HELPERS

def user_self_url(user_id):
    return request.host_url.rstrip("/") + f"/users/{user_id}"

def course_self_url(course_id):
    return request.host_url.rstrip("/") + f"/courses/{course_id}"

def avatar_url(user_id):
    return request.host_url.rstrip("/") + f"/users/{user_id}/avatar"

def format_user(entity, include_avatar=False, include_courses=False):
    """Build the user response dict from a Datastore entity."""
    uid = entity.key.id
    data = {
        "id": uid,
        "role": entity.get("role"),
        "sub": entity.get("sub"),
        "self": user_self_url(uid)
    }
    if include_avatar and entity.get("avatar_file"):
        data["avatar_url"] = avatar_url(uid)
    if include_courses:
        role = entity.get("role")
        if role == "instructor":
            # Courses where instructor_id == uid
            q = client.query(kind=KIND_COURSES)
            q.add_filter("instructor_id", "=", uid)
            data["courses"] = [
                course_self_url(c.key.id) for c in q.fetch()
            ]
        elif role == "student":
            # Courses where uid is in enrolled_students list
            q = client.query(kind=KIND_COURSES)
            q.add_filter("enrolled_students", "=", uid)
            data["courses"] = [
                course_self_url(c.key.id) for c in q.fetch()
            ]
    return data

def format_course(entity):
    cid = entity.key.id
    return {
        "id": cid,
        "subject": entity.get("subject"),
        "number": entity.get("number"),
        "title": entity.get("title"),
        "term": entity.get("term"),
        "instructor_id": entity.get("instructor_id"),
        "self": course_self_url(cid)
    }


# ENDPOINT 1 – POST /users/login

@app.route("/users/login", methods=["POST"])
def login():
    body = request.get_json(silent=True)
    if not body or "username" not in body or "password" not in body:
        return jsonify({"Error": "The request body is invalid"}), 400

    url = f"https://{AUTH0_DOMAIN}/oauth/token"
    payload = {
        "grant_type":    "password",
        "username":      body["username"],
        "password":      body["password"],
        "audience":      "https://tarpaulin.com",
        "client_id":     CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "scope":         "openid"
    }
    resp = requests.post(url, json=payload)
    if resp.status_code != 200:
        return jsonify({"Error": "Unauthorized"}), 401

    token_data = resp.json()
    return jsonify({"token": token_data["access_token"]}), 200


# ENDPOINT 2 – GET /users  (admin only)

@app.route("/users", methods=["GET"])
@require_auth
def get_all_users(payload):
    sub = payload["sub"]
    caller = get_user_from_sub(sub)
    if not caller or caller.get("role") != "admin":
        return jsonify({"Error": "You don't have permission on this resource"}), 403

    query = client.query(kind=KIND_USERS)
    users = list(query.fetch())
    result = []
    for u in users:
        result.append({
            "id":   u.key.id,
            "role": u.get("role"),
            "sub":  u.get("sub"),
        })
    return jsonify(result), 200


# ENDPOINT 3 – GET /users/:id  (admin OR matching user)

@app.route("/users/<int:user_id>", methods=["GET"])
@require_auth
def get_user(payload, user_id):
    sub = payload["sub"]
    caller = get_user_from_sub(sub)
    if not caller:
        return jsonify({"Error": "You don't have permission on this resource"}), 403

    # Must be admin OR the user themselves
    is_admin = caller.get("role") == "admin"
    is_self  = caller.key.id == user_id

    if not is_admin and not is_self:
        return jsonify({"Error": "You don't have permission on this resource"}), 403

    key    = client.key(KIND_USERS, user_id)
    entity = client.get(key)
    if not entity:
        return jsonify({"Error": "Not found"}), 403  # spec says 403 for users

    return jsonify(format_user(entity, include_avatar=True, include_courses=True)), 200


# ENDPOINT 4 – POST /users/:id/avatar  (matching user only)

@app.route("/users/<int:user_id>/avatar", methods=["POST"])
@require_auth
def upload_avatar(payload, user_id):
    sub = payload["sub"]
    caller = get_user_from_sub(sub)
    if not caller or caller.key.id != user_id:
        return jsonify({"Error": "You don't have permission on this resource"}), 403

    if "file" not in request.files:
        return jsonify({"Error": "The request body is invalid"}), 400

    file = request.files["file"]
    filename = f"avatars/{user_id}"

    storage_client = storage.Client()
    bucket = storage_client.bucket(GCS_BUCKET)
    blob   = bucket.blob(filename)
    blob.upload_from_file(file, content_type=file.content_type)

    # Record that this user has an avatar in Datastore
    key    = client.key(KIND_USERS, user_id)
    entity = client.get(key)
    entity["avatar_file"] = filename
    entity["avatar_content_type"] = file.content_type
    client.put(entity)

    return jsonify({"avatar_url": avatar_url(user_id)}), 200


# ENDPOINT 5 – GET /users/:id/avatar  (matching user only)

@app.route("/users/<int:user_id>/avatar", methods=["GET"])
@require_auth
def get_avatar(payload, user_id):
    sub = payload["sub"]
    caller = get_user_from_sub(sub)
    if not caller or caller.key.id != user_id:
        return jsonify({"Error": "You don't have permission on this resource"}), 403

    key    = client.key(KIND_USERS, user_id)
    entity = client.get(key)
    if not entity or not entity.get("avatar_file"):
        return jsonify({"Error": "Not found"}), 404

    storage_client = storage.Client()
    bucket = storage_client.bucket(GCS_BUCKET)
    blob   = bucket.blob(entity["avatar_file"])

    file_data = blob.download_as_bytes()
    content_type = entity.get("avatar_content_type", "application/octet-stream")
    return send_file(io.BytesIO(file_data), mimetype=content_type), 200


# ENDPOINT 6 – DELETE /users/:id/avatar  (matching user only)

@app.route("/users/<int:user_id>/avatar", methods=["DELETE"])
@require_auth
def delete_avatar(payload, user_id):
    sub = payload["sub"]
    caller = get_user_from_sub(sub)
    if not caller or caller.key.id != user_id:
        return jsonify({"Error": "You don't have permission on this resource"}), 403

    key    = client.key(KIND_USERS, user_id)
    entity = client.get(key)
    if not entity or not entity.get("avatar_file"):
        return jsonify({"Error": "Not found"}), 404

    storage_client = storage.Client()
    bucket = storage_client.bucket(GCS_BUCKET)
    blob   = bucket.blob(entity["avatar_file"])
    blob.delete()

    del entity["avatar_file"]
    if "avatar_content_type" in entity:
        del entity["avatar_content_type"]
    client.put(entity)

    return "", 204


# ENDPOINT 7 – POST /courses  (admin only)

@app.route("/courses", methods=["POST"])
@require_auth
def create_course(payload):
    sub = payload["sub"]
    caller = get_user_from_sub(sub)
    if not caller or caller.get("role") != "admin":
        return jsonify({"Error": "You don't have permission on this resource"}), 403

    body = request.get_json(silent=True)
    required = ["subject", "number", "title", "term", "instructor_id"]
    if not body or any(f not in body for f in required):
        return jsonify({"Error": "The request body is invalid"}), 400

    # Validate instructor exists and has instructor role
    instr_key    = client.key(KIND_USERS, int(body["instructor_id"]))
    instr_entity = client.get(instr_key)
    if not instr_entity or instr_entity.get("role") != "instructor":
        return jsonify({"Error": "The value of instructor_id is invalid"}), 409

    key    = client.key(KIND_COURSES)
    entity = datastore.Entity(key=key)
    entity.update({
        "subject":           body["subject"],
        "number":            body["number"],
        "title":             body["title"],
        "term":              body["term"],
        "instructor_id":     int(body["instructor_id"]),
        "enrolled_students": []
    })
    client.put(entity)

    return jsonify(format_course(entity)), 201


# ENDPOINT 8 – GET /courses  (unprotected, paginated)

@app.route("/courses", methods=["GET"])
def get_all_courses():
    try:
        offset = int(request.args.get("offset", 0))
    except ValueError:
        offset = 0

    query = client.query(kind=KIND_COURSES)
    query.order = ["subject"]

    # Fetch offset + PAGE_SIZE + 1 so we know if there's a next page
    all_results = list(query.fetch(limit=PAGE_SIZE + 1, offset=offset))

    has_next = len(all_results) > PAGE_SIZE
    courses  = all_results[:PAGE_SIZE]

    response = {"courses": [format_course(c) for c in courses]}

    if has_next:
        next_offset = offset + PAGE_SIZE
        response["next"] = request.host_url.rstrip("/") + f"/courses?offset={next_offset}"

    return jsonify(response), 200

# ENDPOINT 9 – GET /courses/:id  (unprotected)

@app.route("/courses/<int:course_id>", methods=["GET"])
def get_course(course_id):
    key    = client.key(KIND_COURSES, course_id)
    entity = client.get(key)
    if not entity:
        return jsonify({"Error": "Not found"}), 404
    return jsonify(format_course(entity)), 200

# ENDPOINT 10 – PATCH /courses/:id  (admin only)

@app.route("/courses/<int:course_id>", methods=["PATCH"])
@require_auth
def update_course(payload, course_id):
    sub = payload["sub"]
    caller = get_user_from_sub(sub)
    if not caller or caller.get("role") != "admin":
        return jsonify({"Error": "The value of instructor_id is invalid"}), 403

    key    = client.key(KIND_COURSES, course_id)
    entity = client.get(key)
    if not entity:
        return jsonify({"Error": "Not found"}), 404

    body = request.get_json(silent=True)
    if not body:
        return jsonify({"Error": "The request body is invalid"}), 400

    allowed = ["subject", "number", "title", "term", "instructor_id"]
    for field in allowed:
        if field in body:
            if field == "instructor_id":
                # Validate instructor
                instr_key    = client.key(KIND_USERS, int(body["instructor_id"]))
                instr_entity = client.get(instr_key)
                if not instr_entity or instr_entity.get("role") != "instructor":
                    return jsonify({"Error": "The request body is invalid"}), 400
                entity["instructor_id"] = int(body["instructor_id"])
            else:
                entity[field] = body[field]

    client.put(entity)
    return jsonify(format_course(entity)), 200

# ENDPOINT 11 – DELETE /courses/:id  (admin only)

@app.route("/courses/<int:course_id>", methods=["DELETE"])
@require_auth
def delete_course(payload, course_id):
    sub = payload["sub"]
    caller = get_user_from_sub(sub)
    if not caller or caller.get("role") != "admin":
        return jsonify({"Error": "You don't have permission on this resource"}), 403

    key    = client.key(KIND_COURSES, course_id)
    entity = client.get(key)
    if not entity:
        return jsonify({"Error": "Not found"}), 404

    client.delete(key)
    return "", 204

# ENDPOINT 12 – PATCH /courses/:id/students  (admin or instructor of course)

@app.route("/courses/<int:course_id>/students", methods=["PATCH"])
@require_auth
def update_enrollment(payload, course_id):
    sub = payload["sub"]
    caller = get_user_from_sub(sub)
    if not caller:
        return jsonify({"Error": "You don't have permission on this resource"}), 403

    key    = client.key(KIND_COURSES, course_id)
    entity = client.get(key)
    if not entity:
        return jsonify({"Error": "Not found"}), 404

    is_admin      = caller.get("role") == "admin"
    is_instructor = (
        caller.get("role") == "instructor" and
        entity.get("instructor_id") == caller.key.id
    )
    if not is_admin and not is_instructor:
        return jsonify({"Error": "You don't have permission on this resource"}), 403

    body = request.get_json(silent=True)
    if not body:
        return jsonify({"Error": "The request body is invalid"}), 400

    add    = body.get("add", [])
    remove = body.get("remove", [])

    # Validate all IDs are students
    all_ids = set(add) | set(remove)
    for sid in all_ids:
        s_key    = client.key(KIND_USERS, int(sid))
        s_entity = client.get(s_key)
        if not s_entity or s_entity.get("role") != "student":
            return jsonify({"Error": "Enrollment data is invalid"}), 409

    enrolled = list(entity.get("enrolled_students", []))
    for sid in add:
        if sid not in enrolled:
            enrolled.append(sid)
    for sid in remove:
        if sid in enrolled:
            enrolled.remove(sid)

    entity["enrolled_students"] = enrolled
    client.put(entity)
    return "", 200

# ENDPOINT 13 – GET /courses/:id/students  (admin or instructor)

@app.route("/courses/<int:course_id>/students", methods=["GET"])
@require_auth
def get_enrollment(payload, course_id):
    sub = payload["sub"]
    caller = get_user_from_sub(sub)
    if not caller:
        return jsonify({"Error": "You don't have permission on this resource"}), 403

    key    = client.key(KIND_COURSES, course_id)
    entity = client.get(key)
    if not entity:
        return jsonify({"Error": "Not found"}), 404

    is_admin      = caller.get("role") == "admin"
    is_instructor = (
        caller.get("role") == "instructor" and
        entity.get("instructor_id") == caller.key.id
    )
    if not is_admin and not is_instructor:
        return jsonify({"Error": "You don't have permission on this resource"}), 403

    enrolled = entity.get("enrolled_students", [])
    return jsonify(enrolled), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080, debug=True)
