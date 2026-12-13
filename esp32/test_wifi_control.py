import asyncio
import importlib.util
import json
from pathlib import Path
import sys
import types
import tempfile
import unittest
from unittest.mock import patch

from wifi_control import WiFiClient, network_selection
from wifi_reconnect import ProfileStore


class FakeBLE:
    def __init__(self):
        self.enabled = False
        self.received = b''
        self.sent = []
        self.disconnected = []

    def active(self, value=None):
        if value is not None:
            self.enabled = value
        return self.enabled

    def gatts_register_services(self, _services):
        return ((1, 2),)

    def gatts_set_buffer(self, *_args):
        pass

    def irq(self, callback):
        self.callback = callback

    def gap_advertise(self, *_args, **_kwargs):
        pass

    def gap_disconnect(self, conn):
        self.disconnected.append(conn)

    def gatts_read(self, _handle):
        raw, self.received = self.received, b''
        return raw

    def gatts_notify(self, conn, handle, payload):
        self.sent.append(payload)


class FakeWLAN:
    def __init__(self):
        self.connected = False
        self.current_status = 1000
        self.enabled = False
        self.connect_calls = []
        self.reconnects = None

    def active(self, value=None):
        if value is not None:
            self.enabled = value
        return self.enabled

    def config(self, **kwargs):
        self.reconnects = kwargs.get('reconnects', self.reconnects)

    def isconnected(self):
        return self.connected

    def status(self):
        return self.current_status

    def ifconfig(self):
        return ('192.0.2.10', '', '', '')

    def disconnect(self):
        self.connected = False

    def connect(self, ssid, password):
        self.connect_calls.append((ssid, password))
        self.current_status = 1001

    def scan(self):
        return [(b'Test network', b'123456', 6, -45, 3, False)]


class FirmwareTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.wlan = FakeWLAN()
        bluetooth = types.SimpleNamespace(BLE=FakeBLE, UUID=lambda value: value.encode(),
                                         FLAG_NOTIFY=16, FLAG_WRITE=8)
        network = types.SimpleNamespace(STA_IF=0, WLAN=lambda _mode: self.wlan)
        clock = types.SimpleNamespace(ticks_ms=lambda: self.now,
                                      ticks_diff=lambda a, b: a - b)
        spec = importlib.util.spec_from_file_location('firmware', Path(__file__).with_name('main.py'))
        self.module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, bluetooth=bluetooth, network=network, time=clock):
            spec.loader.exec_module(self.module)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = ProfileStore(str(Path(temporary.name) / 'wifi_profiles.json'))
        self.control = self.module.WiFiControl(store=self.store)
        self.control.irq(1, (7, 0, b''))

    def reply(self):
        return json.loads(self.control.outgoing.splitlines()[-1])

    def command(self, cmd, **fields):
        self.control.command(json.dumps({'id': 1, 'cmd': cmd, **fields}).encode())
        return self.reply()

    def test_status(self):
        result = self.command('status')
        self.assertTrue(result['ok'])
        self.assertFalse(result['connected'])

    def test_scan(self):
        result = self.command('scan')
        self.assertEqual(result['networks'][0]['ssid'], 'Test network')
        self.assertTrue(result['networks'][0]['secure'])

    def test_fragmented_request_and_reply(self):
        for part in (b'{"id":1,"cmd":', b'"status"}\n'):
            self.control.ble.received = part
            self.control.irq(3, (7, self.control.rx))
        for _ in range(50):
            self.now += 20
            self.control.step()
        self.assertTrue(json.loads(b''.join(self.control.ble.sent))['ok'])
        self.assertTrue(all(len(chunk) <= 20 for chunk in self.control.ble.sent))

    def test_invalid_inputs_do_not_echo_password(self):
        for raw in (b'[]', b'not-json', b'{"id":true,"cmd":"status"}'):
            self.control.command(raw)
            self.assertFalse(self.reply()['ok'])
        result = self.command('connect', ssid='', password='private-secret')
        self.assertEqual(result['error'], 'invalid_request')
        self.assertNotIn('private-secret', self.control.outgoing.decode())

    def test_connect_success(self):
        self.control.command(b'{"id":2,"cmd":"connect","ssid":"Test","password":"secret"}')
        self.assertIsNotNone(self.control.pending)
        self.now = 300
        self.control.step()
        self.wlan.connected = True
        self.control.step()
        result = self.reply()
        self.assertEqual(result['id'], 2)
        self.assertEqual(result['ip'], '192.0.2.10')
        self.assertFalse(result['connecting'])

    def test_connect_timeout(self):
        self.control.command(b'{"id":2,"cmd":"connect","ssid":"Test"}')
        self.now = 300
        self.control.step()
        self.now = 21000
        self.control.step()
        self.assertEqual(self.reply()['error'], 'wifi_connection_failed')
        self.assertIsNone(self.control.pending)

    def test_reset_waits_and_ignores_previous_failure(self):
        self.wlan.current_status = 201
        self.control.command(b'{"id":2,"cmd":"connect","ssid":"Test"}')
        self.assertFalse(self.wlan.enabled)
        self.now = 100
        self.control.step()
        self.assertEqual(self.wlan.connect_calls, [])
        self.assertIsNotNone(self.control.pending)
        self.now = 300
        self.control.step()
        self.assertTrue(self.wlan.enabled)
        self.assertEqual(self.wlan.connect_calls, [(b'Test', '')])
        self.assertEqual(self.wlan.reconnects, 2)
        self.assertNotIn('password', self.control.pending)

    def test_positive_failure_codes_report_after_bounded_wait(self):
        for code, reason in ((201, 'no_ap_found'), (202, 'wrong_password'),
                             (210, 'incompatible_security')):
            self.control.command(b'{"id":2,"cmd":"connect","ssid":"Test"}')
            self.now += 300
            self.control.step()
            self.wlan.current_status = code
            self.now += 10
            self.control.step()
            self.assertIsNotNone(self.control.pending)
            self.now += 20000
            self.control.step()
            self.assertEqual(self.reply()['reason'], reason)
            self.assertEqual(self.reply()['status'], code)
            self.assertGreaterEqual(self.reply()['elapsed_ms'], 20000)
            self.assertIsNone(self.control.pending)

    def test_sticky_old_failure_does_not_abort_later_success(self):
        self.control.command(b'{"id":2,"cmd":"connect","ssid":"Test"}')
        self.now = 300
        self.control.step()
        self.wlan.current_status = 201
        self.now = 400
        self.control.step()
        self.assertIsNotNone(self.control.pending)
        self.wlan.connected = True
        self.now = 5000
        self.control.step()
        self.assertTrue(self.reply()['ok'])
        self.assertTrue(self.reply()['connected'])

    def test_exact_ssid_bytes_from_scan(self):
        raw_ssid = '한글 e\u0301 '.encode()
        self.control.command(json.dumps({'id': 2, 'cmd': 'connect',
                                         'ssid_hex': raw_ssid.hex()}).encode())
        self.now = 300
        self.control.step()
        self.assertEqual(self.wlan.connect_calls[0][0], raw_ssid)

    def test_invalid_ssid_hex(self):
        for value in ('f', 'zz', '', 'aa' * 33, 3):
            result = self.command('connect', ssid_hex=value)
            self.assertEqual(result['error'], 'invalid_request')
            self.assertEqual(self.wlan.connect_calls, [])

    def test_scan_reports_security_and_exact_ssid(self):
        result = self.command('scan')
        self.assertEqual(result['networks'][0]['auth'], 'WPA2-PSK')
        self.assertEqual(result['networks'][0]['ssid_hex'], b'Test network'.hex())

    def test_window_expires_retaining_established_wifi(self):
        self.wlan.connected = True
        self.now = self.module.WINDOW_MS
        self.control.step()
        self.assertFalse(self.control.ble.active())
        self.assertTrue(self.wlan.connected)

    def test_successful_primary_save_and_boot_auto_connect(self):
        self.control.command(b'{"id":2,"cmd":"connect","ssid":"Base","password":"fixture-private","save":"primary"}')
        self.now=300;self.control.step();self.wlan.connected=True;self.control.step()
        self.assertTrue(self.reply()['saved'])
        self.assertNotIn('fixture-private',self.control.outgoing.decode())
        self.wlan=FakeWLAN()
        rebooted=self.module.WiFiControl(store=ProfileStore(self.store.path))
        rebooted.step();self.now+=300;rebooted.step()
        self.assertEqual(self.wlan.connect_calls,[(b'Base','fixture-private')])

    def test_auto_retry_survives_ble_window_expiry(self):
        self.store.save('primary',b'Base','fixture')
        self.control.step()
        self.assertTrue(self.control.pending['automatic'])
        self.now=self.module.WINDOW_MS;self.control.step()
        self.assertTrue(self.control.closed)
        self.assertIsNotNone(self.control.pending)
        self.wlan.connected=True;self.now+=20;self.control.step()
        self.assertIsNone(self.control.pending)
        self.assertTrue(self.wlan.connected)

    def test_disconnect_pauses_and_forget_removes_saved_profiles(self):
        self.store.save('primary',b'Base','fixture')
        self.command('disconnect');self.assertFalse(self.control.network.status()['enabled'])
        self.assertIn('primary',self.store.profiles)
        self.command('forget')
        self.assertTrue(self.reply()['profiles_forgotten'])
        self.assertEqual(ProfileStore(self.store.path).profiles,{})

    def test_disconnect_clears_credentials_queue(self):
        self.control.incoming = b'password fragment'
        self.control.requests.append(b'private request')
        self.control.irq(2, (7, 0, b''))
        self.assertEqual(self.control.incoming, b'')
        self.assertEqual(self.control.requests, [])


