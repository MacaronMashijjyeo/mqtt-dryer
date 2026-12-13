import csv
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.request import urlopen
from http.server import ThreadingHTTPServer

from mqtt_monitor import FIELDS, HEADER, Recorder, handler_for


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.recorder = Recorder(Path(self.directory.name))
        self.addCleanup(self.recorder.close)

    def packet(self, seq=0, boot='abc', samples=None):
        return {'schema': 1, 'device_id': 'device', 'boot_id': boot, 'seq': seq,
                'fields': FIELDS, 'samples': samples or [[100, 0, 0, 1, 0, 0, 0, 25]]}

    def ingest(self, packet):
        return self.recorder.ingest('esp32/device/telemetry', json.dumps(packet).encode())

    def test_csv_and_duplicate(self):
        self.assertTrue(self.ingest(self.packet()))
        self.assertFalse(self.ingest(self.packet()))
        with self.recorder.path.open() as source:
            rows = list(csv.reader(source))
        self.assertEqual(rows[0], HEADER)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][1:4], ['device', 'abc', '0'])
        self.assertEqual(self.recorder.snapshot()['duplicates'], 1)

    def test_reboot_and_gaps(self):
        self.ingest(self.packet())
        self.ingest(self.packet(3))
        self.assertEqual(self.recorder.gaps, 2)
        self.ingest(self.packet(0, 'newboot'))
        self.assertEqual(len(self.recorder.points), 1)
        self.assertEqual(self.recorder.samples, 3)

    def test_invalid_batch_not_partially_written(self):
        packet = self.packet(samples=[[100, 0, 0, 1, 0, 0, 0, 25], [101]])
        self.assertFalse(self.ingest(packet))
        self.assertEqual(self.recorder.samples, 0)
        self.assertEqual(self.recorder.invalid, 1)
        self.assertEqual(len(self.recorder.path.read_text().splitlines()), 1)

    def test_schema_and_finite_numbers(self):
        for changes in ({'schema': 2}, {'device_id': 'other'}, {'seq': True},
                        {'boot_id': '=formula'}, {'fields': []},
                        {'samples': [[100, float('nan'), 0, 1, 0, 0, 0, 25]]}):
            packet = self.packet()
            packet.update(changes)
            self.assertFalse(self.ingest(packet))
        self.assertFalse(self.recorder.ingest('esp32/device/telemetry', b'not json'))

    def test_bounded_history(self):
        for seq in range(4100):
            self.ingest(self.packet(seq))
        self.assertEqual(len(self.recorder.points), 1500)
        self.assertEqual(len(self.recorder.seen), 4096)
        self.assertEqual(self.recorder.samples, 4100)

    def test_real_der_ca_loads_with_verification(self):
        import ssl
        from mqtt_monitor import ROOT
        context = ssl.create_default_context(cadata=(ROOT / 'emqx-ca.der').read_bytes())
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)

    def test_local_http_dashboard_and_api(self):
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler_for(self.recorder))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = 'http://127.0.0.1:' + str(server.server_port)
            with urlopen(base + '/api/data') as response:
                self.assertEqual(json.load(response)['samples'], 0)
            with urlopen(base + '/') as response:
                self.assertIn(b'<canvas', response.read())
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == '__main__':
    unittest.main()
