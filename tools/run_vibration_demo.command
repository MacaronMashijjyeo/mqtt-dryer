#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
python3 tools/vibration_monitor.py --demo --seconds 120 --port 0 --open
