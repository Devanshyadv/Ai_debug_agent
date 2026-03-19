"""
Null dereference / KeyError — dict access without .get() causing KeyError.

INTENDED BEHAVIOR:
  UserProfile manages user data. get_user_display_name(user_id) should return
  a display name string like "John D." even when some fields are missing.
  process_users(users) should process a list of user dicts without crashing
  on missing optional fields.

ACTUAL BEHAVIOR:
  Direct dict key access (user["field"]) raises KeyError when optional fields
  like "middle_name", "nickname", or "preferences" are absent. The system
  crashes on any user record that doesn't have all expected fields.
"""

from __future__ import annotations

from typing import Optional


class UserProfile:
    """Manages user profile data."""

    def __init__(self, data: dict) -> None:
        self.data = data

    def get_display_name(self) -> str:
        """Build display name from user data."""
        first = self.data["first_name"]       # BUG: KeyError if missing
        last = self.data["last_name"]         # BUG: KeyError if missing
        middle = self.data["middle_name"]     # BUG: optional field, often absent
        nickname = self.data["nickname"]      # BUG: optional field

        if nickname:
            return f'"{nickname}" {first} {last[0]}.'
        if middle:
            return f"{first} {middle[0]}. {last}"
        return f"{first} {last[0]}."

    def get_email(self) -> str:
        """Get user email address."""
        # BUG: contact_info and email may not exist
        return self.data["contact_info"]["email"]

    def get_preferences(self) -> dict:
        """Get user preferences, returning defaults for missing ones."""
        prefs = self.data["preferences"]            # BUG: KeyError if no preferences key
        theme = prefs["theme"]                       # BUG: KeyError if no theme
        notifications = prefs["notifications"]       # BUG: KeyError if no notifications
        language = prefs["language"]                 # BUG: KeyError if no language
        return {"theme": theme, "notifications": notifications, "language": language}


def get_user_display_name(user_id: str, user_db: dict[str, dict]) -> str:
    """Look up and return the display name for a user."""
    # BUG: no check if user_id exists in db
    user_data = user_db[user_id]
    profile = UserProfile(user_data)
    return profile.get_display_name()


def process_users(users: list[dict]) -> list[dict]:
    """Process a list of user records and return enriched data."""
    results = []
    for user in users:
        # BUG: direct access to potentially missing fields
        result = {
            "id": user["id"],
            "name": user["first_name"] + " " + user["last_name"],
            "email": user["contact_info"]["email"],
            "age": user["age"],
            "city": user["address"]["city"],
        }
        results.append(result)
    return results


if __name__ == "__main__":
    # Some users have complete data, some have missing optional fields
    user_db = {
        "u1": {
            "id": "u1",
            "first_name": "Alice",
            "last_name": "Smith",
            "age": 30,
            "contact_info": {"email": "alice@example.com"},
            "address": {"city": "Boston"},
        },
        "u2": {
            "id": "u2",
            "first_name": "Bob",
            # Missing: last_name, contact_info, address, age
        },
    }

    print("Processing users:")
    users_list = list(user_db.values())

    try:
        results = process_users(users_list)
        for r in results:
            print(f"  {r}")
    except KeyError as e:
        print(f"  ERROR: Missing key {e}")

    print("\nDisplay names:")
    for uid in ["u1", "u2", "u3"]:  # u3 doesn't exist
        try:
            name = get_user_display_name(uid, user_db)
            print(f"  {uid}: {name}")
        except KeyError as e:
            print(f"  {uid}: ERROR - KeyError: {e}")
