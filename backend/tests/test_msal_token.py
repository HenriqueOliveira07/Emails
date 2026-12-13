from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from app.services.email_reader import MSALAuthenticator


def test_token_expiry_handles_real_expires_in():
    """Regressão: expires_in=3599 lançava ValueError ('second must be in 0..59')."""
    with patch("app.services.email_reader.msal.ConfidentialClientApplication") as app_cls:
        app = MagicMock()
        app.acquire_token_for_client.return_value = {"access_token": "tok", "expires_in": 3599}
        app_cls.return_value = app
        auth = MSALAuthenticator()
        assert auth.get_token() == "tok"
        remaining = (auth._token_expiry - datetime.now(timezone.utc)).total_seconds()
        assert 3500 < remaining <= 3599
        # segunda chamada usa cache
        auth.get_token()
        assert app.acquire_token_for_client.call_count == 1
