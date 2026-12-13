"""Host-only MQTT -> CSV + local browser dashboard. Never runs on the ESP32."""
import argparse
from collections import deque
import csv
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import ssl
import threading
import time
import uuid

ROOT = Path(__file__).resolve().parent
BROKER = 'k2f27fd8.ala.asia-southeast1.emqxsl.com'
FIELDS = ['uptime_ms', 'ax_g', 'ay_g', 'az_g', 'gx_dps', 'gy_dps', 'gz_dps', 'temp_c']
HEADER = ['received_utc', 'device_id', 'boot_id', 'seq'] + FIELDS


def validate(topic, payload):
    packet = json.loads(payload)
    parts = topic.split('/')
    if len(parts) != 3 or parts[0] != 'esp32' or parts[2] != 'telemetry':
        raise ValueError('invalid topic')
    if not isinstance(packet, dict) or packet.get('schema') != 1 or packet.get('fields') != FIELDS:
        raise ValueError('unsupported schema')
    if packet.get('device_id') != parts[1] or not parts[1]:
        raise ValueError('device mismatch')
    boot, seq, rows = packet.get('boot_id'), packet.get('seq'), packet.get('samples')
    if not isinstance(boot, str) or not 1 <= len(boot) <= 64 or not boot.isalnum():
        raise ValueError('invalid boot ID')
    if type(seq) is not int or seq < 0:
        raise ValueError('invalid sequence')
    if not isinstance(rows, list) or not 1 <= len(rows) <= 100:
        raise ValueError('invalid samples')
    previous = -1
    for row in rows:
        if not isinstance(row, list) or len(row) != len(FIELDS):
            raise ValueError('invalid sample width')
        if any(type(value) not in (int, float) or not math.isfinite(value) for value in row):
            raise ValueError('invalid numeric sample')
        if type(row[0]) is not int or row[0] < 0 or row[0] < previous:
            raise ValueError('invalid timestamp')
        previous = row[0]
    return packet


class Recorder:
    def __init__(self, directory):
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')
        self.path = directory / (stamp + '-' + uuid.uuid4().hex[:6] + '.csv')
        self.file = self.path.open('x', newline='', encoding='utf-8')
        self.csv = csv.writer(self.file)
        self.csv.writerow(HEADER)
        self.file.flush()
        self.lock = threading.Lock()
        self.points = deque(maxlen=1500)
        self.seen = set()
        self.recent = deque()
        self.batches = self.samples = self.duplicates = self.invalid = self.gaps = 0
        self.connected = False
        self.error = None
        self.last_received = None
        self.last_key = None
        self.last_seq = None

    def ingest(self, topic, payload):
        try:
            if len(payload) > 65536:
                raise ValueError('oversized message')
            packet = validate(topic, payload)
        except (ValueError, TypeError, UnicodeError, OverflowError):
            with self.lock:
                self.invalid += 1
            return False
        key = (packet['device_id'], packet['boot_id'], packet['seq'])
        received = datetime.now(timezone.utc).isoformat()
        with self.lock:
            if key in self.seen:
                self.duplicates += 1
                return False
            # Validate the whole batch before writing; flush each batch.
            self.csv.writerows([[received, *key, *row] for row in packet['samples']])
            self.file.flush()
            if key[:2] != self.last_key:
                self.points.clear()
                self.last_key, self.last_seq = key[:2], None
            if self.last_seq is not None and key[2] > self.last_seq + 1:
                self.gaps += key[2] - self.last_seq - 1
            self.last_seq = max(key[2], self.last_seq if self.last_seq is not None else key[2])
            self.points.extend(packet['samples'])
            self.seen.add(key)
            self.recent.append(key)
            if len(self.recent) > 4096:
                self.seen.remove(self.recent.popleft())
            self.batches += 1
            self.samples += len(packet['samples'])
            self.last_received = received
        return True

    def snapshot(self):
        with self.lock:
            return {'connected': self.connected, 'error': self.error,
                    'batches': self.batches, 'samples': self.samples,
                    'duplicates': self.duplicates, 'invalid': self.invalid,
                    'missing_batches': self.gaps, 'last_received': self.last_received,
                    'session': self.last_key, 'csv': str(self.path), 'points': list(self.points)}

    def connection(self, connected, error=None):
        with self.lock:
            self.connected, self.error = connected, error

    def close(self):
        self.file.close()


def handler_for(recorder):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = self.path.split('?', 1)[0]
            if path == '/api/data':
                body = json.dumps(recorder.snapshot(), allow_nan=False).encode()
                kind = 'application/json'
            elif path == '/':
                body = (ROOT / 'dashboard.html').read_bytes()
                kind = 'text/html; charset=utf-8'
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass
    return Handler


