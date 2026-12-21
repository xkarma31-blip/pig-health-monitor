"""Render the Friday PigPulse security practice card at 800x1200.

Updated for the enhanced device-bound HMAC token system with revocation.
Saves to: ~/.hermes/cron/output/338018b9ac4a/practice_YYYY-MM-DD.png
"""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT = Path('/home/solrahk/.hermes/cron/output/338018b9ac4a/practice_2026-12-18.png')
OUT.parent.mkdir(parents=True, exist_ok=True)

img = Image.new('RGB', (800, 1200), '#07131f')
d = ImageDraw.Draw(img)
font_bold = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
font_regular = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'

def font(size: int, bold: bool = False):
    return ImageFont.truetype(font_bold if bold else font_regular, size)

def text(x: int, y: int, value: str, size: int, color: str = '#EAF5FF', bold: bool = False, spacing: int = 6):
    d.multiline_text((x, y), value, font=font(size, bold), fill=color, spacing=spacing)

def box(y: int, height: int, title: str, body: str, accent: str):
    d.rounded_rectangle((35, y, 765, y + height), radius=18, fill='#102536', outline=accent, width=3)
    d.rectangle((35, y, 45, y + height), fill=accent)
    text(65, y + 20, title, 26, accent, True)
    text(65, y + 65, body, 20, '#EAF5FF')

# Header
d.rectangle((0, 0, 800, 138), fill='#0A2234')
text(35, 24, 'PIGPULSE • FRIDAY SECURITY BUILD', 21, '#73E3FF', True)
text(35, 58, 'Device-bound HMAC acknowledgement tokens', 31, '#FFFFFF', True)
text(35, 104, 'HMAC-SHA-256 • 5-minute default TTL • ESP32 device binding', 17, '#B9D7EA')

box(165, 195, 'THE RISK',
    'A fever or cough alert can be acknowledged by a delayed or altered request.\n'
    'The action needs proof that it targets THIS alert, THIS operator, THIS device,\n'
    'and is still fresh — not a reusable bearer credential that could be replayed.',
    '#FF9D6C')

box(380, 260, 'THE DEFENSE',
    'Issue a compact HMAC-signed capability bound to alert_id + actor_id + device_id.\n'
    'It carries iat, exp, and a 24-byte random nonce. Verify signature with\n    hmac.compare_digest (blocks timing-leak), TTL, and request context;\n    consume the nonce once after the durable acknowledgement succeeds.',
    '#73E3FF')

box(660, 235, 'CODE HIGHLIGHTS',
    '• hmac.compare_digest blocks timing-leak comparisons\n'
    '• secrets.token_urlsafe(24) provides a high-entropy nonce\n'
    '• Canonical JSON (sorted, compact) prevents signature ambiguity\n'
    '• TTL hard cap: 900 seconds; IDs: URL-safe 3–128 chars\n'
    '• Device binding: each token is cryptographically bound to an ESP32 ID\n'
    '• Revocation list: compromised tokens can be explicitly revoked\n'
    '• No token or secret is written to an application log',
    '#A6F77B')

box(915, 185, 'REAL TEST RESULTS',
    '7 / 7 PASS  •  0.001 s\nValid issue/verify · tampering · expiry · wrong alert/operator\nrejection · replay protection · device binding · revocation',
    '#FFE36C')

text(48, 1135, 'Integration boundary: authorize before issue; persist nonce consumption\natomically with the PocketBase acknowledgement record.', 18, '#B9D7EA')

img.save(OUT)
print(OUT)
print(img.size)
