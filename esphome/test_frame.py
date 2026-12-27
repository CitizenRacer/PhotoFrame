"""Exercise the installer with synthetic media, a disposable key and no network."""
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock

from PIL import Image
import frame


def sample(size=(1200, 1600), progressive=False):
    """Produce JPEGs with the same dimensions and encoding constraints as the frame."""
    output = BytesIO()
    Image.new("RGB", size, "blue").save(output, "JPEG", progressive=progressive)
    return output.getvalue()


class Installer(unittest.TestCase):
    def test_formats(self):
        self.assertTrue(frame.compatible(sample()))
        for data in (sample((1600, 1200)), sample(progressive=True), sample()[:500], b'x'*(2**21+1)):
            self.assertFalse(frame.compatible(data))

    def test_signer(self):
        # Never use the owner's key during automated tests.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.multiple(frame, HOME=root, HERE=root, PIN=root/"pin", KEY=root/"key"):
                public = frame.initialize()
                self.assertEqual(public.public_numbers(), frame.initialize().public_numbers())
                frame.PIN.write_text("wrong")
                with self.assertRaises(SystemExit):
                    frame.initialize()
                frame.KEY.unlink()
                with self.assertRaises(SystemExit):
                    frame.initialize()

    def test_check_cleanup(self):
        # An unsuccessful media check must not leak a permanent registration.
        created = dict(id="temporary", settingsUri="https://photos.google.com/",
                       mediaSourcesSet=True, mediaSources=[dict(displayName="Photo Frame")])
        with patch.object(frame.pair, "authorize", return_value=dict(
                access_token="dummy", refresh_token="demo")), patch.object(
                frame.pair, "call", side_effect=[created, {}, {}]) as api, patch.object(
                frame.pair, "show_qr"):
            with self.assertRaises(ValueError):
                frame.pair.pair("demo", "demo", test=MagicMock(side_effect=ValueError))
            self.assertEqual(api.call_args.args, ("DELETE", frame.pair.API+"devices/temporary"))

    def test_usb_order(self):
        # A factory image overlaps settings. Check order and keep credentials
        # out of command arguments, including a failure before the first write.
        with tempfile.TemporaryDirectory() as tmp:
            client = Path(tmp)/"example.json"
            client.write_text('{"installed":{"client_id":"sample","client_secret":"fixture"}}')
            argv = ["frame.py", "install", "--client", str(client), "--port", "test-usb"]
            with patch.object(frame.sys, "argv", argv), patch.object(
                    frame.pair, "pair", return_value={"refresh": "fixture"}), patch.object(
                    frame, "preflight") as check, patch.object(frame, "build",
                    return_value=(Path("factory.bin"), b"test")), patch.object(
                    frame.getpass, "getpass", return_value="example-hotspot"), patch.object(
                    frame.pair, "generate", return_value=Path("settings.bin")), patch.object(
                    frame.subprocess, "run") as usb, patch.object(frame.os, "umask"):
                check.side_effect = SystemExit("no portrait")
                with self.assertRaises(SystemExit):
                    frame.main()
                usb.assert_not_called()
                check.side_effect = None
                frame.main()
                self.assertEqual([call.args[0][-2:] for call in usb.call_args_list],
                                 [["0x0", "factory.bin"], ["0x420000", "settings.bin"]])
                self.assertNotIn("fixture", str(usb.call_args_list))

    def test_release(self):
        # Emulate both first publication and replacement without reaching GitHub.
        for listing, expected in ((b"[]", "create"), (b'[{"tagName":"ambient-ota"}]', "upload")):
            def fake_run(args, check):
                self.assertTrue(check)
                if args[2] == "download":
                    (Path(args[-1])/"ambient.bin").write_bytes(b"sample")
                else:
                    self.assertEqual(args[2], expected)
                    self.assertEqual(Path(args[4]).read_bytes(), b"sample")
            with patch.object(frame.subprocess, "check_output", return_value=listing), patch.object(
                    frame.subprocess, "run", side_effect=fake_run):
                frame.publish(b"sample")

    def test_selection(self):
        # Skip landscape, square and foreign URLs. Do not send Google auth to the media host.
        def item(w, h, host):
            return {"mediaFile": {"baseUrl": "https://"+host+"/test", "mimeType": "image/jpeg",
                                  "mediaFileMetadata": {"width": w, "height": h}}}
        host = "lh3.googleusercontent.com"
        items = [item(2, 1, host), item(1, 1, host), item(1, 2, "example.org"), item(1, 2, host)]
        replies = [{"access_token": "dummy"}, {"mediaSources": [{"displayName": "Photo Frame"}]},
                   {"mediaItems": items}]
        response = MagicMock(status_code=200, raw=BytesIO(sample()))
        with patch.object(frame.pair, "call", side_effect=replies), patch.object(frame.requests, "get") as get:
            get.return_value.__enter__.return_value = response
            frame.preflight(dict.fromkeys(("client", "secret", "refresh", "device"), "demo"))
            self.assertEqual(get.call_count, 1)
            self.assertEqual(get.call_args.args[0], "https://"+host+"/test=w1200-h1600-c")
            self.assertNotIn("Authorization", get.call_args.kwargs["headers"])
            self.assertFalse(get.call_args.kwargs["allow_redirects"])


if __name__ == "__main__":
    unittest.main()
