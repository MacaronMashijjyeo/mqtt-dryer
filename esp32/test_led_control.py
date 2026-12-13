import asyncio
import json
import struct
import unittest
from unittest.mock import patch

import led_control as led
import mqtt_telemetry as mqtt
from test_mqtt_telemetry import Clock, Stream


class Pixel:
    def __init__(self):
        self.color = None
    def __setitem__(self, i, color):
        self.color = color
    def write(self):
        pass


class LEDTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.clock.gmtime = lambda n=0: (1970,)
        self.clock.time = lambda: 1800000000
        self.patch = patch.object(led, 'time', self.clock)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.pixel = Pixel()
        self.control = led.LEDControl(self.pixel, 'boot')

    def command(self, **fields):
        d = {'cmd': 'pulse', 'boot_id': 'boot', 't': 1800000000000, 'ttl_ms': 600, 'rgb': [0, 16, 4]}
        d.update(fields)
        return self.control.command(json.dumps(d).encode())

    def test_pulse_expires_and_off(self):
        self.assertTrue(self.command())
        self.assertEqual(self.pixel.color, (0, 16, 4))
        self.clock.now = 599
        self.control.step()
        self.assertTrue(self.control.status()['on'])
        self.clock.now = 600
        self.control.step()
        self.assertEqual(self.pixel.color, (0, 0, 0))
        self.assertTrue(self.command())
        self.assertTrue(self.command(cmd='off'))
        self.assertEqual(self.pixel.color, (0, 0, 0))

    def test_invalid_stale_retained_and_wrong_session(self):
        for fields in ({'boot_id': 'old'}, {'t': 0}, {'t': 1800000010000},
                       {'ttl_ms': 10000}, {'ttl_ms': True}, {'cmd': 'forever'}):
            self.assertFalse(self.command(**fields))
        self.assertFalse(self.control.command(b'[]'))
        self.assertFalse(self.control.command(b'{'))
        self.assertFalse(self.control.command(b'x' * 257))
        d = json.dumps({'cmd': 'pulse', 'boot_id': 'boot', 't': 1800000000000}).encode()
        self.assertFalse(self.control.command(d, retained=True))
        self.assertEqual(self.pixel.color, (0, 0, 0))

    def test_rgb_colors_and_status(self):
        for rgb in ([24, 0, 0], [0, 24, 0], [0, 0, 24], [24, 24, 0], [12, 6, 3], [0, 0, 0]):
            self.assertTrue(self.command(rgb=rgb))
            self.assertEqual(self.pixel.color, tuple(rgb))
            self.assertEqual(self.control.status()['rgb'], rgb)
            self.assertEqual(self.control.status()['last_rgb'], rgb)
            self.assertEqual(self.control.status()['on'], any(rgb))
        self.assertEqual(self.control.status()['rgb_max'], 24)
        self.command(rgb=[24, 0, 0])
        self.clock.now = 601
        self.control.step()
        self.assertEqual(self.control.status()['rgb'], [0, 0, 0])
        self.assertEqual(self.control.status()['last_rgb'], [24, 0, 0])

    def test_invalid_rgb_does_not_mutate_or_extend_lease(self):
        self.command(rgb=[12, 0, 0])
        for rgb in (None, [], [1, 2], [1, 2, 3, 4], [-1, 0, 0], [25, 0, 0],
                    [True, 0, 0], [1.0, 0, 0], ['1', 0, 0], 'red'):
            self.clock.now = 500
            self.assertFalse(self.command(rgb=rgb))
            self.assertEqual(self.pixel.color, (12, 0, 0))
            self.assertEqual(self.control.status()['commands'], 1)
        self.clock.now = 601
        self.control.step()
        self.assertEqual(self.pixel.color, (0, 0, 0))

    def test_micropython_epoch(self):
        self.clock.gmtime = lambda n=0: (2000,)
        self.clock.time = lambda: 1800000000 - 946684800
        self.assertTrue(self.command())

    def test_wraparound(self):
        self.clock.now = (1 << 30) - 100
        self.command()
        self.clock.now += 601
        self.control.step()
        self.assertEqual(self.pixel.color, (0, 0, 0))


class CommandTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_subscribe_command_before_suback_and_interleaved_puback(self):
        session = mqtt.MQTTSession()
        received = []
        topic = 'esp32/device/led/set'
        command = mqtt.frame(0x30, mqtt.mqtt_string(topic) + b'{"cmd":"off"}')
        # First command arrives before SUBACK, second before publish ACK.
        class BlockingStream(Stream):
            async def readexactly(self, size):
                if not self.data:
                    await asyncio.Event().wait()
                return await super().readexactly(size)
        session.stream = BlockingStream(command + b'\x90\x03\x00\x01\x00' + command + b'\x40\x02\x00\x02')
        try:
            await session.subscribe_commands(topic, lambda p, r: received.append((p, r)))
            await asyncio.wait_for(session.publish('data', b'hello'), 1)
            self.assertEqual(len(received), 2)
            self.assertFalse(received[0][1])
            self.assertEqual(session.stream.sent[0][0], 0x82)
        finally:
            await session.stop_reader()

    async def test_subscription_acl_denial(self):
        session = mqtt.MQTTSession()
        session.stream = Stream(b'\x90\x03\x00\x01\x80')
        with self.assertRaisesRegex(mqtt.MQTTError, 'subscription_rejected'):
            await session.subscribe_commands('topic', lambda p, r: None)

    async def test_dispatch_retained_and_invalid_length(self):
        session = mqtt.MQTTSession()
        session.command_topic = b'topic'
        received = []
        session.command_callback = lambda p, r: received.append((p, r))
        session.dispatch_command(0x31, mqtt.mqtt_string('topic') + b'{}')
        self.assertTrue(received[0][1])
        with self.assertRaises(mqtt.MQTTError):
            session.dispatch_command(0x30, b'\x00\x08short')


if __name__ == '__main__':
    unittest.main()
