"""Run the app's main.py against a fake TUR_USB display and report what it sent.

usage: fake_display_run.py APP_DIR MODE SECONDS [FRAME.png]   (run with DISPLAY unset to skip the tray icon)
  MODE run         run for SECONDS, then print counters and exit 0; FRAME.png gets the last frame
                   sent, upright, which previews a theme with live readings and no display
  MODE disconnect  as run, but the fake display drops off the bus halfway through
  MODE absent      no display at all (nonexistent vendor ID)
"""
import io
import json
import os
import runpy
import sys
import threading
import time

app, mode, seconds = sys.argv[1], sys.argv[2], float(sys.argv[3])
frame_path = os.path.abspath(sys.argv[4]) if len(sys.argv) > 4 else None
os.chdir(app)
sys.path.insert(0, app)
sys.argv = ["main.py"]

import usb.core
from PIL import Image

import library.lcd.lcd_comm_turing_usb as drv

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


class Endpoint:
    def __init__(self, address, dev):
        self.bEndpointAddress = address
        self.dev = dev

    def write(self, data, timeout=None):
        self.dev.on_write(bytes(data))

    def read(self, size, timeout=None):
        return self.dev.on_read(timeout)


class Interface(list):
    bInterfaceNumber = 0


class FakeDisplay:
    def __init__(self):
        self.cfg = [Interface([Endpoint(0x01, self), Endpoint(0x81, self)])]
        self.gone = False
        self.exchanges = 0
        self.frames = 0
        self.last_png = None
        self.in_flight = 0
        self.max_in_flight = 0
        self.count_lock = threading.Lock()

    def _check(self):
        if self.gone:
            raise usb.core.USBError("No such device (it may have been disconnected)", errno=19)

    def get_active_configuration(self):
        self._check()
        return self.cfg

    def on_write(self, data):
        self._check()
        with self.count_lock:
            self.exchanges += 1
            self.in_flight += 1
            self.max_in_flight = max(self.max_in_flight, self.in_flight)
            if data[512:520] == PNG_MAGIC:
                self.frames += 1
                self.last_png = data[512:]
        time.sleep(0.005)  # transfer time

    def on_read(self, timeout):
        self._check()
        if timeout == 100:
            # read_flush(): nothing more to read, so the real device times out
            time.sleep(0.1)
            with self.count_lock:
                self.in_flight -= 1
            raise usb.core.USBTimeoutError("Operation timed out", errno=110)
        return bytes(512)


fake = FakeDisplay()
if mode == "absent":
    drv.VENDOR_ID = 0xdead
else:
    drv.find_usb_device = lambda: (fake, 0x0088)


def report(status):
    out = {"status": status, "frames": fake.frames, "exchanges": fake.exchanges,
           "max_concurrent_exchanges": fake.max_in_flight,
           "cpu_s": round(time.process_time(), 2), "wall_s": round(time.monotonic() - t0, 1)}
    if status == "ran" and fake.last_png:
        # The display must end up showing the driver's frame: let updates stop, then compare
        import library.scheduler as scheduler
        from library.display import display
        scheduler.STOPPING = True
        time.sleep(8)
        shown = Image.open(io.BytesIO(fake.last_png)).convert("RGBA")
        want = display.lcd.current_state.transpose(Image.Transpose.ROTATE_180)
        out["last_frame_matches_state"] = shown.tobytes() == want.tobytes()
        out["frames"] = fake.frames
        if frame_path:
            shown.transpose(Image.Transpose.ROTATE_180).convert("RGB").save(frame_path)
    print("RESULT " + json.dumps(out), flush=True)
    os._exit(0)


def watchdog():
    if mode == "disconnect":
        time.sleep(seconds / 2)
        fake.gone = True
        print("FAKE DISPLAY UNPLUGGED", flush=True)
        time.sleep(seconds / 2)
        report("still running after disconnect")
    else:
        time.sleep(seconds)
        report("ran")


t0 = time.monotonic()
threading.Thread(target=watchdog, daemon=True).start()
runpy.run_path("main.py", run_name="__main__")
