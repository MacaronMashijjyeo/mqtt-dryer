"""Fit an installation-bound prototype and replay CSVs. No network or device I/O."""
import argparse
from collections import Counter
import csv
from dataclasses import asdict
import json
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'gateway'))
from prototype_classifier import PrototypeClassifier, PrototypeProfile, read_profile
from vibration import FilterConfig, VibrationPipeline

FIELDS = ['uptime_ms','ax_g','ay_g','az_g','gx_dps','gy_dps','gz_dps','temp_c']


def recording(path, device, origin):
    with Path(path).open(newline='', encoding='utf-8-sig') as file:
        reader = csv.DictReader(file)
        if not set(FIELDS + ['device_id','source','label','boot_id']).issubset(reader.fieldnames or []):
            raise ValueError('CSV requires raw telemetry, device, origin, boot and manual label fields')
        count = 0
        for row in reader:
            if row['device_id'] != device or row['source'] != origin or row['label'] not in ('dryer_running','dryer_stopped'):
                raise ValueError('CSV device/origin/label mismatch; do not silently relabel or mix sources')
            if not row['boot_id']:
                raise ValueError('Missing boot identity')
            values = [int(row[FIELDS[0]])] + [float(row[k]) for k in FIELDS[1:]]
            count += 1
            yield row['boot_id'], row['label'], values
        if not count:
            raise ValueError('Empty recording cannot calibrate or test a classifier')


def feature_values(path, device, origin, config, expected_label):
    pipeline = VibrationPipeline(config)
    boot = None
    values = []
    quality = Counter()
    count = 0
    for current_boot, label, row in recording(path, device, origin):
        if label != expected_label:
            raise ValueError('Calibration file has the wrong manual label')
        if current_boot != boot:
            pipeline.reset(); boot = current_boot
        point = pipeline.push(row)
        count += 1
        quality[point['quality']] += 1
        if point['quality'] == 'ok' and point['window_ready']:
            values.append(point['window_rms_g'])
    if len(values) < config.sample_hz * 5:
        raise ValueError('Need at least five seconds of quality-ready feature samples per calibration file')
    return values, {'file':Path(path).name,'label':expected_label,'samples':count,
                    'ready_samples':len(values),'quality':dict(quality),
                    'rms_min_g':min(values),'rms_median_g':statistics.median(values),'rms_max_g':max(values)}


def fit(running_paths, stopped_paths, device, installation, origin='real'):
    # Require enough valid data for fitting; a short rest CSV can still be replayed.
    config = FilterConfig()
    active, rest, files = [], [], []
    for label, paths, target in [('dryer_running',running_paths,active),('dryer_stopped',stopped_paths,rest)]:
        if not paths:
            raise ValueError('Both running and stopped calibration recordings are required')
        for path in paths:
            values, summary = feature_values(path,device,origin,config,label)
            target.extend(values);files.append(summary)
    rest_high, running_low = max(rest), min(active)
    if not 0 < rest_high < running_low:
        raise ValueError('Calibration classes overlap: do not invent a separating threshold')
    # Two log-spaced margins in the observed gap. Not universal dryer constants.
    ratio = running_low / rest_high
    profile = PrototypeProfile(device, installation, origin, asdict(config),
                               rest_high * ratio**(1/3), rest_high * ratio**(2/3),
                               calibration_files=[f['file'] for f in files])
    return profile, files


def replay(path, profile, installation, output):
    classifier = PrototypeClassifier(profile,profile.device_id,installation,profile.origin)
    counts = Counter();transitions = [];boot = None;last_state = None
    output = Path(output);output.mkdir(parents=True,exist_ok=True)
    trace = output / (Path(path).stem + '.decisions.csv')
    with trace.open('w',newline='') as file:
        writer = csv.writer(file)
        writer.writerow(['boot_id','uptime_ms','manual_label','state','window_rms_g','window_ready','quality'])
        for current_boot, label, row in recording(path,profile.device_id,profile.origin):
            if current_boot != boot:
                classifier.reset();boot=current_boot;last_state=None
            state = classifier.update([row]);point=classifier.latest
            expected = 'running' if label=='dryer_running' else 'available'
            counts['samples'] += 1
            counts['quality_ready_samples'] += int(point['window_ready'] and point['quality']=='ok')
            if state == 'unknown':counts['unknown_samples'] += 1
            else:
                counts['decided_samples'] += 1
                counts['matching_decided_samples'] += int(state==expected)
            if state != last_state:
                transitions.append({'boot_id':boot,'uptime_ms':row[0],'state':state})
                last_state=state
            writer.writerow([boot,row[0],label,state,point['window_rms_g'],point['window_ready'],point['quality']])
    decided=counts['decided_samples']
    return {'file':Path(path).name, 'scope':'calibration_replay' if Path(path).name in profile.calibration_files else 'additional_recording_replay',
            **dict(counts),'decided_fraction':decided/counts['samples'],
            'agreement_among_decided':counts['matching_decided_samples']/decided if decided else None,
            'transitions':transitions,'trace_file':trace.name,'validated':False}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='action',required=True)
    train=sub.add_parser('fit')
    train.add_argument('--running',type=Path,nargs='+',required=True)
    train.add_argument('--stopped',type=Path,nargs='+',required=True)
    train.add_argument('--device',default='e072a1e79cd0')
    train.add_argument('--origin',choices=['real','simulation'],default='real')
    test=sub.add_parser('replay')
    test.add_argument('--profile',type=Path,required=True)
    test.add_argument('--csv',type=Path,nargs='+',required=True)
    for command in (train,test):
        command.add_argument('--installation',required=True)
        command.add_argument('--output',type=Path,default=ROOT/'recordings/prototype')
    args=parser.parse_args(argv)
    args.output.mkdir(parents=True,exist_ok=True)
    try:
        if args.action=='fit':
            profile, summaries=fit(args.running,args.stopped,args.device,args.installation,args.origin)
            paths=args.running+args.stopped
            profile_path=args.output/'prototype-profile.json'
            profile_path.write_text(json.dumps(profile.to_dict(),indent=2)+'\n')
        else:
            profile=read_profile(args.profile);summaries=[];paths=args.csv;profile_path=args.profile
        results=[replay(path,profile,args.installation,args.output) for path in paths]
        report={'schema':1,'validated':False,'note':'Calibration replay agreement is not independent accuracy. Unknown coverage is reported separately. available means not running, not empty/free.',
                'installation_id':profile.installation_id,'profile_file':profile_path.name,
                'thresholds_g':{'stop_below':profile.stop_below_g,'start_above':profile.start_above_g},
                'debounce_seconds':{'start':profile.start_seconds,'stop':profile.stop_seconds},
                'calibration':summaries,'replays':results}
        report_path=args.output/'replay-report.json'
        report_path.write_text(json.dumps(report,indent=2)+'\n')
        print('PROFILE:',profile_path)
        print('THRESHOLDS:',json.dumps(report['thresholds_g']))
        for result in results:
            print('REPLAY:',result['file'],'coverage=',round(result['decided_fraction'],3),'agreement_among_decided=',result['agreement_among_decided'])
        print('REPORT:',report_path)
        print('COMPLETE: offline only; no live accuracy claim, MQTT access or device changes.')
    except (ValueError,OSError) as exc:
        parser.error(str(exc))


if __name__=='__main__':
    main()
