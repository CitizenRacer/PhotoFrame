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
    fields = {}
    for i in range(2):
        ssid = input(f"Wi-Fi {i+1} SSID" + (" (optional)" if i else "") + ": ")
        if i and not ssid:
            break
        password = getpass.getpass("Wi-Fi password: ")
        if not 1 <= len(ssid.encode()) <= 32 or not 8 <= len(password.encode()) <= 63:
            raise SystemExit("Invalid SSID or WPA passphrase length")
        fields[f"ssid{i}"] = ssid
        fields[f"pass{i}"] = password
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


if __name__ == "__main__":
    main(sys.argv[1])
