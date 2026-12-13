"""MicroPython NeoPixel lease: every valid movement pulse expires automatically."""
import json
import time

RGB_MAX = 24  # Modest brightness on the GPIO48 onboard NeoPixel.


class LEDControl:
    def __init__(self, pixel, boot_id):
        self.pixel, self.boot_id = pixel, boot_id
        self.deadline = None
        self.commands = 0
        self.last_rgb = (0, 0, 0)
        self.off()

    def off(self):
        self.deadline = None
        self.rgb = (0, 0, 0)
        self.pixel[0] = self.rgb
        self.pixel.write()

    def command(self, payload, retained=False):
        if retained or len(payload) > 256:
            return False
        try:
            d = json.loads(payload)
            if not isinstance(d, dict) or d.get('boot_id') != self.boot_id:
                return False
            stamp = d.get('t')
            if type(stamp) is not int:
                return False
            # Browser sends Unix milliseconds. MicroPython ESP32 epoch is 2000.
            epoch = 946684800 if time.gmtime(0)[0] == 2000 else 0
            age = (time.time() + epoch) * 1000 - stamp
            if not -2000 <= age <= 3000:
                return False
            if d.get('cmd') == 'off':
                self.off()
            elif d.get('cmd') == 'pulse':
                ttl = d.get('ttl_ms', 600)
                if type(ttl) is not int or not 100 <= ttl <= 1000:
                    return False
                rgb = d.get('rgb')
                if (not isinstance(rgb, list) or len(rgb) != 3
                        or any(type(v) is not int or not 0 <= v <= RGB_MAX for v in rgb)):
                    return False
                self.deadline = time.ticks_add(time.ticks_ms(), ttl)
                self.rgb = tuple(rgb)
                self.last_rgb = self.rgb
                self.pixel[0] = self.rgb
                self.pixel.write()
            else:
                return False
            self.commands += 1
            return True
        except (ValueError, TypeError, UnicodeError):
            return False

    def step(self):
        if self.deadline is not None and time.ticks_diff(time.ticks_ms(), self.deadline) >= 0:
            self.off()

    def status(self):
        return {'on': any(self.rgb), 'commands': self.commands,
                'rgb': list(self.rgb), 'last_rgb': list(self.last_rgb), 'rgb_max': RGB_MAX}
