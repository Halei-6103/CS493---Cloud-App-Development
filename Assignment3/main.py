import os

import pymysql
import pymysql.err
from flask import Flask, jsonify, request
from google.cloud.sql.connector import Connector
from pymysql.cursors import DictCursor


app = Flask(__name__)

PAGE_SIZE = 3

ERR_MISSING_ATTR = {
    "Error": "The request body is missing at least one of the required attributes"
}
ERR_BUSINESS_NOT_FOUND = {"Error": "No business with this business_id exists"}
ERR_REVIEW_NOT_FOUND = {"Error": "No review with this review_id exists"}

_connector = None


def get_connector():
    global _connector
    if _connector is None:
        _connector = Connector()
    return _connector


def get_connection():
    return get_connector().connect(
        os.environ["INSTANCE_CONNECTION_NAME"],
        "pymysql",
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASS"],
        db=os.environ["DB_NAME"],
        cursorclass=DictCursor,
        charset="utf8mb4",
    )


def business_self(business_id):
    return f"https://{request.host}/businesses/{business_id}"


def review_self(review_id):
    return f"https://{request.host}/reviews/{review_id}"


def normalize_review_text(text):
    return "" if text is None else text


def business_row_to_json(row):
    return {
        "id": row["id"],
        "owner_id": row["owner_id"],
        "name": row["name"],
        "street_address": row["street_address"],
        "city": row["city"],
        "state": row["state"],
        "zip_code": int(row["zip_code"]),
        "self": business_self(row["id"]),
    }


def review_row_to_json(row):
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "stars": row["stars"],
        "review_text": normalize_review_text(row.get("review_text")),
        "self": review_self(row["id"]),
        "business": business_self(row["business_id"]),
    }


def parse_int_field(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and (value.isdigit() or (value.startswith("-") and value[1:].isdigit())):
        return int(value)
    return None


def parse_stars(value):
    n = parse_int_field(value)
    if n is None:
        return None
    if 1 <= n <= 5:
        return n
    return None


def require_non_empty_str(data, key):
    v = data.get(key)
    if v is None or (isinstance(v, str) and v.strip() == ""):
        return None
    if not isinstance(v, str):
        return None
    return v


@app.route("/businesses", methods=["POST"])
def create_business():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(ERR_MISSING_ATTR), 400

    owner_id = parse_int_field(data.get("owner_id"))
    name = require_non_empty_str(data, "name")
    street = require_non_empty_str(data, "street_address")
    city = require_non_empty_str(data, "city")
    state = require_non_empty_str(data, "state")
    zip_code = data.get("zip_code")
    if zip_code is None:
        return jsonify(ERR_MISSING_ATTR), 400
    zip_code = str(zip_code).strip()
    if zip_code == "":
        return jsonify(ERR_MISSING_ATTR), 400

    if owner_id is None or name is None or street is None or city is None or state is None:
        return jsonify(ERR_MISSING_ATTR), 400

    state = state.upper()
    if len(state) != 2:
        return jsonify(ERR_MISSING_ATTR), 400

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO businesses (owner_id, name, street_address, city, state, zip_code)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (owner_id, name, street, city, state, zip_code),
            )
            new_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()

    row = {
        "id": new_id,
        "owner_id": owner_id,
        "name": name,
        "street_address": street,
        "city": city,
        "state": state,
        "zip_code": zip_code,
    }
    return jsonify(business_row_to_json(row)), 201


@app.route("/businesses/<int:business_id>", methods=["GET"])
def get_business(business_id):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM businesses WHERE id = %s", (business_id,))
            row = cur.fetchone()
    finally:
        conn.close()

    if row is None:
        return jsonify(ERR_BUSINESS_NOT_FOUND), 404
    return jsonify(business_row_to_json(row)), 200


@app.route("/businesses", methods=["GET"])
def list_businesses():
    offset_raw = request.args.get("offset")
    if offset_raw is None:
        offset = 0
    else:
        try:
            offset = int(offset_raw)
        except (TypeError, ValueError):
            return jsonify(ERR_MISSING_ATTR), 400
        if offset < 0:
            return jsonify(ERR_MISSING_ATTR), 400

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT * FROM businesses
                ORDER BY id ASC
                LIMIT %s OFFSET %s
                """,
                (PAGE_SIZE + 1, offset),
            )
            rows = cur.fetchall()
    finally:
        conn.close()

    has_more = len(rows) > PAGE_SIZE
    entry_rows = rows[:PAGE_SIZE]
    payload = {"entries": [business_row_to_json(r) for r in entry_rows]}
    if has_more:
        next_offset = offset + PAGE_SIZE
        payload["next"] = f"https://{request.host}/businesses?offset={next_offset}&limit=3"

    return jsonify(payload), 200


@app.route("/businesses/<int:business_id>", methods=["PUT"])
def update_business(business_id):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(ERR_MISSING_ATTR), 400

    owner_id = parse_int_field(data.get("owner_id"))
    name = require_non_empty_str(data, "name")
    street = require_non_empty_str(data, "street_address")
    city = require_non_empty_str(data, "city")
    state = require_non_empty_str(data, "state")
    zip_code = data.get("zip_code")
    if zip_code is None:
        return jsonify(ERR_MISSING_ATTR), 400
    zip_code = str(zip_code).strip()
    if zip_code == "":
        return jsonify(ERR_MISSING_ATTR), 400

    if owner_id is None or name is None or street is None or city is None or state is None:
        return jsonify(ERR_MISSING_ATTR), 400

    state = state.upper()
    if len(state) != 2:
        return jsonify(ERR_MISSING_ATTR), 400

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE businesses SET
                    owner_id = %s,
                    name = %s,
                    street_address = %s,
                    city = %s,
                    state = %s,
                    zip_code = %s
                WHERE id = %s
                """,
                (owner_id, name, street, city, state, zip_code, business_id),
            )
            if cur.rowcount == 0:
                conn.rollback()
                return jsonify(ERR_BUSINESS_NOT_FOUND), 404
        conn.commit()
    finally:
        conn.close()

    row = {
        "id": business_id,
        "owner_id": owner_id,
        "name": name,
        "street_address": street,
        "city": city,
        "state": state,
        "zip_code": zip_code,
    }
    return jsonify(business_row_to_json(row)), 200


