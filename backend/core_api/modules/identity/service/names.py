"""R54 (the r53 review): a customer's name as people see it.

A phone sign-up used to be stored as "BhojanGo customer" and greeted as "Good afternoon, BhojanGo." Now
the app asks for a first name after the code (skippable once), a new account without one has an empty
name, and the old placeholder reads as no name everywhere (no stored row is rewritten).
"""
PLACEHOLDER_NAMES = frozenset({"bhojango customer", "customer", "bhojango"})


def real_name(full_name: str | None) -> str:
    """The name, or "" for none (empty, or a placeholder from before R54)."""
    name = (full_name or "").strip()
    return "" if name.lower() in PLACEHOLDER_NAMES else name


def first_and_initial(full_name: str | None) -> str | None:
    """What a restaurant or delivery partner sees: "Priya S." (first name, last initial), "Priya", or None."""
    parts = real_name(full_name).split()
    if not parts:
        return None
    return f"{parts[0]} {parts[-1][0]}." if len(parts) > 1 else parts[0]
