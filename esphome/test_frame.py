"""Exercise the installer with synthetic media, a disposable key and no network."""
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock

from PIL import Image
import frame


class Installer(unittest.TestCase):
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
            client.write_text('{"origin":"fixture","key":"example","cert":"sample"}')
            argv = ["frame.py", "install", "--pairing", str(client), "--port", "test-usb"]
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

    def test_slots(self):
        # Validate the wire format and fail closed on a bad CRC or redirect.
        import zlib
        pixels = bytes([0x15])*960000
        data = b"PF01"+len(pixels).to_bytes(4, "big")+zlib.crc32(pixels).to_bytes(4, "big")+pixels
        fields = dict(cert="test", key="fixture", origin="a"*64)
        with patch.object(frame.requests, "Session") as session:
            get = session.return_value.__enter__.return_value.get
            response = get.return_value.__enter__.return_value
            response.status_code = 200
            response.raw.read.return_value = data
            frame.preflight(fields)
            self.assertEqual(get.call_count, 2)
            self.assertFalse(get.call_args.kwargs["allow_redirects"])
            response.raw.read.return_value = data[:-1]+bytes([1])
            with self.assertRaises(SystemExit):
                frame.preflight(fields)
            response.status_code = 302
            with self.assertRaises(SystemExit):
                frame.preflight(fields)


if __name__ == "__main__":
    unittest.main()
