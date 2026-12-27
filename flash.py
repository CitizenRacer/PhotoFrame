"""Flash the prebuilt application, then provision over the same USB connection."""
import os
from pathlib import Path
import subprocess
import sys
import provision

if __name__ == "__main__":
    # Use the offsets emitted by ESP-IDF, keeping both NVS partitions intact.
    os.chdir(Path(__file__).resolve().parent)
    port = sys.argv[1]
    subprocess.run([sys.executable, "-m", "esptool", "--chip", "esp32s3", "--port",
                    port, "write_flash", "@flash_args"], check=True)
    provision.main(port)
