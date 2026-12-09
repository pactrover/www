"""Read an optional pairing of a public USD estimate and its source time."""

import re
from datetime import datetime


def indicative_usd(row):
    indicative = row.get('indicativePrice')
    usd = indicative.get('usd') if isinstance(indicative, dict) else None
    if not isinstance(usd, dict):
        return None
    price, timestamp = usd.get('price'), usd.get('timestamp')
    if (not isinstance(price, str) or not re.fullmatch(r'(0|[1-9][0-9]*)(\.[0-9]+)?', price) or
            not isinstance(timestamp, str) or not re.fullmatch(
                r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?(Z|\+00:00)',
                timestamp)):
        return None
    try:
        datetime.strptime(timestamp[:19], '%Y-%m-%dT%H:%M:%S')
    except ValueError:
        return None
    return {'price': price, 'timestamp': timestamp}