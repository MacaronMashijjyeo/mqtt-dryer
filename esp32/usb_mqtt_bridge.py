"""Host USB -> verified-TLS MQTT relay. No secrets or commands sent to USB.
The board supplies the real samples/boot/sequence. Mac publishes them unchanged.
"""
import argparse
import glob
import json
import math
import os
from pathlib import Path
import signal
import ssl
import subprocess
import sys
import time

FIELDS=['uptime_ms','ax_g','ay_g','az_g','gx_dps','gy_dps','gz_dps','temp_c']
RUNTIME=Path.home()/'Library/Application Support/DormDry'
STATE=RUNTIME/'usb-bridge.json'


class USBFrames:
    def __init__(self,device):
        self.device=device
        self.buffer=b''
        self.invalid=0
        self.status=None

    def feed(self,data):
        self.buffer+=data
        if len(self.buffer)>65536:
            self.buffer=b'';self.invalid+=1
            return []
        frames=[]
        while b'\n' in self.buffer:
            line,self.buffer=self.buffer.split(b'\n',1)
            line=line.strip()
            if not line.startswith(b'{'):continue
            try:
                d=json.loads(line)
                if not isinstance(d,dict) or d.get('device_id')!=self.device:
                    raise ValueError()
                if d.get('type')=='usb_status':
                    self.status={k:d.get(k) for k in ('boot_id','sensor_ready','state','sampled','missed_slots','max_gap_ms')}
                    continue
                if type(d.get('schema')) is not int or d['schema']!=1 or d.get('fields')!=FIELDS:
                    raise ValueError()
                rows=d.get('samples')
                if not isinstance(rows,list) or not 1<=len(rows)<=100:raise ValueError()
                if not isinstance(d.get('boot_id'),str) or not 1<=len(d['boot_id'])<=64:raise ValueError()
                if type(d.get('seq')) is not int or d['seq']<0:raise ValueError()
                previous=-1
                for row in rows:
                    if not isinstance(row,list) or len(row)!=8:raise ValueError()
                    if any(type(v) not in (int,float) or not math.isfinite(v) for v in row):raise ValueError()
                    if type(row[0]) is not int or row[0]<0 or row[0]<=previous:raise ValueError()
                    previous=row[0]
                    if any(abs(v)>32 for v in row[1:4]) or any(abs(v)>5000 for v in row[4:7]):raise ValueError()
                d['transport']='usb'
                frames.append(d)
            except (ValueError,TypeError,UnicodeError):self.invalid+=1
        return frames


def status_or_stop(action):
    try:state=json.loads(STATE.read_text())
    except (ValueError,OSError):state={}
    pid=state.get('pid');running=False
    if type(pid) is int and pid>1:
        ps=subprocess.run(['ps','-p',str(pid),'-o','command='],capture_output=True,text=True)
        running=ps.returncode==0 and str(Path(__file__).resolve())+' run' in ps.stdout
    if action=='stop' and running:
        os.kill(pid,signal.SIGINT)
        print('USB bridge stop requested; broker will report offline.')
    else:print(json.dumps({'running':running,'mode':'usb','pid':pid if running else None}))


