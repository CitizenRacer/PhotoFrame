import socket
import subprocess
import tempfile
import threading
from pathlib import Path
import server
from PIL import Image

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    exe = root / "check"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "check.c", "-o", exe], check=True)

    def accepted(data):
        return subprocess.run([exe], input=data).returncode == 0

    assert server.packet(root, 0) == b""
    img = Image.new("RGB", (1200, 1600))
    for i, color in enumerate(["black", "white", "yellow", "red", "blue", "lime"]):
        img.paste(color, (200*i, 0, 200*i+200, 1600))
    img.save(root / "a.png")
    with server.socketserver.TCPServer(("127.0.0.1", 0), server.Frame) as svc:
        svc.folder = root
        worker = threading.Thread(target=svc.handle_request)
        worker.start()
        with socket.create_connection(svc.server_address, timeout=10) as sock:
            data = sock.makefile("rb").read()
        worker.join()
    assert len(data) == 960012 and accepted(data)
    assert list(data[12:612:100]) == [0, 17, 34, 51, 85, 102]
    assert not accepted(data[:-1])
    assert not accepted(data[:-1] + b"\x00")
    assert not accepted(b"FAIL" + data[4:])
    Image.new("RGB", (10, 10), "white").save(root / "b.png")
    assert server.packet(root, 10800)[12:] == b"\x11" * 960000
    print("PASS: loopback, ink codes, fragmented reads, truncation, CRC, magic, rotation, empty album")
