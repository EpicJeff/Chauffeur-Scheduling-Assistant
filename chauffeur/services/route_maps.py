"""Metered static route images; failures intentionally leave the card's placeholder."""
import hashlib
import threading
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlencode

from services import maps, storage

_lock = threading.Lock()
_PNG = b'\x89PNG\r\n\x1a\n'


def image(event_id, leg_id, origin, destination):
    """Return PNG bytes or None. Call only after checking event visibility."""
    if not origin or not destination:
        return None
    key = hashlib.sha256(f'{event_id}|{leg_id or ""}|{origin}|{destination}|{datetime.now().astimezone().date()}'.encode()).hexdigest()
    path = Path(storage.DB_PATH).parent / 'cache' / 'route_maps' / (key + '.png')
    try:
        with _lock:
            if path.exists():
                return path.read_bytes()
            if maps.get_map_option('disable_mapbox', False):
                return None
            token = maps.get_mapbox_api_key()
            if not token:
                return None
            # Refuse before any geometry/geocode request can spend money.
            if not maps.check_usage_limits_and_spikes('static_image', check_only=True):
                return None
            route = maps.get_route_geometry(origin, destination)
            coords = ((route or {}).get('geometry') or {}).get('coordinates') or []
            if len(coords) < 2:
                return None
            start, end = coords[0], coords[-1]
            params = {'access_token': token, 'padding': 40}
            count = min(150, len(coords))
            while True:
                # Evenly sample the overview, preserving both endpoints.
                points = [coords[i * (len(coords) - 1) // (count - 1)] for i in range(count)]
                line = quote(maps._encode_polyline(points), safe='')
                overlay = (f'path-4+4264fb-0.8({line}),pin-s-a+4264fb({start[0]},{start[1]}),'
                           f'pin-s-b+e15b64({end[0]},{end[1]})')
                address = f'https://api.mapbox.com/styles/v1/mapbox/streets-v12/static/{overlay}/auto/640x320@2x'
                if len((address + '?' + urlencode(params)).encode('utf-8')) <= 7500:
                    break
                if count == 2:
                    return None
                count = max(2, count // 2)
            if not maps.check_usage_limits_and_spikes('static_image'):
                return None
            response = maps.requests.get(address, params=params, timeout=10)
            if response.status_code != 200 or not response.content.startswith(_PNG):
                return None
            path.parent.mkdir(parents=True, exist_ok=True)
            pending = path.with_suffix('.tmp')
            pending.write_bytes(response.content)
            pending.replace(path)
            return response.content
    except Exception:
        # Exceptions may contain the provider URL and key. Never log them.
        return None
