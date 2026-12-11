"""Manage the prototype Mac API and a temporary HTTPS tunnel; no board access.
Run with the project's paho-mqtt Python environment. State/logs stay outside git.
"""
import argparse
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
RUNTIME = Path.home() / 'Library/Application Support/DormDry'
STATE = RUNTIME / 'service.json'


def owned_process(entry):
    if not isinstance(entry,dict):
        return False
    pid = entry.get('pid')
    signature = entry.get('signature')
    if type(pid) is not int or pid <= 1 or not isinstance(signature,str) or not signature:
        return False
    result = subprocess.run(['ps','-p',str(pid),'-o','command='],capture_output=True,text=True)
    return result.returncode == 0 and signature in result.stdout


def stop_entry(entry):
    if not owned_process(entry):
        return
    os.kill(entry['pid'],signal.SIGINT)
    end=time.monotonic()+8
    while time.monotonic()<end and owned_process(entry):time.sleep(.1)
    if owned_process(entry):os.kill(entry['pid'],signal.SIGTERM)


def read_state():
    try:
        state=json.loads(STATE.read_text())
        return state if isinstance(state,dict) else {}
    except (OSError,ValueError):return {}


def stop():
    state=read_state()
    # Check command identity, not only PID; never kill a recycled unrelated PID.
    for role in ('tunnel','api'):stop_entry(state.get(role,{}))
    if STATE.exists():STATE.unlink()
    print('Stopped managed local API/tunnel. Public URL no longer serves this Mac.')


def status():
    state=read_state()
    print(json.dumps({'api_running':owned_process(state.get('api',{})),
                      'tunnel_running':owned_process(state.get('tunnel',{})),
                      'endpoint':state.get('endpoint'),'temporary_url':True},indent=2))


def start(args):
    state=read_state()
    if any(owned_process(state.get(role,{})) for role in ('api','tunnel')):
        raise ValueError('Managed service already exists. Use status or stop before restarting.')
    if not args.config or not args.username or not args.ca:
        raise ValueError('Start requires private --config, --username and --ca (password is never a CLI option).')
    binary=Path(args.cloudflared).expanduser().resolve()
    if not binary.is_file() or not os.access(binary,os.X_OK):
        raise ValueError('Install a checksum-verified official cloudflared binary first.')
    if any((Path.home()/'.cloudflared'/name).exists() for name in ('config.yml','config.yaml')):
        raise ValueError('Existing Cloudflare config found; review it before starting a temporary tunnel.')
    with socket.socket() as probe:probe.bind(('127.0.0.1',args.port))
    RUNTIME.mkdir(parents=True,exist_ok=True);RUNTIME.chmod(0o700)
    command=[sys.executable,str(ROOT/'run.py'),'--config',str(Path(args.config).expanduser().resolve()),
             '--username',args.username,'--device',args.device,'--ca',str(Path(args.ca).expanduser().resolve()),'--port',str(args.port)]
    if args.experimental_profile:
        if not args.installation:raise ValueError('Prototype requires --installation.')
        command+=['--experimental-profile',str(Path(args.experimental_profile).expanduser().resolve()),'--installation',args.installation]
    elif args.installation:raise ValueError('Installation requires a prototype profile.')
    children=[];state={}
    try:
        with (RUNTIME/'api.log').open('w') as log:
            api=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        children.append(api)
        state['api']={'pid':api.pid,'signature':str(ROOT/'run.py')}
        deadline=time.monotonic()+10
        while True:
            if api.poll() is not None:raise ValueError('API exited; inspect local api.log (no credentials are logged).')
            try:
                with urlopen('http://127.0.0.1:'+str(args.port)+'/api/status',timeout=1) as response:
                    if json.load(response).get('source')=='real':break
            except OSError:pass
            if time.monotonic()>deadline:raise ValueError('Local API did not become ready.')
            time.sleep(.2)
        tunnel_log=RUNTIME/'tunnel.log'
        tunnel_env={k:v for k,v in os.environ.items() if not k.startswith(('MQTT_','DORMDRY_'))}
        with tunnel_log.open('w') as log:
            tunnel=subprocess.Popen([str(binary),'tunnel','--no-autoupdate','--protocol','http2','--url','http://127.0.0.1:'+str(args.port)],
                                    stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True,env=tunnel_env)
        children.append(tunnel)
        state['tunnel']={'pid':tunnel.pid,'signature':str(binary)+' tunnel'}
        deadline=time.monotonic()+65;endpoint=None
        while time.monotonic()<deadline:
            if tunnel.poll() is not None:raise ValueError('Tunnel exited; inspect local tunnel.log.')
            match=re.search(r'https://[a-z0-9-]+\.trycloudflare\.com',tunnel_log.read_text())
            if match:
                endpoint=match.group(0)+'/api/status';break
            time.sleep(.5)
        if endpoint is None:raise ValueError('Temporary HTTPS URL was not issued.')
        # Use system curl trust, never --insecure; no secrets enter its arguments.
        # A new hostname can stay negatively cached by macOS/router DNS briefly.
        deadline=time.monotonic()+90
        while time.monotonic()<deadline:
            result=subprocess.run(['curl','--fail','--silent','--show-error','--max-time','8',endpoint],capture_output=True,text=True)
            if result.returncode==0:
                try:
                    payload=json.loads(result.stdout)
                    if payload.get('schema')==1 and payload.get('source')=='real' and isinstance(payload.get('machines'),list):break
                except (ValueError,AttributeError):pass
            time.sleep(3)
        else:raise ValueError('Public HTTPS check failed; site config not changed. '+result.stderr.strip()[:300])
        state.update(endpoint=endpoint,temporary_url=True,port=args.port)
        STATE.write_text(json.dumps(state,indent=2)+'\n');STATE.chmod(0o600)
        print('Public read-only API:',endpoint)
        print('Keep this Mac powered and online. Restarting the tunnel changes the URL.')
        print('State/logs:',RUNTIME)
    except BaseException:
        for child in reversed(children):
            if child.poll() is None:
                child.send_signal(signal.SIGINT)
                try:child.wait(timeout=8)
                except subprocess.TimeoutExpired:child.kill();child.wait()
        raise


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['start','status','stop'])
    parser.add_argument('--config');parser.add_argument('--username');parser.add_argument('--ca')
    parser.add_argument('--device',default='e072a1e79cd0')
    parser.add_argument('--port',type=int,default=8787)
    parser.add_argument('--experimental-profile');parser.add_argument('--installation')
    parser.add_argument('--cloudflared',default=str(Path.home()/'.local/share/dormdry/bin/cloudflared'))
    args=parser.parse_args()
    try:
        if args.action=='start':start(args)
        elif args.action=='stop':stop()
        else:status()
    except (ValueError,OSError) as exc:parser.error(str(exc))


if __name__=='__main__':main()
