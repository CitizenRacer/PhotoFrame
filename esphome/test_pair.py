"""No network, account, or device required. Exercise the local pairing sequence."""
from pathlib import Path
import tempfile
from unittest.mock import patch
import pair


def check():
    # A restricted API must fail before album selection without exposing the response.
    with patch.object(pair.requests, "request") as request:
        request.return_value.status_code = 403
        request.return_value.json.return_value = {"error": {"message": "synthetic detail"}}
        try:
            pair.call("POST", pair.API+"devices")
        except SystemExit as exc:
            assert "Partner Program" in str(exc) and "synthetic detail" not in str(exc)
        else:
            raise AssertionError("Denied registration unexpectedly succeeded")
    replies = [
        dict(verification_url="https://google.com/device", user_code="demo",
             device_code="synthetic", expires_in=100),
        dict(error="slow_down"), dict(error="authorization_pending"),
        dict(access_token="sample", refresh_token="fixture"),
        dict(id="test", settingsUri="https://photos.google.com/"),
        dict(id="test", mediaSourcesSet=True, mediaSources=[dict(displayName="Photo Frame")]),
        dict(mediaItems=[]),
    ]
    with patch.object(pair, "call", side_effect=replies) as api, patch.object(
            pair, "show_qr") as qr, patch.object(pair.time, "sleep") as wait:
        fields = pair.pair("example", "example")
        assert qr.call_count == 2 and wait.call_args_list[1].args == (10,)
        assert api.call_args.kwargs["params"]["deviceId"] == fields["device"] == "test"
        assert fields["refresh"] == "fixture"
        with tempfile.TemporaryDirectory() as tmp:
            image = pair.generate(Path(tmp), dict(fields, portal="synthetic-only"))
            assert image.stat().st_size == 0x6000
    print("PASS synthetic OAuth, device creation, source polling and settings partition")


if __name__ == "__main__":
    check()
