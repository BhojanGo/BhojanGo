"""Firebase app for FCM push (shared/providers/push.py FcmPush sends)."""
import base64
import json

import structlog

from shared.config import get_settings

logger = structlog.get_logger(__name__)
settings = get_settings()

_firebase_app = None


def get_firebase_app():  # type: ignore[no-untyped-def]
    global _firebase_app
    if _firebase_app is not None:
        return _firebase_app

    if not settings.worker.FIREBASE_PROJECT_ID or settings.APP_ENV in ("test", "development"):
        logger.debug("firebase_mock_mode")
        return None

    import firebase_admin

    _firebase_app = firebase_admin.initialize_app(_credential(), {"projectId": settings.worker.FIREBASE_PROJECT_ID})
    return _firebase_app


FCM_SCOPES = ["https://www.googleapis.com/auth/firebase.messaging", "https://www.googleapis.com/auth/cloud-platform"]


def _credential():  # type: ignore[no-untyped-def]
    """Keyless (R59: FIREBASE_CREDENTIALS_CONFIG_B64, a federation config with no secret in it) when set,
    else the service-account key fields."""
    from firebase_admin import credentials

    w = settings.worker
    if w.FIREBASE_CREDENTIALS_CONFIG_B64:
        return federated_credential(json.loads(base64.b64decode(w.FIREBASE_CREDENTIALS_CONFIG_B64)))
    return credentials.Certificate({
        "type": "service_account",
        "project_id": w.FIREBASE_PROJECT_ID,
        "private_key_id": w.FIREBASE_PRIVATE_KEY_ID,
        "private_key": w.FIREBASE_PRIVATE_KEY.replace("\\n", "\n"),
        "client_email": w.FIREBASE_CLIENT_EMAIL,
        "token_uri": "https://oauth2.googleapis.com/token",
    })


def federated_credential(info: dict):  # type: ignore[no-untyped-def]
    """Google credentials from a Workload Identity Federation config (firebase_admin takes them as they are;
    google-auth does the token exchange with the server's own cloud identity)."""
    if info.get("type") != "external_account":
        raise ValueError("FIREBASE_CREDENTIALS_CONFIG_B64 is not an external_account config")
    # from_info builds without network calls (load_credentials_from_dict would ask for the project id).
    if str(info.get("credential_source", {}).get("environment_id", "")).startswith("aws"):
        from google.auth import aws

        return aws.Credentials.from_info(info, scopes=FCM_SCOPES)
    from google.auth import identity_pool

    return identity_pool.Credentials.from_info(info, scopes=FCM_SCOPES)
