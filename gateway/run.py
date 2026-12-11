"""Foreground API launcher: credentials stay in a private file or environment."""
import argparse
import os
from runtime_config import load_settings
from server import main


def run(argv=None):
    parser = argparse.ArgumentParser(description='Local read-only DormDry API; public deployment needs HTTPS.')
    parser.add_argument('--config', help='Private device_config.json; never copied into this repository')
    parser.add_argument('--username', help='Server MQTT account; prefer a subscribe-only account')
    parser.add_argument('--device', help='Physical sensor ID; logical machine remains dryer-1')
    parser.add_argument('--ca', help='Trusted CA in PEM or DER format; verification is always enabled')
    parser.add_argument('--experimental-profile', help='Opt-in installation-bound prototype profile JSON')
    parser.add_argument('--installation', help='Installation ID that must match the prototype profile')
    parser.add_argument('--port', type=int, help='Loopback HTTP port (default 8787)')
    parser.add_argument('--origin', help='Exact browser origin permitted by CORS')
    args = parser.parse_args(argv)
    env = dict(os.environ)
    for argument, variable in [('config', 'MQTT_CONFIG_FILE'), ('username', 'MQTT_USERNAME'),
                               ('device', 'MQTT_DEVICE_ID'), ('ca', 'MQTT_CA_FILE'),
                               ('port', 'PORT'), ('origin', 'DORMDRY_ALLOWED_ORIGIN'),
                               ('experimental_profile', 'DORMDRY_EXPERIMENTAL_PROFILE'),
                               ('installation', 'DORMDRY_INSTALLATION_ID')]:
        value = getattr(args, argument)
        if value is not None:
            env[variable] = str(value)
    try:
        settings = load_settings(env)
    except ValueError as exc:
        parser.error(str(exc))
    main(settings)


if __name__ == '__main__':
    run()