@app.route("/businesses/<int:business_id>", methods=["DELETE"])
def delete_business(business_id):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM businesses WHERE id = %s", (business_id,))
            if cur.rowcount == 0:
                conn.rollback()
                return jsonify(ERR_BUSINESS_NOT_FOUND), 404
        conn.commit()
    finally:
        conn.close()

    return "", 204


@app.route("/owners/<int:owner_id>/businesses", methods=["GET"])
def list_owner_businesses(owner_id):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM businesses WHERE owner_id = %s ORDER BY id ASC",
                (owner_id,),
            )
            rows = cur.fetchall()
    finally:
        conn.close()

    return jsonify([business_row_to_json(r) for r in rows]), 200


@app.route("/reviews", methods=["POST"])
def create_review():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(ERR_MISSING_ATTR), 400

    user_id = parse_int_field(data.get("user_id"))
    business_id = parse_int_field(data.get("business_id"))
    stars = parse_stars(data.get("stars"))

    if user_id is None or business_id is None or stars is None:
        return jsonify(ERR_MISSING_ATTR), 400

    review_text = data.get("review_text")
    if review_text is not None:
        if not isinstance(review_text, str):
            return jsonify(ERR_MISSING_ATTR), 400
        if len(review_text) > 1000:
            return jsonify(ERR_MISSING_ATTR), 400

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            try:
                cur.execute(
                    """
                    INSERT INTO reviews (user_id, business_id, stars, review_text)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (user_id, business_id, stars, review_text),
                )
                new_id = cur.lastrowid
            except pymysql.err.IntegrityError as exc:
                conn.rollback()
                code = exc.args[0]
                if code == 1062:
                    return jsonify({"Error": "You have already submitted a review for this business. You can update your previous review, or delete it and submit a new review"}), 409
                if code == 1452:
                    return jsonify(ERR_BUSINESS_NOT_FOUND), 404
                raise
        conn.commit()
    finally:
        conn.close()

    row = {
        "id": new_id,
        "user_id": user_id,
        "business_id": business_id,
        "stars": stars,
        "review_text": review_text,
    }
    payload = {
        "id": row["id"],
        "user_id": row["user_id"],
        "stars": row["stars"],
        "review_text": normalize_review_text(review_text),
        "self": review_self(row["id"]),
        "business": business_self(row["business_id"]),
    }
    return jsonify(payload), 201


@app.route("/reviews/<int:review_id>", methods=["GET"])
def get_review(review_id):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM reviews WHERE id = %s", (review_id,))
            row = cur.fetchone()
    finally:
        conn.close()

    if row is None:
        return jsonify(ERR_REVIEW_NOT_FOUND), 404
    return jsonify(review_row_to_json(row)), 200


@app.route("/reviews/<int:review_id>", methods=["PUT"])
def update_review(review_id):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(ERR_MISSING_ATTR), 400

    stars = parse_stars(data.get("stars"))
    if stars is None:
        return jsonify(ERR_MISSING_ATTR), 400

    review_text = data.get("review_text")
    if review_text is not None:
        if not isinstance(review_text, str):
            return jsonify(ERR_MISSING_ATTR), 400
        if len(review_text) > 1000:
            return jsonify(ERR_MISSING_ATTR), 400

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            if review_text is None and "review_text" not in data:
                cur.execute(
                    "UPDATE reviews SET stars = %s WHERE id = %s",
                    (stars, review_id),
                )
            else:
                cur.execute(
                    "UPDATE reviews SET stars = %s, review_text = %s WHERE id = %s",
                    (stars, review_text, review_id),
                )
            if cur.rowcount == 0:
                conn.rollback()
                return jsonify(ERR_REVIEW_NOT_FOUND), 404
        conn.commit()
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM reviews WHERE id = %s", (review_id,))
            row = cur.fetchone()
    finally:
        conn.close()

    return jsonify(review_row_to_json(row)), 200


@app.route("/reviews/<int:review_id>", methods=["DELETE"])
def delete_review(review_id):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM reviews WHERE id = %s", (review_id,))
            if cur.rowcount == 0:
                conn.rollback()
                return jsonify(ERR_REVIEW_NOT_FOUND), 404
        conn.commit()
    finally:
        conn.close()

    return "", 204


@app.route("/users/<int:user_id>/reviews", methods=["GET"])
def list_user_reviews(user_id):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM reviews WHERE user_id = %s ORDER BY id ASC",
                (user_id,),
            )
            rows = cur.fetchall()
    finally:
        conn.close()

    return jsonify([review_row_to_json(r) for r in rows]), 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    app.run(host="0.0.0.0", port=port, debug=False)
