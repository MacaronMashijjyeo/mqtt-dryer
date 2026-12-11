"""Server-only configuration. Never import this module into the public web app."""
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import ssl
from urllib.parse import urlsplit
from typing import Optional


@dataclass(frozen=True)
class Settings:
    username: str = field(repr=False)
    password: str = field(repr=False)
    device_id: str = 'e072a1e79cd0'
    port: int = 8787
    allowed_origin: str = 'https://macaronmashijjyeo.github.io'
    ca_file: Optional[Path] = None
    experimental_profile: Optional[Path] = None
    installation_id: Optional[str] = None


def load_settings(environ=None):
    env = os.environ if environ is None else environ
    private = {}
    if env.get('MQTT_CONFIG_FILE'):
        try:
            path = Path(env['MQTT_CONFIG_FILE']).expanduser()
            if path.stat().st_size > 65536:
                raise ValueError()
            private = json.loads(path.read_text())
            if not isinstance(private, dict):
                raise ValueError()
        except (OSError, ValueError, UnicodeError):
            raise ValueError('Cannot read MQTT_CONFIG_FILE; check path, permissions and JSON object.') from None
    username = env.get('MQTT_USERNAME') or private.get('mqtt_username')
    password = env.get('MQTT_PASSWORD') or private.get('mqtt_password')
    if any(not isinstance(v, str) or not v.strip() or v.startswith('REPLACE_WITH_')
           for v in (username, password)):
        raise ValueError('Configure server-only MQTT_USERNAME and MQTT_PASSWORD or MQTT_CONFIG_FILE.')
    device = env.get('MQTT_DEVICE_ID', 'e072a1e79cd0')
    if not isinstance(device, str) or not re.fullmatch(r'[a-fA-F0-9]{12}', device):
        raise ValueError('MQTT_DEVICE_ID must be 12 hexadecimal characters.')
    try:
        port = int(env.get('PORT', '8787'))
        if not 0 <= port <= 65535:
            raise ValueError()
    except (ValueError, TypeError):
        raise ValueError('PORT must be between 0 and 65535.') from None
    origin = env.get('DORMDRY_ALLOWED_ORIGIN', 'https://macaronmashijjyeo.github.io')
    try:
        parts = urlsplit(origin)
        local_http = parts.scheme == 'http' and parts.hostname in ('127.0.0.1', 'localhost', '::1')
        if (not parts.hostname or not (parts.scheme == 'https' or local_http)
                or parts.username is not None or parts.password is not None
                or parts.path not in ('', '/') or parts.query or parts.fragment):
            raise ValueError()
        _ = parts.port
    except (ValueError, TypeError, AttributeError):
        raise ValueError('DORMDRY_ALLOWED_ORIGIN must be a plain HTTPS origin (HTTP only for loopback development).') from None
    ca = Path(env['MQTT_CA_FILE']).expanduser() if env.get('MQTT_CA_FILE') else None
    if ca is not None and not ca.is_file():
        raise ValueError('MQTT_CA_FILE must point to a readable CA certificate file.')
    prototype = Path(env['DORMDRY_EXPERIMENTAL_PROFILE']).expanduser() if env.get('DORMDRY_EXPERIMENTAL_PROFILE') else None
    installation = env.get('DORMDRY_INSTALLATION_ID') or None
    if prototype is not None:
        if not prototype.is_file() or not isinstance(installation, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', installation):
            raise ValueError('Prototype mode requires a profile file and explicit DORMDRY_INSTALLATION_ID.')
    elif installation is not None:
        raise ValueError('Installation ID requires an explicit prototype profile.')
    return Settings(username, password, device.lower(), port, origin.rstrip('/'), ca, prototype, installation)


def tls_context(settings):
    if settings.ca_file is None:
        context = ssl.create_default_context()
    else:
        data = settings.ca_file.read_bytes()
        # ssl's cadata expects PEM as text, DER as bytes.
        context = ssl.create_default_context(cadata=data.decode('ascii') if data.startswith(b'-----BEGIN') else data)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context