class SelectionTests(unittest.TestCase):
    def test_number_selects_exact_scan_bytes(self):
        self.assertEqual(network_selection('1', [{'ssid_hex': '54657374', 'authmode': 3}]),
                         {'ssid_hex': '54657374'})

    def test_invalid_number_is_not_sent_as_ssid(self):
        with self.assertRaises(ValueError):
            network_selection('2', [{'ssid_hex': '54657374'}])

    def test_numeric_and_whitespace_ssid_can_be_entered_manually(self):
        self.assertEqual(network_selection('s:123', []), {'ssid': '123'})
        self.assertEqual(network_selection('s: Test ', []), {'ssid': ' Test '})

    def test_enterprise_not_silently_treated_as_psk(self):
        with self.assertRaises(ValueError):
            network_selection('1', [{'ssid_hex': '54657374', 'authmode': 5}])


class LaptopTests(unittest.IsolatedAsyncioTestCase):
    async def test_utf8_notification_fragmentation(self):
        protocol = WiFiClient(None)
        future = asyncio.get_running_loop().create_future()
        protocol.pending[3] = future
        raw = json.dumps({'id': 3, 'ssid': '테스트'}, ensure_ascii=False).encode() + b'\n'
        for byte in raw:
            protocol.notify(None, bytes([byte]))
        self.assertEqual((await future)['ssid'], '테스트')

    async def test_disconnect_fails_pending_request(self):
        protocol = WiFiClient(None)
        future = asyncio.get_running_loop().create_future()
        protocol.pending[1] = future
        protocol.disconnected()
        with self.assertRaises(ConnectionError):
            await future

    async def test_request_splits_at_twenty_bytes(self):
        class Client:
            is_connected = True
            chunks = []

            async def write_gatt_char(self, _uuid, chunk, response):
                self.chunks.append(chunk)
                if chunk.endswith(b'\n'):
                    packet = json.loads(b''.join(self.chunks))
                    protocol.notify(None, json.dumps({'id': packet['id'], 'ok': True}).encode() + b'\n')

        client = Client()
        protocol = WiFiClient(client)
        result = await protocol.request('connect', ssid='테스트', password='not-a-real-password')
        self.assertTrue(result['ok'])
        self.assertTrue(all(len(chunk) <= 20 for chunk in client.chunks))
        self.assertEqual(protocol.pending, {})


if __name__ == '__main__':
    unittest.main()
