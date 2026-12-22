"""R59: the worker reaches FCM without a key, from a federation config (no secret in it)."""
import base64
import json

import pytest

from app.services import fcm

CONFIG = {
    "type": "external_account",
    "audience": "//iam.googleapis.com/projects/1/locations/global/workloadIdentityPools/aws-qa/providers/qa-server",
    "subject_token_type": "urn:ietf:params:aws:token-type:aws4_request",
    "token_url": "https://sts.googleapis.com/v1/token",
    "service_account_impersonation_url": "https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/x@p.iam.gserviceaccount.com:generateAccessToken",
    "credential_source": {"environment_id": "aws1", "region_url": "http://169.254.169.254/latest/meta-data/placement/availability-zone",
                          "url": "http://169.254.169.254/latest/meta-data/iam/security-credentials",
                          "regional_cred_verification_url": "https://sts.{region}.amazonaws.com?Action=GetCallerIdentity&Version=2011-06-15",
                          "imdsv2_session_token_url": "http://169.254.169.254/latest/api/token"},
}


def test_a_federation_config_gives_credentials_without_any_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fcm.settings.worker, "FIREBASE_CREDENTIALS_CONFIG_B64", base64.b64encode(json.dumps(CONFIG).encode()).decode())
    monkeypatch.setattr(fcm.settings.worker, "FIREBASE_PRIVATE_KEY", "")
    cred = fcm._credential()
    import google.auth.aws

    assert isinstance(cred, google.auth.aws.Credentials)
    assert "firebase.messaging" in " ".join(cred.scopes or [])


def test_anything_but_a_federation_config_is_refused() -> None:
    with pytest.raises(ValueError):
        fcm.federated_credential({"type": "service_account"})


def test_firebase_admin_takes_the_federated_credential(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real path: initialize_app accepts google-auth credentials as they are (no network until a send)."""
    import firebase_admin

    monkeypatch.setattr(fcm.settings.worker, "FIREBASE_CREDENTIALS_CONFIG_B64", base64.b64encode(json.dumps(CONFIG).encode()).decode())
    app = firebase_admin.initialize_app(fcm._credential(), {"projectId": "bhojango-test"}, name="r59-keyless-test")
    try:
        assert app.project_id == "bhojango-test"
    finally:
        firebase_admin.delete_app(app)
