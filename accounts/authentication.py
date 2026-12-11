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


def get_firebase_app():
    global _firebase_app
    if _firebase_app is not None:
        return _firebase_app

    # 1) Railway / production: full JSON in env
    raw = (os.environ.get("FIREBASE_CREDENTIALS_JSON") or "").strip()
    if not raw:
        raw = (getattr(settings, "FIREBASE_CREDENTIALS_JSON", None) or "")
        raw = raw.strip() if isinstance(raw, str) else ""

    if raw:
        try:
            info = json.loads(raw)
            cred = credentials.Certificate(info)
            try:
                _firebase_app = firebase_admin.get_app()
            except ValueError:
                _firebase_app = firebase_admin.initialize_app(cred)
            logger.info(
                "Firebase Admin ready (project_id=%s)",
                info.get("project_id"),
            )
            return _firebase_app
        except Exception:
            logger.exception("FIREBASE_CREDENTIALS_JSON failed to initialize")

    # 2) Local file fallback
    cred_path = (
        os.environ.get("FIREBASE_CREDENTIALS_PATH")
        or getattr(settings, "FIREBASE_CREDENTIALS_PATH", "")
        or ""
    )
    if cred_path and os.path.isfile(cred_path):
        try:
            cred = credentials.Certificate(cred_path)
            try:
                _firebase_app = firebase_admin.get_app()
            except ValueError:
                _firebase_app = firebase_admin.initialize_app(cred)
            logger.info("Firebase Admin ready from file %s", cred_path)
            return _firebase_app
        except Exception:
            logger.exception("Firebase file credentials failed")

    logger.warning(
        "Firebase Admin not configured (JSON len=%s, path=%s)",
        len(os.environ.get("FIREBASE_CREDENTIALS_JSON") or ""),
        cred_path,
    )
    return None


class FirebaseAuthentication(authentication.BaseAuthentication):
    """Authorization: Bearer <Firebase ID token> → Django User."""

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
            logger.info("Created Django user uid=%s email=%s", uid, email)

        if email and user.email != email:
            user.email = email
            user.save(update_fields=["email"])

        return (user, None)
    