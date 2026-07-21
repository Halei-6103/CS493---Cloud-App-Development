
from google.cloud import datastore

client = datastore.Client()
KIND = "users"

USERS = [
    {"sub": "auth0|6a249b9def061b9ec354288a", "role": "admin"},
    {"sub": "auth0|6a249bb0c461a165a76b9f52", "role": "instructor"},
    {"sub": "auth0|6a249bbf1c97ae70f2a4cbe5", "role": "instructor"},
    {"sub": "auth0|6a249bcc69e60bc40830d328", "role": "student"},
    {"sub": "auth0|6a249bdc1c97ae70f2a4cc01", "role": "student"},
    {"sub": "auth0|6a249beb69e60bc40830d33c", "role": "student"},
    {"sub": "auth0|6a249bfd1c97ae70f2a4cc20", "role": "student"},
    {"sub": "auth0|6a249c071c97ae70f2a4cc24", "role": "student"},
    {"sub": "auth0|6a249c11c461a165a76b9f8a", "role": "student"},
]

def populate():
    # Check if already populated
    query = client.query(kind=KIND)
    existing = list(query.fetch())
    if existing:
        print(f"Found {len(existing)} existing user(s) in Datastore. Skipping.")
        print("Delete them manually in the GCP console if you want to re-populate.")
        return

    for u in USERS:
        key    = client.key(KIND)           # auto-generated integer ID
        entity = datastore.Entity(key=key)
        entity.update({
            "sub":  u["sub"],
            "role": u["role"]
        })
        client.put(entity)
        print(f"Created {u['role']:12s}  id={entity.key.id}  sub={u['sub']}")

    print("\nDone! 9 users created.")

if __name__ == "__main__":
    populate()