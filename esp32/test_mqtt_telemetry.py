import asyncio
import json
from pathlib import Path
import struct
import tempfile
import types
import unittest
from unittest.mock import patch

import mqtt_telemetry as m


class Clock:
    def __init__(self):
        self.now = 0

    def ticks_ms(self):
        return self.now % (1 << 30)

    @staticmethod
    def ticks_add(now, delta):
        return (now + delta) % (1 << 30)

    @staticmethod
    def ticks_diff(a, b):
        return ((a - b + (1 << 29)) % (1 << 30)) - (1 << 29)

    def sleep_ms(self, ms):
        self.now += ms


class Sensor:
    def __init__(self):
        self.fail = False
        self.not_ready = False

    def initialize(self):
        if self.fail:
            raise OSError('unplugged')

    def sample(self):
        if self.fail:
            raise OSError('unplugged')
        return None if self.not_ready else [0, 0, 1, 0, 0, 0, 25]


class BufferTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.patcher = patch.object(m, 'time', self.clock)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.sensor = Sensor()
        self.wlan = types.SimpleNamespace(isconnected=lambda: False)
        self.service = m.Telemetry(self.wlan, self.sensor, 'abc', 'boot')

    def run_ms(self, duration):
        until = self.clock.now + duration
        while self.clock.now < until:
            self.service.step()
            self.clock.now += 2

    def test_50hz_and_one_second_batches(self):
        self.run_ms(1002)
        self.assertEqual(self.service.sampled, 51)
        self.assertEqual(len(self.service.queue), 1)
        batch = self.service.queue[0]
        self.assertEqual(len(batch['samples']), 51)
        self.assertEqual(batch['samples'][1][0] - batch['samples'][0][0], 20)
        payload = json.loads(self.service.encode_batch(batch))
        self.assertEqual(len(payload['fields']), 8)
        self.assertEqual(payload['samples'][0][3], 1)
        self.assertEqual(payload['boot_id'], 'boot')

    def test_offline_buffer_is_bounded_and_counts_drops(self):
        self.run_ms(10002)
        self.assertEqual(len(self.service.queue), m.MAX_BATCHES)
        buffered = sum(len(batch['samples']) for batch in self.service.queue) + len(self.service.rows)
        self.assertEqual(self.service.sampled, self.service.dropped_samples + buffered)
        self.assertEqual(self.service.queue[-1]['seq'], 9)
        self.assertGreater(self.service.dropped_samples, 0)

    def test_scheduling_stall_does_not_invent_samples(self):
        self.service.step()
        self.clock.now = 200
        self.service.step()
        self.assertEqual(self.service.sampled, 2)
        self.assertEqual(self.service.missed_slots, 9)
        self.assertEqual(self.service.max_gap_ms, 200)

    def test_ticks_wrap_preserves_uptime(self):
        self.clock.now = (1 << 30) - 10
        service = m.Telemetry(self.wlan, self.sensor, 'abc', 'boot')
        service.step()
        self.clock.now += 20
        service.step()
        self.assertEqual(service.uptime_ms, 20)
        self.assertEqual(service.rows[-1][0], 20)

    def test_missing_sensor_recovers(self):
        self.sensor.fail = True
        self.run_ms(1000)
        self.assertFalse(self.service.sensor_ready)
        self.assertEqual(self.service.sampled, 0)
        self.sensor.fail = False
        self.run_ms(4020)
        self.assertTrue(self.service.sensor_ready)
        self.assertGreater(self.service.sampled, 0)

    def test_read_failure_and_data_not_ready(self):
        self.service.step()
        self.sensor.not_ready = True
        self.run_ms(100)
        self.assertEqual(self.service.sampled, 1)
        self.sensor.fail = True
        self.run_ms(30)
        self.assertFalse(self.service.sensor_ready)

    def test_status_never_contains_password(self):
        self.service.config = {'mqtt_password': 'private-password'}
        self.assertNotIn('private-password', json.dumps(self.service.status()))


class FakeBus:
    def __init__(self):
        self.writes = []
        self.identity = 0x68
        self.ready = 1

    def scan(self):
        return [0x68]

    def readfrom_mem(self, address, register, size):
        if register == 0x75:
            return bytes((self.identity,))
        if register == 0x3A:
            return bytes((self.ready,))
        return struct.pack('>7h', -16384, 8192, 16384, 340, -131, 262, 0)

    def writeto_mem(self, address, register, data):
        self.writes.append((register, data[0]))


