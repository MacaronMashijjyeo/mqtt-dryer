"""Optional HOST-SERVER read-only MQTT -> HTTPS snapshot adapter.
Not deployed by GitHub Pages. No board access and no MQTT application publishes.
Run only when an operator provisions the separate backend and MQTT read-only ACL.
"""
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
import ssl
import threading
import time
from pathlib import Path

from classifier import VibrationClassifier

FIELDS = ['uptime_ms','ax_g','ay_g','az_g','gx_dps','gy_dps','gz_dps','temp_c']
ALLOWED = {'unknown','running','available','complete'}
STALE_SECONDS = 30


class Store:
    def __init__(self, classifier=None, clock=time.time):
        self.classifier = classifier or VibrationClassifier()
        self.clock = clock
        self.lock = threading.Lock()
        self.last_seen = None
        self.state = 'unknown'
        self.boot = None
        self.sequence = -1
        self.disconnected = False

    def accept(self, payload, retained=False):
        if retained or len(payload) > 65536:
            return False
        try:
            d = json.loads(payload)
            if not isinstance(d, dict) or d.get('schema') != 1 or d.get('fields') != FIELDS:
                return False
            rows = d.get('samples')
            if not isinstance(rows, list) or not 1 <= len(rows) <= 100:
                return False
            previous = -1
            for row in rows:
                if not isinstance(row, list) or len(row) != 8 or any(type(v) not in (int,float) or not math.isfinite(v) for v in row):
                    return False
                if type(row[0]) is not int or row[0] < 0 or row[0] < previous:
                    return False
                previous = row[0]
            boot, sequence = d.get('boot_id'), d.get('seq')
            if not isinstance(boot,str) or not 1 <= len(boot) <= 64 or type(sequence) is not int or sequence < 0:
                return False
        except (ValueError,TypeError,UnicodeError,OverflowError):
            return False
        with self.lock:
            if boot == self.boot and sequence <= self.sequence:
                return False
            if boot != self.boot:
                self.classifier.reset()
            # Fail closed if a future classifier fails or returns unsupported states.
            try:
                state = self.classifier.update(rows)
                self.state = state if state in ALLOWED else 'unknown'
            except Exception:
                self.state = 'unknown'
            self.boot, self.sequence = boot, sequence
            self.last_seen = self.clock()
            self.disconnected = False
        return True

    def connection_lost(self):
        with self.lock:
            self.disconnected = True

    def snapshot(self):
        with self.lock:
            # No observation means no invented timestamp or availability.
            machines = []
            if self.last_seen is not None:
                state = 'offline' if self.disconnected or self.clock() - self.last_seen > STALE_SECONDS else self.state
                machines.append({'id':'dryer-1','state':state,
                                 'observedAt':datetime.fromtimestamp(self.last_seen,timezone.utc).isoformat()})
            return {'schema':1,'source':'real','machines':machines}


def handler_for(store, allowed_origin):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != '/api/status':
                self.send_error(404)
                return
            body=json.dumps(store.snapshot(),allow_nan=False).encode()
            self.send_response(200)
            self.send_header('Content-Type','application/json; charset=utf-8')
            self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Vary','Origin')
            if self.headers.get('Origin') == allowed_origin:
                self.send_header('Access-Control-Allow-Origin',allowed_origin)
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            self.send_error(405)

        do_PUT = do_POST
        do_DELETE = do_POST
        do_PATCH = do_POST

        def log_message(self,*args):
            pass
    return Handler


def main():
    import paho.mqtt.client as mqtt
    username=os.environ.get('MQTT_USERNAME')
    password=os.environ.get('MQTT_PASSWORD')
    if not username or not password:
        raise SystemExit('Set server-only MQTT_USERNAME and MQTT_PASSWORD (subscribe-only account).')
    device=os.environ.get('MQTT_DEVICE_ID','e072a1e6e010')
    if len(device)!=12 or any(c not in '0123456789abcdefABCDEF' for c in device):
        raise SystemExit('Invalid MQTT_DEVICE_ID')
    prefix='esp32/'+device
    store=Store()
    client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.username_pw_set(username,password)
    ca=os.environ.get('MQTT_CA_FILE')
    context=ssl.create_default_context(cadata=Path(ca).read_bytes()) if ca else ssl.create_default_context()
    context.minimum_version=ssl.TLSVersion.TLSv1_2
    client.tls_set_context(context)
    client.reconnect_delay_set(1,30)
    def connect(c,u,flags,reason,properties):
        if not reason.is_failure:
            c.subscribe([(prefix+'/telemetry',1),(prefix+'/status',0)])
        else:
            store.connection_lost()
    def disconnect(c,u,flags,reason,properties):
        store.connection_lost()
    def message(c,u,msg):
        if msg.topic == prefix+'/telemetry':
            store.accept(msg.payload,msg.retain)
        elif msg.topic == prefix+'/status':
            try:
                d=json.loads(msg.payload)
                if isinstance(d,dict) and d.get('online') is False:
                    store.connection_lost()
            except (ValueError,UnicodeError):
                pass
    client.on_connect=connect
    client.on_disconnect=disconnect
    client.on_message=message
    origin=os.environ.get('DORMDRY_ALLOWED_ORIGIN','https://macaronmashijjyeo.github.io')
    server=ThreadingHTTPServer(('127.0.0.1',int(os.environ.get('PORT','8787'))),handler_for(store,origin))
    try:
        client.connect_async('k2f27fd8.ala.asia-southeast1.emqxsl.com',8883,30)
        client.loop_start()
        print('Read-only snapshot API on localhost; requires HTTPS reverse proxy for public deployment.',flush=True)
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        client.disconnect()
        client.loop_stop()
        server.server_close()


if __name__ == '__main__':
    main()
