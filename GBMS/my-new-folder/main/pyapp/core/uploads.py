import os
import uuid


def upload_to(folder, filename):
    """Random file names: not guessable, no user-controlled paths."""
    ext = os.path.splitext(filename)[1].lower()
    return f"{folder}/{uuid.uuid4().hex}{ext}"