class SensorTests(unittest.TestCase):
    def test_configuration_and_signed_units(self):
        bus = FakeBus()
        sensor = m.MPU6050(bus)
        with patch.object(m, 'time', Clock()):
            sensor.initialize()
        self.assertIn((0x19, 19), bus.writes)
        self.assertIn((0x1A, 4), bus.writes)
        self.assertEqual(sensor.sample(), [-1, 0.5, 1, -1, 2, 0, 37.53])
        bus.ready = 0
        self.assertIsNone(sensor.sample())

    def test_wrong_identity_rejected(self):
        bus = FakeBus()
        bus.identity = 0x70
        with self.assertRaises(OSError):
            m.MPU6050(bus).initialize()


class ConfigTests(unittest.TestCase):
    def test_missing_invalid_and_valid_config(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'device_config.json'
            self.assertEqual(m.load_config(str(path)), (None, 'missing_config'))
            for text in ('[1]', '{', '{}', '{"mqtt_password":3}', '{"mqtt_password":""}'):
                path.write_text(text)
                self.assertEqual(m.load_config(str(path)), (None, 'invalid_config'))
            path.write_text('{"mqtt_password":"private"}')
            self.assertEqual(m.load_config(str(path)), ({'mqtt_password': 'private'}, None))

    def test_private_installer_excludes_config_without_password_file(self):
        import prepare_install
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'mqtt_telemetry.py').write_bytes(b'# module')
            (root / 'led_control.py').write_bytes(b'# led')
            (root / 'wifi_reconnect.py').write_bytes(b'# wifi reconnect')
            (root / 'usb_telemetry.py').write_bytes(b'# usb sensor mode')
            (root / 'wifi_profiles.json').write_text('DO_NOT_COPY_WIFI_SECRET')
            (root / 'emqx-ca.der').write_bytes(b'ca')
            with patch.object(prepare_install, 'ROOT', root):
                installer = prepare_install.prepare()
            self.assertNotIn("'device_config.json'", installer.read_text())
            self.assertNotIn('DO_NOT_COPY_WIFI_SECRET', installer.read_text())
            self.assertIn("'wifi_reconnect.py.new'", installer.read_text())
            self.assertEqual(installer.stat().st_mode & 0o777, 0o600)
            self.assertIn('main.pre_mqtt.py', installer.read_text())


class CodecTests(unittest.TestCase):
    def test_multibyte_remaining_length(self):
        self.assertEqual(m.frame(0x32, b'x' * 128)[:3], b'\x32\x80\x01')
        self.assertEqual(m.mqtt_string('한'), b'\x00\x03' + '한'.encode())
        with self.assertRaises(ValueError):
            m.frame(0x32, b'x' * 32769)

    def test_connect_flags_and_password(self):
        packet = m.connect_packet('device', 'secret', 'status', b'offline')
        self.assertIn(b'\x00\x04MQTT\x04\xee\x00\x1e', packet)
        self.assertIn(m.mqtt_string(m.USERNAME), packet)
        self.assertTrue(packet.endswith(m.mqtt_string('secret')))


