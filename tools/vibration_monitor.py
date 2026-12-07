"""HOST-only vibration collector/replay/demo. No MQTT publishes or board access."""
import argparse
from collections import deque
import csv
from dataclasses import asdict
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import random
import re
import ssl
import sys
import threading
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'gateway'))
from vibration import FilterConfig, NoiseProfile, VibrationPipeline

FIELDS = ['uptime_ms','ax_g','ay_g','az_g','gx_dps','gy_dps','gz_dps','temp_c']
EXTRA = ['magnitude_g','dynamic_x_g','dynamic_y_g','dynamic_z_g','vibration_g',
         'noise_excess_g','window_rms_g','window_peak_g','rms_above_noise_g',
         'noise_floor_g','quality','window_ready','lost_slots']
LABELS = ('unknown','sensor_rest','dryer_stopped','dryer_running','neighbor_running','handling')


def validate_rows(rows):
    if not isinstance(rows,list) or not 1 <= len(rows) <= 100:
        raise ValueError('Invalid batch size')
    previous = -1
    for row in rows:
        if not isinstance(row,(list,tuple)) or len(row) != 8:
            raise ValueError('Invalid row width')
        if any(type(v) not in (int,float) or not math.isfinite(v) for v in row):
            raise ValueError('Invalid numeric sample')
        if type(row[0]) is not int or not 0 <= row[0] <= 2**53 or row[0] <= previous:
            raise ValueError('Invalid sample time')
        if any(abs(v)>32 for v in row[1:4]) or any(abs(v)>5000 for v in row[4:7]):
            raise ValueError('Sensor values outside supported range')
        previous = row[0]


