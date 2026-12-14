"""Bounded raster previews shared by the independent sandbox applications."""

import base64
import binascii
import hashlib
from io import BytesIO

from PIL import Image, UnidentifiedImageError


def present_identity_images(info, claims):
    """Build local raster previews only after OIDC validation, without fetching URLs."""
    portraits = []
    seen = {}

    def image_value(value, path):
        if not isinstance(value, str) or len(value) > 12_000_000:
            return '[Image preview unavailable: unsupported or oversized value]'
        encoded = value
        if value.startswith('data:'):
            header, separator, encoded = value.partition(',')
            if not separator or not header.lower().endswith(';base64'):
                return '[Image preview unavailable: expected base64 raster image]'
        try:
            raw = base64.b64decode(encoded + '=' * (-len(encoded) % 4), altchars=b'-_', validate=True)
            if not raw or len(raw) > 8_000_000:
                raise ValueError('Image size limit')
            digest = hashlib.sha256(raw).hexdigest()
            if digest in seen:
                return seen[digest]
            with Image.open(BytesIO(raw)) as image:
                mime = {'PNG': 'image/png', 'JPEG': 'image/jpeg',
                        'JPEG2000': 'image/jp2', 'WEBP': 'image/webp'}.get(image.format)
                if not mime or image.width * image.height > 16_000_000:
                    raise ValueError('Unsupported raster format or dimensions')
                image.verify()
                image_format, width, height = image.format, image.width, image.height
            converted = image_format == 'JPEG2000'
            preview = raw
            if converted:
                with Image.open(BytesIO(raw)) as image:
                    output = BytesIO()
                    image.convert('RGB').save(output, format='PNG')
                    preview = output.getvalue()
            portraits.append({'claim': path, 'format': image_format, 'mime': mime,
                              'width': width, 'height': height, 'bytes': len(raw),
                              'converted': converted,
                              'src': 'data:' + ('image/png' if converted else mime) + ';base64,'
                                     + base64.b64encode(preview).decode('ascii')})
            description = f'[Image: {image_format}, {width} × {height} pixels, {len(raw)} bytes]'
            seen[digest] = description
            return description
        except (ValueError, binascii.Error, OSError, UnidentifiedImageError, Image.DecompressionBombError):
            return '[Image preview unavailable: invalid or unsupported raster image]'

    def visit(value, path=''):
        if isinstance(value, dict):
            return {key: image_value(item, f'{path}.{key}'.lstrip('.'))
                    if key.lower() in {'portrait', 'picture'} else visit(item, f'{path}.{key}'.lstrip('.'))
                    for key, item in value.items()}
        if isinstance(value, list):
            return [visit(item, f'{path}[{index}]') for index, item in enumerate(value)]
        return value

    return visit(info), visit(claims), portraits