def run(args):
    import serial
    import paho.mqtt.client as mqtt
    with Path(args.config).expanduser().open() as file:password=json.load(file).get('mqtt_password')
    if not isinstance(password,str) or not password:raise ValueError('Private MQTT configuration is missing')
    prefix='esp32/'+args.device
    offline=json.dumps({'device_id':args.device,'online':False,'transport':'usb'})
    client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id='usb-'+args.device+'-'+os.urandom(3).hex())
    client.username_pw_set(args.username,password);password=None
    client.tls_set_context(ssl.create_default_context(cadata=Path(args.ca).expanduser().read_bytes()))
    client.reconnect_delay_set(1,30);client.max_inflight_messages_set(1);client.max_queued_messages_set(2)
    client.will_set(prefix+'/status',offline,qos=1,retain=True)
    def connected(c,u,flags,reason,props):print('MQTT:',str(reason),flush=True)
    client.on_connect=connected
    client.connect_async('k2f27fd8.ala.asia-southeast1.emqxsl.com',8883,30)
    RUNTIME.mkdir(parents=True,exist_ok=True);RUNTIME.chmod(0o700)
    STATE.write_text(json.dumps({'pid':os.getpid(),'device_id':args.device,'mode':'usb'})+'\n');STATE.chmod(0o600)
    raw=None;parser=USBFrames(args.device);latest=None;pending=None;last_sent=None
    received=published=samples=0;last_frame=0;last_status=0;online=False
    start=time.monotonic();last_log=start;next_open=start
    print('START: real USB -> TLS MQTT bridge; device='+args.device,flush=True)
    client.loop_start()
    try:
        while args.seconds is None or time.monotonic()-start<args.seconds:
            now=time.monotonic()
            if raw is None and now>=next_open:
                ports=glob.glob('/dev/cu.usbmodem*')
                port=args.port if args.port and Path(args.port).exists() else ports[0] if len(ports)==1 else None
                if port:
                    try:
                        raw=serial.Serial(port=None,baudrate=115200,timeout=.1)
                        raw.rts=False;raw.dtr=True;raw.port=port;raw.open()
                        parser.buffer=b''
                        print('USB opened:',port,flush=True)
                    except (serial.SerialException,OSError):
                        if raw:raw.close()
                        raw=None
                next_open=now+1
            if raw is not None:
                try:
                    data=raw.read(min(max(raw.in_waiting,1),8192))
                    for frame in parser.feed(data):
                        latest=frame;received+=1;samples+=len(frame['samples']);last_frame=time.monotonic()
                except (serial.SerialException,OSError):
                    raw.close();raw=None;parser.buffer=b''
                    print('USB disconnected; waiting for the same device.',flush=True)
            else:time.sleep(.05)
            now=time.monotonic()
            if not client.is_connected():
                online=False;pending=None
            else:
                active=latest is not None and now-last_frame<3
                if active and (not online or now-last_status>=10):
                    status={'online':True,'device_id':args.device,'boot_id':latest['boot_id'],'sensor_ready':True,'state':'usb_streaming','transport':'usb'}
                    client.publish(prefix+'/status',json.dumps(status),qos=0,retain=True)
                    online=True;last_status=now
                elif not active and online:
                    client.publish(prefix+'/status',offline,qos=0,retain=True);online=False
                if pending is not None and pending.is_published():pending=None;published+=1
                identity=(latest.get('boot_id'),latest.get('seq')) if latest else None
                if active and pending is None and identity!=last_sent:
                    info=client.publish(prefix+'/telemetry',json.dumps(latest,allow_nan=False),qos=1,retain=False)
                    if info.rc==mqtt.MQTT_ERR_SUCCESS:pending=info;last_sent=identity
            if now-last_log>=10:
                print('USB_STATS:',json.dumps({'batches_received':received,'batches_acked':published,'samples':samples,'invalid_lines':parser.invalid,'mqtt_connected':client.is_connected(),'board':parser.status}),flush=True)
                last_log=now
    except KeyboardInterrupt:pass
    finally:
        if client.is_connected():
            info=client.publish(prefix+'/status',offline,qos=1,retain=True)
            try:info.wait_for_publish(timeout=2)
            except (RuntimeError,ValueError):pass
        if raw is not None:raw.close()
        client.disconnect();client.loop_stop()
        print('COMPLETE: USB bridge stopped; received=%s acked=%s samples=%s invalid=%s' % (received,published,samples,parser.invalid),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['run','status','stop'])
    parser.add_argument('--config');parser.add_argument('--username');parser.add_argument('--ca')
    parser.add_argument('--device',default='e072a1e79cd0');parser.add_argument('--port')
    parser.add_argument('--seconds',type=float)
    args=parser.parse_args()
    if args.action!='run':return status_or_stop(args.action)
    if not args.config or not args.username or not args.ca:parser.error('run requires --config, --username, --ca')
    if args.seconds is not None and (not math.isfinite(args.seconds) or args.seconds<=0):parser.error('--seconds must be positive')
    try:run(args)
    except (ValueError,OSError) as exc:parser.error(str(exc))


if __name__=='__main__':main()