class Collector:
    def __init__(self, output, source, origin, label, device_id, config, profile=None):
        if source not in ('real','simulation','replay') or origin not in (None,'real','simulation') or label not in LABELS:
            raise ValueError('Invalid source or manual label')
        if (source == 'real' and origin != 'real') or (source == 'simulation' and origin != 'simulation'):
            raise ValueError('Source/provenance mismatch')
        if profile and (profile.origin != origin or profile.device_id != device_id):
            raise ValueError('Noise profile origin/device mismatch; simulation profiles cannot be used for real input')
        self.source,self.origin,self.label,self.device_id = source,origin,label,device_id
        self.pipeline = VibrationPipeline(config,profile)
        self.lock = threading.Lock()
        self.points = deque(maxlen=1500)
        self.calibration_points = deque(maxlen=15000)
        self.samples = self.invalid = self.duplicates = 0
        self.batches = self.missing_batches = 0
        self.boot = None
        self.sequence = -1
        self.retired_boots = deque(maxlen=16)
        self.last_received = None
        self.connected = source != 'real'
        self.error = None
        output.mkdir(parents=True,exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')
        self.path = output / (stamp+'-'+source+'-'+label+'-'+uuid.uuid4().hex[:6]+'.csv')
        self.file = self.path.open('x',newline='',encoding='utf-8')
        self.writer = csv.writer(self.file)
        self.writer.writerow(['received_utc','source','label','device_id','boot_id','seq']+FIELDS+EXTRA)
        self.file.flush()

    def connection(self, connected, error=None):
        with self.lock:
            self.connected,self.error = connected,error

    def ingest(self, rows, boot, seq):
        try:
            validate_rows(rows)
            if (not isinstance(boot,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',boot)
                    or type(seq) is not int or seq < 0):
                raise ValueError('Invalid session')
        except (ValueError,TypeError):
            with self.lock:self.invalid+=1
            return False
        with self.lock:
            if boot == self.boot and seq <= self.sequence:
                self.duplicates+=1
                return False
            if boot != self.boot:
                if boot in self.retired_boots:
                    self.duplicates+=1
                    return False
                if self.boot is not None:
                    self.retired_boots.append(self.boot)
                self.pipeline.reset()
                self.points.clear()
                self.calibration_points.clear()
            elif rows[0][0] <= self.pipeline.last_ms:
                self.invalid+=1
                return False
            if boot == self.boot and seq > self.sequence+1:
                self.missing_batches+=seq-self.sequence-1
            self.boot,self.sequence=boot,seq
            received=datetime.now(timezone.utc).isoformat()
            for row in rows:
                point=self.pipeline.push(row)
                self.points.append(point)
                self.calibration_points.append(point)
                self.writer.writerow([received,self.source,self.label,self.device_id,boot,seq]+list(row)+[point[k] for k in EXTRA])
                self.samples+=1
            self.file.flush()
            self.batches+=1
            self.last_received=time.time()
        return True

    def mqtt_packet(self, payload, retained=False):
        try:
            if retained or len(payload)>65536:return False
            d=json.loads(payload)
            if (not isinstance(d,dict) or type(d.get('schema')) is not int or d['schema']!=1
                    or d.get('device_id')!=self.device_id or d.get('fields')!=FIELDS):
                raise ValueError('Invalid telemetry contract')
            return self.ingest(d.get('samples'),d.get('boot_id'),d.get('seq'))
        except (ValueError,TypeError,UnicodeError,OverflowError):
            with self.lock:self.invalid+=1
            return False

    def snapshot(self):
        with self.lock:
            age=None if self.last_received is None else max(0,time.time()-self.last_received)
            return {'schema':1,'source':self.source,'origin':self.origin,'label':self.label,
                    'connected':self.connected,'error':self.error,'seconds_since_receive':age,
                    'device_id':self.device_id,'samples':self.samples,'batches':self.batches,
                    'invalid':self.invalid,'duplicates':self.duplicates,'missing_batches':self.missing_batches,
                    'config':asdict(self.pipeline.config),'noise_profile':self.pipeline.profile.to_dict() if self.pipeline.profile else None,
                    'machine_state':'unknown','classifier_validated':False,
                    'points':list(self.points)}

    def calibrate(self):
        if self.origin not in ('real','simulation'):
            raise ValueError('Specify the recording origin before calibrating')
        with self.lock:
            return NoiseProfile.calibrate(list(self.calibration_points),self.device_id,
                                          self.origin,self.label,self.pipeline.config)

    def close(self):self.file.close()


def handler_for(collector):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == '/api/signal':
                body=json.dumps(collector.snapshot(),allow_nan=False).encode();kind='application/json'
            elif self.path == '/':
                body=(ROOT/'tools/vibration_dashboard.html').read_bytes();kind='text/html; charset=utf-8'
            else:
                self.send_error(404);return
            self.send_response(200);self.send_header('Content-Type',kind)
            self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(body)
        def log_message(self,*args):pass
    return Handler


def make_mqtt(collector,args):
    import paho.mqtt.client as mqtt
    username=args.username or os.environ.get('MQTT_USERNAME')
    password=os.environ.get('MQTT_PASSWORD')
    if args.config:
        with args.config.open() as source:private=json.load(source)
        username=username or private.get('mqtt_username')
        password=password or private.get('mqtt_password')
    if not isinstance(username,str) or not username or not isinstance(password,str) or not password:
        raise ValueError('Provide server-only MQTT_USERNAME/MQTT_PASSWORD or private --config and --username')
    client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id='vibration-reader-'+uuid.uuid4().hex[:12])
    client.username_pw_set(username,password)
    ca=args.ca or ROOT.parent/'esp32-ble-wifi/emqx-ca.der'
    context=ssl.create_default_context(cadata=ca.read_bytes()) if ca.is_file() else ssl.create_default_context()
    context.minimum_version=ssl.TLSVersion.TLSv1_2
    client.tls_set_context(context);client.reconnect_delay_set(1,30);client.connect_timeout=5
    topic='esp32/'+args.device+'/telemetry'
    def connect(c,u,flags,reason,props):
        if reason.is_failure:collector.connection(False,'MQTT login rejected')
        else:c.subscribe(topic,qos=1)
    def subscribed(c,u,mid,reasons,props):
        ok=all(not reason.is_failure for reason in reasons)
        collector.connection(ok,None if ok else 'MQTT subscription denied')
    def disconnected(c,u,flags,reason,props):collector.connection(False,'Disconnected; reconnecting')
    def message(c,u,msg):
        if msg.topic==topic:
            try:collector.mqtt_packet(msg.payload,msg.retain)
            except OSError:
                collector.connection(False,'CSV write failed; check disk');c.disconnect()
    client.on_connect=connect;client.on_subscribe=subscribed;client.on_disconnect=disconnected;client.on_message=message
    client.on_connect_fail=lambda c,u:collector.connection(False,'MQTT connection failed')
    client.connect_async('k2f27fd8.ala.asia-southeast1.emqxsl.com',8883,30)
    return client


def replay_batches(path,device):
    with path.open(newline='',encoding='utf-8-sig') as f:
        reader=csv.DictReader(f)
        required=set(FIELDS+['device_id','boot_id','seq'])
        if not required.issubset(reader.fieldnames or []):raise ValueError('CSV lacks telemetry columns')
        group=[];key=None
        for value in reader:
            if value['device_id']!=device:continue
            current=(value['boot_id'],int(value['seq']))
            row=[int(value['uptime_ms'])]+[float(value[k]) for k in FIELDS[1:]]
            if key is not None and current!=key:
                yield key,group;group=[]
            key=current;group.append(row)
            if len(group)>100:raise ValueError('CSV batch too large')
        if key is not None:yield key,group


def demo_rows(start,count,hz,rest=False):
    rng=random.Random(start+17)
    result=[]
    for i in range(count):
        t=(start+i)/hz
        amp=.0015 if rest else (.035 if int(t/8)%2 else .002)
        result.append([round(t*1000),amp*math.sin(2*math.pi*6*t)+rng.gauss(0,.0003),
                       amp*.6*math.sin(2*math.pi*9*t)+rng.gauss(0,.0003),
                       1+amp*.4*math.sin(2*math.pi*4*t)+rng.gauss(0,.0003),0,0,0,26])
    return result


def main():
    parser=argparse.ArgumentParser(description='Host-only XYZ -> scalar vibration, CSV and local graph')
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--demo',action='store_true');mode.add_argument('--replay',type=Path);mode.add_argument('--mqtt',action='store_true')
    parser.add_argument('--seconds',type=float,default=60)
    parser.add_argument('--device',default='e072a1e79cd0')
    parser.add_argument('--label',choices=LABELS,default='unknown')
    parser.add_argument('--recording-origin',choices=('real','simulation'))
    parser.add_argument('--port',type=int,default=8877)
    parser.add_argument('--open',action='store_true',help='Open the local dashboard in the host browser')
    parser.add_argument('--output',type=Path,default=ROOT/'recordings/vibration')
    parser.add_argument('--highpass',type=float,default=.5);parser.add_argument('--lowpass',type=float,default=15)
    parser.add_argument('--sample-hz',type=float,default=50)
    parser.add_argument('--noise-profile',type=Path);parser.add_argument('--calibrate-noise',action='store_true')
    parser.add_argument('--config',type=Path);parser.add_argument('--username');parser.add_argument('--ca',type=Path)
    args=parser.parse_args()
    if not math.isfinite(args.seconds) or not 0<args.seconds<=86400:parser.error('--seconds must be 0..86400')
    if not re.fullmatch(r'[a-fA-F0-9]{12}',args.device):parser.error('Invalid device ID')
    if args.calibrate_noise and args.label not in ('sensor_rest','dryer_stopped'):parser.error('Noise calibration needs --label sensor_rest or dryer_stopped')
    config=FilterConfig(sample_hz=args.sample_hz,highpass_hz=args.highpass,lowpass_hz=args.lowpass)
    source='simulation' if args.demo else 'replay' if args.replay else 'real'
    origin='simulation' if args.demo else args.recording_origin if args.replay else 'real'
    device='simulation' if args.demo else args.device
    profile=NoiseProfile.from_dict(json.loads(args.noise_profile.read_text())) if args.noise_profile else None
    collector=Collector(args.output,source,origin,args.label,device,config,profile)
    server=client=None
    try:
        server=ThreadingHTTPServer(('127.0.0.1',args.port),handler_for(collector))
        threading.Thread(target=server.serve_forever,daemon=True).start()
        print('START: vibration features; source='+source+'; machine state remains UNKNOWN',flush=True)
        print('Dashboard: http://127.0.0.1:'+str(server.server_port),flush=True)
        print('CSV:',collector.path,flush=True)
        if args.open:
            import webbrowser
            webbrowser.open('http://127.0.0.1:'+str(server.server_port))
        end=time.monotonic()+args.seconds
        if args.replay:
            # Offline pass, not real-time monitoring. Process at most the selected
            # sensor-time span and wall timeout, never silently loop the recording.
            elapsed=0;previous_ms=None;previous_boot=None;finished=False
            for (boot,seq),rows in replay_batches(args.replay,args.device):
                if time.monotonic()>=end:break
                selected=[]
                for row in rows:
                    delta=0 if boot!=previous_boot or previous_ms is None else max(0,row[0]-previous_ms)
                    if elapsed+delta>args.seconds*1000:
                        finished=True;break
                    elapsed+=delta;previous_ms=row[0];previous_boot=boot;selected.append(row)
                if selected:collector.ingest(selected,boot,seq)
                if finished:break
            collector.connection(False,'Recorded-data replay complete (not live)')
        else:
            if args.mqtt:
                client=make_mqtt(collector,args);client.loop_start()
            start=time.monotonic();seq=0;next_demo=start
            while time.monotonic()<end:
                if args.demo and time.monotonic()>=next_demo:
                    count=min(100,max(1,round(args.sample_hz)))
                    collector.ingest(demo_rows(seq*count,count,args.sample_hz,args.calibrate_noise),'demo',seq)
                    seq+=1;next_demo+=count/args.sample_hz
                time.sleep(.02)
        if args.calibrate_noise:
            result=collector.calibrate()
            output=collector.path.with_suffix('.noise.json')
            output.write_text(json.dumps(result.to_dict(),indent=2)+'\n')
            print('Noise profile:',output,'origin='+result.origin,flush=True)
    except KeyboardInterrupt:print('\nStopping; CSV preserved',flush=True)
    finally:
        if client:
            client.disconnect();client.loop_stop()
        if server:
            server.shutdown();server.server_close()
        state=collector.snapshot();collector.close()
        # Keep an offline view after a finite capture/replay exits. It is always
        # labelled as a saved snapshot, even when its original source was real.
        state['view_mode']='snapshot'
        snapshot_path=collector.path.with_suffix('.snapshot.json')
        snapshot_path.write_text(json.dumps(state,allow_nan=False,indent=2)+'\n')
        page=(ROOT/'tools/vibration_dashboard.html').read_text()
        embedded=json.dumps(state,allow_nan=False).replace('<','\\u003c')
        page=page.replace('<script>', '<script>window.__VIBRATION_SNAPSHOT='+embedded+';</script>\n<script>',1)
        page_path=collector.path.with_suffix('.html');page_path.write_text(page)
        print('Saved graph:',page_path,flush=True)
        print('COMPLETE: samples=%s batches=%s invalid=%s' % (state['samples'],state['batches'],state['invalid']),flush=True)


if __name__=='__main__':main()
