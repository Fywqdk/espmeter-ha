"""Ingress web UI for finding the region of interest (ROI).

All URLs are relative, because Home Assistant serves Ingress under a
random path prefix.
"""
import asyncio
import base64
import json
import logging
import os
from pathlib import Path

import aiohttp
from aiohttp import web

from ha import describe_camera_error

log = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / 'web'
# Inside Home Assistant only the Supervisor's Ingress proxy may connect
INGRESS_PROXY = '172.30.32.2'


def create_web_app(app, s, ha, reader, session: aiohttp.ClientSession) -> web.Application:
    routes = web.RouteTableDef()
    supervisor_token = os.environ.get('SUPERVISOR_TOKEN')

    @web.middleware
    async def only_ingress(request, handler):
        if supervisor_token and request.remote not in (INGRESS_PROXY, '127.0.0.1'):
            raise web.HTTPForbidden()
        return await handler(request)

    @routes.get('/')
    async def index(request):
        return web.FileResponse(STATIC_DIR / 'index.html')

    @routes.get('/api/state')
    async def state(request):
        return web.json_response({
            'meter_name': s.meter_name,
            'roi': list(s.roi),
            'contrast': s.contrast,
            'brightness': s.brightness,
            'confidence_threshold': s.confidence_threshold,
            'low_confidence_threshold': s.low_confidence_threshold,
            'digits': s.digits,
            'last_value': app.last_value,
            'last_value_time': app.last_value_time if app.last_value is not None else None,
            'has_image': app.last_image is not None,
            'missing_entities': app.missing_entities,
            'last_result': app.last_result,
        })

    @routes.get('/api/image')
    async def image(request):
        if app.last_image is None:
            raise web.HTTPNotFound(text='No image yet')
        return web.Response(body=app.last_image, content_type='image/jpeg',
                            headers={'Cache-Control': 'no-store'})

    @routes.post('/api/snapshot')
    async def snapshot(request):
        """Take a new picture now. Fails if the ESP32 is asleep."""
        try:
            app.last_image = await ha.camera_image(s.camera_entity)
        except Exception as err:
            log.warning('Snapshot from %s failed: %s', s.camera_entity, err)
            return web.json_response({'error': describe_camera_error(err, s.camera_entity)}, status=502)
        return web.json_response({'ok': True})

    @routes.post('/api/preview')
    async def preview(request):
        """Run OCR on the last image with the given (unsaved) settings."""
        if app.last_image is None:
            return web.json_response({'error': 'No image yet'}, status=404)
        try:
            roi, contrast, brightness = _parse(await request.json())
            reading = await asyncio.get_running_loop().run_in_executor(
                None, reader.read, app.last_image, roi, contrast, brightness)
        except ValueError as err:
            return web.json_response({'error': str(err)}, status=400)
        return web.json_response({
            'raw': reading.raw,
            'value': reading.value,
            'confidence': reading.confidence,
            'roi_image': base64.b64encode(reading.roi_jpeg).decode(),
        })

    @routes.post('/api/reset_last_value')
    async def reset_last_value(request):
        app.reset_last_value()
        return web.json_response({'ok': True})

    @routes.post('/api/save')
    async def save(request):
        try:
            roi, contrast, brightness = _parse(await request.json())
            await _save_options(session, supervisor_token, roi, contrast, brightness)
        except ValueError as err:
            return web.json_response({'error': str(err)}, status=400)
        except Exception as err:
            log.exception('Could not save options')
            return web.json_response({'error': f'Could not save ({_short(err)}). See the app log.'}, status=500)

        # Use the new values from the next reading on - no restart needed
        s.roi, s.contrast, s.brightness = roi, contrast, brightness
        log.info('Saved ROI %s, contrast %s, brightness %s', roi, contrast, brightness)
        return web.json_response({'ok': True})

    web_app = web.Application(middlewares=[only_ingress])
    web_app.add_routes(routes)
    return web_app


def _short(err: Exception) -> str:
    """A short error text for the UI - the full error goes to the log."""
    if isinstance(err, aiohttp.ClientResponseError):
        return f'HTTP {err.status}'
    if isinstance(err, (aiohttp.ClientConnectionError, asyncio.TimeoutError)):
        return 'no connection'
    return str(err)[:80] or type(err).__name__


def _parse(data: dict):
    try:
        x1, y1, x2, y2 = (int(v) for v in data['roi'])
        contrast = round(float(data['contrast']), 2)
        brightness = int(data['brightness'])
    except (KeyError, TypeError, ValueError):
        raise ValueError('Invalid ROI, contrast or brightness')
    # Accept rectangles drawn in any direction
    x1, x2 = sorted((x1, x2))
    y1, y2 = sorted((y1, y2))
    if min(x1, y1) < 0 or x2 - x1 < 5 or y2 - y1 < 5:
        raise ValueError('The ROI is too small')
    if not 0 <= contrast <= 5 or not -255 <= brightness <= 255:
        raise ValueError('Contrast must be 0-5 and brightness -255-255')
    return (x1, y1, x2, y2), contrast, brightness


async def _save_options(session, supervisor_token, roi, contrast, brightness):
    """Stores the values in the app options, so they survive a restart."""
    options_file = os.environ.get('OPTIONS_FILE', '/data/options.json')
    with open(options_file) as file:
        options = json.load(file)
    options['roi'] = dict(zip(('x1', 'y1', 'x2', 'y2'), roi))
    options['contrast'] = contrast
    options['brightness'] = brightness

    if supervisor_token:
        # The Supervisor validates and stores the options (needs hassio_api)
        async with session.post('http://supervisor/addons/self/options',
                                headers={'Authorization': f'Bearer {supervisor_token}'},
                                json={'options': options},
                                timeout=aiohttp.ClientTimeout(total=15)) as resp:
            if resp.status != 200:
                raise RuntimeError(f'Supervisor answered {resp.status}: {await resp.text()}')
    else:
        # Standalone docker: write the options file directly (must not be mounted read-only)
        with open(options_file, 'w') as file:
            json.dump(options, file, indent=2)
