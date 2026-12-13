"""Finite MicroPython smoke test. Fake radio; never reads real Wi-Fi profiles."""
import os
import time
from wifi_reconnect import AutoWiFi, ProfileStore


class Clock:
    def __init__(self):
        self.now = 0

    def ticks_ms(self):
        return self.now

    def ticks_diff(self, a, b):
        return a - b


class Radio:
    def __init__(self):
        self.connected = False
        self.calls = []

    def active(self, value):
        pass

    def config(self, **kwargs):
        pass

    def connect(self, ssid, password):
        self.calls.append(ssid)

    def disconnect(self):
        self.connected = False

    def isconnected(self):
        return self.connected

    def status(self):
        return 201


def run():
    path = 'wifi_selftest_%d.json' % time.ticks_ms()
    if path in os.listdir() or path + '.tmp' in os.listdir():
        raise RuntimeError('Self-test path already exists; refusing to overwrite')
    print('START: Wi-Fi reconnect self-test; fake radio, private test file only')
    try:
        store = ProfileStore(path)
        assert store.save('primary', b'fixture-base', 'fixture-password')
        assert store.save('fallback', b'fixture-phone', 'fixture-hotspot')
        assert store.save('primary', b'fixture-updated', 'fixture-password')
        store = ProfileStore(path)
        assert store.profiles['primary'][0] == b'fixture-updated'
        assert store.profiles['fallback'][0] == b'fixture-phone'
        print('PASS: filesystem replace, reload and primary/fallback preservation')
        clock, radio = Clock(), Radio()
        net = AutoWiFi(radio, store, clock, lambda *a, **kw: None)
        net.step()
        clock.now = 300
        net.step()
        assert radio.calls == [b'fixture-updated']
        clock.now = 20300
        net.step()
        clock.now = 21300
        net.step()
        clock.now = 21600
        net.step()
        assert radio.calls[-1] == b'fixture-phone'
        radio.connected = True
        net.step()
        assert net.active_role == 'fallback'
        print('PASS: bounded primary attempt and fallback connection')
        radio.connected = False
        clock.now += 10
        net.step()
        clock.now += 3000
        net.step()
        assert net.pending is not None
        net.departed_client()
        assert net.pending is not None
        clock.now += 300
        net.step()
        assert radio.calls[-1] == b'fixture-updated'
        print('PASS: link-loss recovery independent of BLE client')
        net.pause()
        clock.now += 600000
        net.step()
        assert net.pending is None
        assert store.forget()
        assert ProfileStore(path).profiles == {}
        print('PASS: explicit pause and test-profile deletion')
    finally:
        for name in (path, path + '.tmp'):
            try:
                os.remove(name)
            except OSError:
                pass
        print('COMPLETE: self-test ended; real Wi-Fi profiles untouched')


if __name__ == '__main__':
    run()
