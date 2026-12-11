"""Optional HOST-SERVER read-only MQTT -> HTTPS snapshot adapter.
Not deployed by GitHub Pages. No board access and no MQTT application publishes.
Run only when an operator provisions the separate backend and MQTT read-only ACL.
"""
from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import threading
import time

from classifier import VibrationClassifier
from runtime_config import load_settings, tls_context

FIELDS = ['uptime_ms','ax_g','ay_g','az_g','gx_dps','gy_dps','gz_dps','temp_c']
ALLOWED = {'unknown','running','available','complete'}
STALE_SECONDS = 30


class Store:
    def __init__(self, classifier=None, clock=time.time, device_id=None):
        self.device_id = device_id
        self.retired_boots = deque(maxlen=16)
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
            if (not isinstance(d, dict) or type(d.get('schema')) is not int
                    or d['schema'] != 1 or d.get('fields') != FIELDS
                    or (self.device_id is not None and d.get('device_id') != self.device_id)):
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
                if boot in self.retired_boots:
                    return False
                if self.boot is not None:
                    self.retired_boots.append(self.boot)
                self.classifier.reset()
            elif self.disconnected or (self.last_seen is not None and self.clock() - self.last_seen > STALE_SECONDS):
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
                machine = {'id':'dryer-1','state':state,
                           'observedAt':datetime.fromtimestamp(self.last_seen,timezone.utc).isoformat()}
                if getattr(self.classifier, 'experimental', False) is True:
                    machine['classifier'] = {'id':self.classifier.id, 'validated':False}
                machines.append(machine)
            return {'schema':1,'source':'real','machines':machines}


def handler_for(store, allowed_origin):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(5)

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
        do_OPTIONS = do_POST

        def log_message(self,*args):
            pass
    return Handler


def main(settings=None):
    import paho.mqtt.client as mqtt
    try:
        settings = settings or load_settings()
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    prefix='esp32/'+settings.device_id
    classifier = None
    if settings.experimental_profile is not None:
        from prototype_classifier import PrototypeClassifier, read_profile
        try:
            classifier = PrototypeClassifier(read_profile(settings.experimental_profile),settings.device_id,settings.installation_id)
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
    store=Store(classifier=classifier,device_id=settings.device_id)
    client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.username_pw_set(settings.username,settings.password)
    client.tls_set_context(tls_context(settings))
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
    server=ThreadingHTTPServer(('127.0.0.1',settings.port),handler_for(store,settings.allowed_origin))
    try:
        client.connect_async('k2f27fd8.ala.asia-southeast1.emqxsl.com',8883,30)
        client.loop_start()
        print('Read-only API: http://127.0.0.1:'+str(server.server_port)+'/api/status',flush=True)
        mode = 'installation-bound prototype' if classifier is not None else 'unknown-only default'
        print('TLS MQTT subscriber enabled; classifier: '+mode+'. Public deployment requires HTTPS.',flush=True)
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        client.disconnect()
        client.loop_stop()
        server.server_close()


if __name__ == '__main__':
    main()
