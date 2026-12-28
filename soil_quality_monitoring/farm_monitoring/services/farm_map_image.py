import hashlib
import io
import logging
from pathlib import Path

import requests
from django.conf import settings
from PIL import Image

logger = logging.getLogger(__name__)

GOOGLE_STATIC_MAPS_URL = 'https://maps.googleapis.com/maps/api/staticmap'
CACHE_SUBDIR = 'farm_maps'


def _fingerprint() -> str:
    lat, lng = settings.FARM_MAP_CENTER
    width, height = settings.FARM_MAP_SIZE
    raw = (
        f'{lat}_{lng}_{settings.FARM_MAP_ZOOM}'
        f'_{settings.FARM_MAP_TYPE}_{width}x{height}@{settings.FARM_MAP_SCALE}'
        f'_rotated{settings.FARM_MAP_ROTATION}_crop{settings.FARM_MAP_CROP}'
    )
    return hashlib.md5(raw.encode()).hexdigest()[:16]


def _cache_path() -> Path:
    cache_dir = Path(settings.MEDIA_ROOT) / CACHE_SUBDIR
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir / f'{_fingerprint()}.png'


def _cache_url() -> str:
    return f'{settings.MEDIA_URL}{CACHE_SUBDIR}/{_fingerprint()}.png'


def _request(zoom):
    lat, lng = settings.FARM_MAP_CENTER
    width, height = settings.FARM_MAP_SIZE
    params = {
        'center': f'{lat},{lng}',
        'zoom': zoom,
        'size': '640x640' if settings.FARM_MAP_ROTATION else f'{width}x{height}',
        'scale': settings.FARM_MAP_SCALE,
        'maptype': settings.FARM_MAP_TYPE,
        'key': settings.GOOGLE_MAPS_API_KEY,
    }
    response = requests.get(GOOGLE_STATIC_MAPS_URL, params=params, timeout=10)
    response.raise_for_status()
    return Image.open(io.BytesIO(response.content)).convert('RGB')


def _download(target: Path) -> bool:
    if not settings.GOOGLE_MAPS_API_KEY:
        logger.warning('GOOGLE_MAPS_API_KEY is not set; farm map background unavailable.')
        return False

    zoom = settings.FARM_MAP_ZOOM
    try:
        if settings.FARM_MAP_ROTATION:
            image = rotated_frame(_request(zoom - 1), _request(zoom))
        else:
            image = _request(zoom)
    except requests.RequestException as exc:
        logger.error('Failed to download farm map: %s', exc)
        return False

    image.save(target)
    return True


def rotated_frame(wide, detailed):
    image = wide.resize((wide.width * 2, wide.height * 2), Image.LANCZOS)
    without_logo = detailed.crop((0, 0, detailed.width, detailed.height - 50))
    image.paste(without_logo, (detailed.width // 2, detailed.height // 2))
    image = image.rotate(settings.FARM_MAP_ROTATION, resample=Image.BICUBIC)

    width, height = settings.FARM_MAP_SIZE
    scale = settings.FARM_MAP_SCALE
    crop_width, crop_height = settings.FARM_MAP_CROP
    left = (image.width - crop_width * scale) // 2
    top = (image.height - crop_height * scale) // 2
    image = image.crop((left, top, left + crop_width * scale, top + crop_height * scale))
    return image.resize((width * scale, height * scale), Image.LANCZOS)


def get_farm_map_image_url() -> str | None:
    target = _cache_path()
    if target.exists():
        return _cache_url()
    if _download(target):
        return _cache_url()
    return None