def mqtt_client(recorder, device, pose_relay=None):
    import paho.mqtt.client as mqtt
    with (ROOT / 'device_config.json').open() as source:
        config = json.load(source)
    password = config.get('mqtt_password')
    if not isinstance(password, str) or not password:
        raise ValueError('MQTT password is missing')
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                         client_id='monitor-' + uuid.uuid4().hex[:16])
    client.username_pw_set('tkfk_mqtt', password)
    context = ssl.create_default_context(cadata=(ROOT / 'emqx-ca.der').read_bytes())
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    client.tls_set_context(context)
    client.reconnect_delay_set(1, 30)
    client.max_queued_messages_set(1)
    client.max_inflight_messages_set(1)

    def on_connect(client, userdata, flags, reason, properties):
        if reason.is_failure:
            recorder.connection(False, 'MQTT authentication/connection rejected')
        else:
            client.subscribe('esp32/' + device + '/telemetry', qos=1)
            recorder.connection(True)
            print('MQTT connected; subscribed:', 'esp32/' + device + '/telemetry', flush=True)

    def on_disconnect(client, userdata, flags, reason, properties):
        recorder.connection(False, 'Disconnected; reconnecting' if reason.is_failure else None)

    def on_message(client, userdata, message):
        try:
            accepted = recorder.ingest(message.topic, message.payload)
            if accepted and pose_relay is not None and not message.retain:
                pose_relay.accept(validate(message.topic, message.payload))
        except OSError:
            recorder.connection(False, 'CSV write failed; check disk space')
            client.disconnect()

    def on_connect_fail(client, userdata):
        recorder.connection(False, 'Connection failed; retrying')

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    client.on_connect_fail = on_connect_fail
    client.connect_async(BROKER, 8883, keepalive=30)
    return client


def main():
    parser = argparse.ArgumentParser(description='MQTT CSV recorder + browser graphs (host only)')
    parser.add_argument('--device', default='e072a1e79cd0')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--output', type=Path, default=ROOT / 'recordings')
    parser.add_argument('--seconds', type=float, help='Stop after this many seconds')
    parser.add_argument('--demo', action='store_true', help='Synthetic data; never connects to broker')
    parser.add_argument('--pose-id', help='Also animate mqtt-dryer: ID on the website (1-12 letters/digits)')
    args = parser.parse_args()
    if not args.device.isalnum():
        parser.error('--device must be alphanumeric')
    if args.seconds is not None and args.seconds <= 0:
        parser.error('--seconds must be positive')
    relay = None
    if args.pose_id:
        if args.demo:
            parser.error('--pose-id cannot be used with --demo')
        from pose_bridge import PoseRelay
        try:
            relay = PoseRelay(args.pose_id)
        except ValueError as exc:
            parser.error(str(exc))
    recorder = Recorder(args.output)
    server = client = None
    try:
        server = ThreadingHTTPServer(('127.0.0.1', args.port), handler_for(recorder))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        print('Dashboard: http://127.0.0.1:%d' % server.server_port, flush=True)
        print('CSV:', recorder.path, flush=True)
        print('Stop: Control+C. CSV is flushed after each batch.', flush=True)
        if args.demo:
            recorder.connection(True, 'DEMO: synthetic data, not real sensor readings')
        else:
            client = mqtt_client(recorder, args.device, relay)
            if relay is not None:
                print('3D pose topic:', relay.topic, '(latest only; PUBACK backpressure; current sensor batches ~1Hz)', flush=True)
            client.loop_start()
        started = time.monotonic()
        seq = 0
        while args.seconds is None or time.monotonic() - started < args.seconds:
            if args.demo:
                rows = []
                for i in range(50):
                    t = seq + i / 50
                    rows.append([int(t * 1000), math.sin(t), math.cos(t), 1,
                                 30 * math.sin(t), 20 * math.cos(t), 0, 26])
                recorder.ingest('esp32/demo/telemetry', json.dumps(
                    {'schema': 1, 'device_id': 'demo', 'boot_id': 'demo', 'seq': seq,
                     'fields': FIELDS, 'samples': rows}).encode())
                seq += 1
            if relay is not None:
                relay.tick(client)
            time.sleep(.01 if relay is not None else 1)
    except KeyboardInterrupt:
        print('\nStopping…')
    finally:
        if client is not None:
            client.disconnect()
            client.loop_stop()
        if server is not None:
            server.shutdown()
            server.server_close()
        result = recorder.snapshot()
        recorder.close()
        if relay is not None:
            print('POSE_COMPLETE: sent=%d failed=%d' % (relay.sent, relay.failures), flush=True)
        print('COMPLETE: batches=%d samples=%d duplicates=%d invalid=%d' %
              (result['batches'], result['samples'], result['duplicates'], result['invalid']), flush=True)


if __name__ == '__main__':
    main()
