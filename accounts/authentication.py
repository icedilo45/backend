import os
import json
import logging
import firebase_admin
from firebase_admin import credentials, auth
from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework import authentication

User = get_user_model()
logger = logging.getLogger(__name__)

_firebase_app = None


def _load_service_account_dict():
    """Load Firebase service account from env JSON (Railway) or local file."""
    # Prefer process env (always current on Railway), then Django settings
    for key in (
        "FIREBASE_CREDENTIALS_JSON",
        "FIREBASE_SERVICE_ACCOUNT_JSON",
        "GOOGLE_APPLICATION_CREDENTIALS_JSON",
    ):
        raw = (os.environ.get(key) or "").strip()
        if not raw:
            raw = (getattr(settings, key, None) or "")
            if isinstance(raw, str):
                raw = raw.strip()
            else:
                raw = ""
        if not raw:
            continue

        # Remove accidental wrapping quotes from dashboard paste
        if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in ("'", '"'):
            if not raw.startswith("{"):
                raw = raw[1:-1].strip()

        try:
            info = json.loads(raw)
        except json.JSONDecodeError as exc:
            logger.warning(
                "%s is not valid JSON: %s (length=%s)", key, exc, len(raw)
            )
            continue

        if isinstance(info, dict) and info.get("type") == "service_account":
            logger.info(
                "Firebase Admin: loaded from %s (project_id=%s)",
                key,
                info.get("project_id"),
            )
            return info
        logger.warning("%s JSON is not a service_account object", key)

    # Local file fallback
    candidates = [
        os.environ.get("FIREBASE_CREDENTIALS_PATH", ""),
        os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", ""),
        getattr(settings, "FIREBASE_CREDENTIALS_PATH", "") or "",
        "/app/firebase-service-account.json",
    ]
    base = getattr(settings, "BASE_DIR", None)
    if base is not None:
        candidates.append(str(base / "firebase-service-account.json"))

    for path in candidates:
        path = (path or "").strip()
        if not path or not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                info = json.load(f)
            if isinstance(info, dict) and info.get("type") == "service_account":
                logger.info("Firebase Admin: loaded from file %s", path)
                return info
        except Exception as exc:
            logger.warning("Could not read %s: %s", path, exc)

    return None


def get_firebase_app():
    global _firebase_app
    if _firebase_app is not None:
        return _firebase_app

    info = _load_service_account_dict()
    if not info:
        logger.warning(
            "Firebase Admin not configured. "
            "Set FIREBASE_CREDENTIALS_JSON on the Railway backend service "
            "(full service-account JSON). "
            "os.environ has key: %s length: %s",
            "FIREBASE_CREDENTIALS_JSON" in os.environ,
            len(os.environ.get("FIREBASE_CREDENTIALS_JSON") or ""),
        )
        return None

    try:
        cred = credentials.Certificate(info)
        try:
            _firebase_app = firebase_admin.get_app()
        except ValueError:
            _firebase_app = firebase_admin.initialize_app(cred)
        return _firebase_app
    except Exception:
        logger.exception("Firebase Admin initialize_app failed")
        return None


class FirebaseAuthentication(authentication.BaseAuthentication):
    """Authorization: Bearer <Firebase ID token> → Django User (get_or_create)."""

    def authenticate(self, request):
        auth_header = request.META.get("HTTP_AUTHORIZATION", "")
        if not auth_header.startswith("Bearer "):
            return None

        id_token = auth_header.split("Bearer ", 1)[1].strip()
        if not id_token:
            return None

        app = get_firebase_app()
        if app is None:
            logger.warning(
                "Bearer token present but Firebase Admin not configured."
            )
            return None

        try:
            decoded = auth.verify_id_token(id_token)
        except Exception as exc:
            logger.warning("Firebase token verification failed: %s", exc)
            return None

        uid = decoded.get("uid")
        if not uid:
            return None

        email = decoded.get("email", "") or ""
        name = decoded.get("name", "") or ""

        user, created = User.objects.get_or_create(
            firebase_uid=uid,
            defaults={
                "username": uid,
                "email": email or f"{uid}@firebase.local",
                "first_name": (name.split(" ")[0] if name else ""),
                "last_name": (
                    " ".join(name.split(" ")[1:]) if name and " " in name else ""
                ),
            },
        )
        if created:
            logger.info(
                "Created Django user firebase_uid=%s email=%s", uid, email
            )

        if email and user.email != email:
            user.email = email
            user.save(update_fields=["email"])

        return (user, None)
