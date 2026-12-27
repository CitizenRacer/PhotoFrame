"""USB provisioning from an activated ESP-IDF shell. Never persist inputs in Git."""
import csv
import getpass
from ipaddress import IPv4Address, IPv4Network
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


def main(port):
    # Do not put passwords on the command line or in generated build files.
    # A separate setup password protects the temporary hotspot. Home and
    # work credentials are entered later, directly on the frame.
    key = getpass.getpass("Choose a PhotoFrame-Setup password (12-63 printable ASCII characters): ")
    if not 12 <= len(key) <= 63 or not key.isascii() or not key.isprintable():
        raise SystemExit("Invalid setup password")
    if key != getpass.getpass("Confirm setup password: "):
        raise SystemExit("Passwords did not match")
    fields = {"setup_key": key, "first": "yes"}
    addr = IPv4Address(input("Photo server Tailscale IPv4: ").strip())
    if addr not in IPv4Network("100.64.0.0/10"):
        raise SystemExit("Expected a tailnet address")
    fields["server"] = str(addr)
    fields["auth"] = getpass.getpass("One-use frame auth key (blank if already enrolled): ").strip()
    if len(fields["auth"]) > 191:
        raise SystemExit("Auth key too long")
    generator = Path(os.environ["IDF_PATH"]) / "components/nvs_flash/nvs_partition_generator/nvs_partition_gen.py"
    # Generate in a private scratch directory and destroy it even if USB fails.
    with TemporaryDirectory() as tmp:
        source = Path(tmp) / "settings.csv"
        image = Path(tmp) / "settings.bin"
        with source.open("w", newline="") as f:
            out = csv.writer(f)
            out.writerow(["key", "type", "encoding", "value"])
            out.writerow(["frame", "namespace", "", ""])
            for name, value in fields.items():
                out.writerow([name, "data", "string", value])
        result = subprocess.run([sys.executable, str(generator), "generate", str(source),
                                 str(image), "0x6000"], cwd=tmp, capture_output=True)
        if result.returncode:
            raise SystemExit("NVS generation failed. Check ESP-IDF and inputs.")
        subprocess.run([sys.executable, "-m", "esptool", "--chip", "esp32s3", "--port",
                        port, "write_flash", "0x420000", str(image)], check=True)
    print("Join PhotoFrame-Setup and open http://192.168.4.1 within five minutes.")


if __name__ == "__main__":
    main(sys.argv[1])