class Stream:
    def __init__(self, data=b''):
        self.data = data
        self.sent = []

    def write(self, data):
        self.sent.append(data)

    async def drain(self):
        await asyncio.sleep(0)

    async def readexactly(self, size):
        await asyncio.sleep(0)
        if len(self.data) < size:
            raise EOFError()
        result, self.data = self.data[:size], self.data[size:]
        return result


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_puback_required_and_retain_flag(self):
        session = m.MQTTSession()
        session.stream = Stream(b'\x40\x02\x00\x01')
        await session.publish('topic', b'data', True)
        self.assertEqual(session.stream.sent[0][0], 0x33)
        session.stream = Stream(b'\x40\x02\x00\x01')
        with self.assertRaisesRegex(m.MQTTError, 'invalid_puback'):
            await session.publish('topic', b'data')

    async def test_peer_eof_and_oversized_packets(self):
        session = m.MQTTSession()
        for data, exception in ((b'', EOFError), (b'\x30\xff\x7f', m.MQTTError)):
            session.stream = Stream(data)
            with self.assertRaises(exception):
                await session.receive()

    async def test_tls_requires_ca_and_hostname_and_closes_socket(self):
        await self.check_connect(0)

    async def test_authentication_rejection_is_explicit(self):
        await self.check_connect(5)

    async def check_connect(self, code):
        import errno
        from unittest.mock import Mock
        sock = Mock()
        sock.connect.side_effect = OSError(errno.EINPROGRESS)
        context = Mock()
        context.wrap_socket.return_value = sock
        ssl = types.SimpleNamespace(SSLContext=lambda protocol: context,
                                    PROTOCOL_TLS_CLIENT=1, CERT_REQUIRED=2)
        socket = types.SimpleNamespace(SOCK_STREAM=1, socket=lambda *a: sock,
                                      getaddrinfo=lambda *a: [(2, 1, 6, '', ('127.0.0.1', 8883))])
        stream = Stream(bytes((0x20, 2, 0, code)))
        session = m.MQTTSession()
        with patch.dict('sys.modules', ssl=ssl, socket=socket), patch.object(asyncio, 'StreamReader', return_value=stream):
            if code:
                with self.assertRaisesRegex(m.MQTTError, 'not_authorized'):
                    await session.connect('id', 'password', 'status', b'offline')
            else:
                await session.connect('id', 'password', 'status', b'offline')
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        context.load_verify_locations.assert_called_once_with(cafile=m.CA_FILE)
        context.wrap_socket.assert_called_once_with(sock, server_hostname=m.BROKER, do_handshake_on_connect=False)
        session.close()
        sock.close.assert_called_once()

    async def test_pending_publish_can_be_cancelled(self):
        class Blocked(Stream):
            async def readexactly(self, size):
                await asyncio.Event().wait()
        session = m.MQTTSession()
        session.stream = Blocked()
        with self.assertRaises(asyncio.TimeoutError):
            await asyncio.wait_for(session.publish('topic', b'data'), 0.02)


class WorkerTests(unittest.IsolatedAsyncioTestCase):
    async def test_publish_dequeued_only_after_ack_and_closed_on_stop(self):
        clock = Clock()
        published = asyncio.Event()
        sessions = []

        class Session:
            def __init__(self):
                self.closed = False
                self.messages = []
                sessions.append(self)

            async def connect(self, *args):
                pass

            async def publish(self, topic, payload, retain=False):
                self.messages.append((topic, json.loads(payload), retain))
                if topic.endswith('/telemetry'):
                    published.set()

            def close(self):
                self.closed = True

        async def sync():
            pass

        async def sleep_ms(ms):
            await asyncio.sleep(ms / 1000)

        with patch.object(m, 'time', clock), patch.object(m, 'MQTTSession', Session), patch.object(m, 'sync_clock', sync), patch.object(asyncio, 'sleep_ms', sleep_ms, create=True):
            service = m.Telemetry(types.SimpleNamespace(isconnected=lambda: True), Sensor(), 'abc', 'boot', {'mqtt_password': 'secret'})
            service.queue = [{'seq': 0, 'samples': [[0] * 8]}]
            task = asyncio.create_task(service.worker())
            await asyncio.wait_for(published.wait(), 1)
            await asyncio.sleep(0.01)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertEqual(service.published, 1)
        self.assertEqual(service.queue, [])
        self.assertTrue(sessions[0].closed)
        self.assertEqual(sessions[0].messages[0][0], 'esp32/abc/status')
        self.assertTrue(sessions[0].messages[0][2])

    async def test_timeout_drops_ambiguous_inflight_and_enters_backoff(self):
        backoff = asyncio.Event()
        closed = []
        real_sleep = asyncio.sleep

        class Session:
            async def connect(self, *args):
                pass

            async def publish(self, topic, payload, retain=False):
                if topic.endswith('/telemetry'):
                    raise asyncio.TimeoutError()

            def close(self):
                closed.append(True)

        async def sync():
            pass

        async def sleep(seconds):
            backoff.set()
            await real_sleep(100)

        with patch.object(m, 'time', Clock()), patch.object(m, 'MQTTSession', Session), patch.object(m, 'sync_clock', sync), patch.object(asyncio, 'sleep', sleep):
            service = m.Telemetry(types.SimpleNamespace(isconnected=lambda: True), Sensor(), 'abc', 'boot', {'mqtt_password': 'secret'})
            service.queue = [{'seq': 0, 'samples': [[0] * 8] * 3}]
            task = asyncio.create_task(service.worker())
            await asyncio.wait_for(backoff.wait(), 1)
            self.assertEqual(service.state, 'retry_wait')
            self.assertEqual(service.published, 0)
            self.assertEqual(service.dropped_samples, 3)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertEqual(closed, [True])


if __name__ == '__main__':
    unittest.main()
