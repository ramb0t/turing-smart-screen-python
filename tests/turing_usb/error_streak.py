"""write_to_device(): a lone timeout is survived, a run of them exits 1. usage: error_streak.py APP_DIR"""
import os, sys
app = sys.argv[1]
os.chdir(app); sys.path.insert(0, app)
import usb.core
import library.lcd.lcd_comm_turing_usb as drv


class Ep:
    def __init__(self, addr, dev): self.bEndpointAddress, self.dev = addr, dev
    def write(self, data, timeout=None):
        if self.dev.fail: raise usb.core.USBTimeoutError("Operation timed out", errno=110)
    def read(self, size, timeout=None):
        if timeout == 100: raise usb.core.USBTimeoutError("Operation timed out", errno=110)
        return bytes(512)


class Intf(list): bInterfaceNumber = 0


class Dev:
    fail = False
    def __init__(self): self.cfg = [Intf([Ep(1, self), Ep(0x81, self)])]
    def get_active_configuration(self): return self.cfg


d = Dev()
assert drv.write_to_device(d, b"x") == bytes(512)
d.fail = True
for _ in range(drv.MAX_CONSECUTIVE_USB_ERRORS - 1):
    assert drv.write_to_device(d, b"x") is None
d.fail = False
assert drv.write_to_device(d, b"x") == bytes(512) and drv._usb_error_streak == 0
print("survived %d timeouts, streak reset by a good exchange" % (drv.MAX_CONSECUTIVE_USB_ERRORS - 1), flush=True)
d.fail = True
for i in range(drv.MAX_CONSECUTIVE_USB_ERRORS):
    drv.write_to_device(d, b"x")
print("NOT REACHED: still alive", flush=True)
