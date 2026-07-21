from flask import Flask, jsonify, request
from google.cloud import datastore


app = Flask(__name__)
client = datastore.Client()


BUSINESS_KIND = "businesses"
REVIEW_KIND = "reviews"

REQUIRED_BUSINESS_FIELDS = [
    "owner_id",
    "name",
    "street_address",
    "city",
    "state",
    "zip_code",
]
REQUIRED_REVIEW_FIELDS = ["user_id", "business_id", "stars"]

MISSING_ATTR_ERROR = {
    "Error": "The request body is missing at least one of the required attributes"
}
BUSINESS_NOT_FOUND_ERROR = {"Error": "No business with this business_id exists"}
REVIEW_NOT_FOUND_ERROR = {"Error": "No review with this review_id exists"}
DUPLICATE_REVIEW_ERROR = {
    "Error": (
        "You have already submitted a review for this business. "
        "You can update your previous review, or delete it and submit a new review"
    )
}


def entity_to_dict(entity):
    result = dict(entity)
    result["id"] = entity.key.id
    return result


def parse_int(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def has_required_fields(data, required_fields):
    return all(field in data for field in required_fields)


def validate_stars(stars):
    stars_int = parse_int(stars)
    if stars_int is None:
        return None
    if 0 <= stars_int <= 5:
        return stars_int
    return None


def get_business_or_404(business_id):
    business_key = client.key(BUSINESS_KIND, int(business_id))
    business = client.get(business_key)
    if business is None:
        return None
    return business


def get_review_or_404(review_id):
    review_key = client.key(REVIEW_KIND, int(review_id))
    review = client.get(review_key)
    if review is None:
        return None
    return review


@app.route("/businesses", methods=["POST"])
def create_business():
    content = request.get_json(silent=True)
    if not isinstance(content, dict) or not has_required_fields(content, REQUIRED_BUSINESS_FIELDS):
        return jsonify(MISSING_ATTR_ERROR), 400

    owner_id = parse_int(content.get("owner_id"))
    zip_code = parse_int(content.get("zip_code"))
    if owner_id is None or zip_code is None:
        return jsonify(MISSING_ATTR_ERROR), 400

    business_key = client.key(BUSINESS_KIND)
    new_business = datastore.Entity(key=business_key)
    new_business.update(
        {
            "owner_id": owner_id,
            "name": content.get("name"),
            "street_address": content.get("street_address"),
            "city": content.get("city"),
            "state": content.get("state"),
            "zip_code": zip_code,
        }
    )
    client.put(new_business)
    return jsonify(entity_to_dict(new_business)), 201


@app.route("/businesses/<business_id>", methods=["GET"])
def get_business(business_id):
    business = get_business_or_404(business_id)
    if business is None:
        return jsonify(BUSINESS_NOT_FOUND_ERROR), 404
    return jsonify(entity_to_dict(business)), 200


@app.route("/businesses", methods=["GET"])
def list_businesses():
    query = client.query(kind=BUSINESS_KIND)
    businesses = [entity_to_dict(business) for business in query.fetch()]
    return jsonify(businesses), 200


@app.route("/businesses/<business_id>", methods=["PUT"])
def update_business(business_id):
    content = request.get_json(silent=True)
    if not isinstance(content, dict) or not has_required_fields(content, REQUIRED_BUSINESS_FIELDS):
        return jsonify(MISSING_ATTR_ERROR), 400

    business = get_business_or_404(business_id)
    if business is None:
        return jsonify(BUSINESS_NOT_FOUND_ERROR), 404

    owner_id = parse_int(content.get("owner_id"))
    zip_code = parse_int(content.get("zip_code"))
    if owner_id is None or zip_code is None:
        return jsonify(MISSING_ATTR_ERROR), 400

    business.update(
        {
            "owner_id": owner_id,
            "name": content.get("name"),
            "street_address": content.get("street_address"),
            "city": content.get("city"),
            "state": content.get("state"),
            "zip_code": zip_code,
        }
    )
    client.put(business)
    return jsonify(entity_to_dict(business)), 200


@app.route("/businesses/<business_id>", methods=["DELETE"])
def delete_business(business_id):
    business = get_business_or_404(business_id)
    if business is None:
        return jsonify(BUSINESS_NOT_FOUND_ERROR), 404

    review_query = client.query(kind=REVIEW_KIND)
    review_query.add_filter("business_id", "=", int(business_id))
    reviews = list(review_query.fetch())
    for review in reviews:
        client.delete(review.key)

    client.delete(business.key)
    return "", 204


@app.route("/owners/<owner_id>/businesses", methods=["GET"])
def get_owner_businesses(owner_id):
    owner_id_int = parse_int(owner_id)
    if owner_id_int is None:
        return jsonify([]), 200

    query = client.query(kind=BUSINESS_KIND)
    query.add_filter("owner_id", "=", owner_id_int)
    businesses = [entity_to_dict(business) for business in query.fetch()]
    return jsonify(businesses), 200


@app.route("/reviews", methods=["POST"])
def create_review():
    content = request.get_json(silent=True)
    if not isinstance(content, dict) or not has_required_fields(content, REQUIRED_REVIEW_FIELDS):
        return jsonify(MISSING_ATTR_ERROR), 400

    user_id = parse_int(content.get("user_id"))
    business_id = parse_int(content.get("business_id"))
    stars = validate_stars(content.get("stars"))
    if user_id is None or business_id is None or stars is None:
        return jsonify(MISSING_ATTR_ERROR), 400

    business = get_business_or_404(business_id)
    if business is None:
        return jsonify(BUSINESS_NOT_FOUND_ERROR), 404

    duplicate_query = client.query(kind=REVIEW_KIND)
    duplicate_query.add_filter("user_id", "=", user_id)
    duplicate_query.add_filter("business_id", "=", business_id)
    existing_reviews = list(duplicate_query.fetch(limit=1))
    if existing_reviews:
        return jsonify(DUPLICATE_REVIEW_ERROR), 409

    review_key = client.key(REVIEW_KIND)
    new_review = datastore.Entity(key=review_key)
    new_review_data = {
        "user_id": user_id,
        "business_id": business_id,
        "stars": stars,
    }
    if "review_text" in content:
        new_review_data["review_text"] = content.get("review_text")
    new_review.update(new_review_data)
    client.put(new_review)
    return jsonify(entity_to_dict(new_review)), 201


@app.route("/reviews/<review_id>", methods=["GET"])
def get_review(review_id):
    review = get_review_or_404(review_id)
    if review is None:
        return jsonify(REVIEW_NOT_FOUND_ERROR), 404
    return jsonify(entity_to_dict(review)), 200


@app.route("/reviews/<review_id>", methods=["PUT"])
def update_review(review_id):
    content = request.get_json(silent=True)
    if not isinstance(content, dict) or "stars" not in content:
        return jsonify(MISSING_ATTR_ERROR), 400

    review = get_review_or_404(review_id)
    if review is None:
        return jsonify(REVIEW_NOT_FOUND_ERROR), 404

    stars = validate_stars(content.get("stars"))
    if stars is None:
        return jsonify(MISSING_ATTR_ERROR), 400

    review["stars"] = stars
    if "review_text" in content:
        review["review_text"] = content.get("review_text")
    client.put(review)
    return jsonify(entity_to_dict(review)), 200


@app.route("/reviews/<review_id>", methods=["DELETE"])
def delete_review(review_id):
    review = get_review_or_404(review_id)
    if review is None:
        return jsonify(REVIEW_NOT_FOUND_ERROR), 404
    client.delete(review.key)
    return "", 204


@app.route("/users/<user_id>/reviews", methods=["GET"])
def get_user_reviews(user_id):
    user_id_int = parse_int(user_id)
    if user_id_int is None:
        return jsonify([]), 200

    query = client.query(kind=REVIEW_KIND)
    query.add_filter("user_id", "=", user_id_int)
    reviews = [entity_to_dict(review) for review in query.fetch()]
    return jsonify(reviews), 200


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8080, debug=True)
