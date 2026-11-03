"""Minimal Home Assistant client: REST for actions/images, websocket for triggers."""
import asyncio
import logging
from urllib.parse import urlparse

import aiohttp

log = logging.getLogger(__name__)

RECONNECT_DELAY = 10


class HomeAssistant:
    def __init__(self, session: aiohttp.ClientSession, url: str, token: str):
        self._session = session
        self._token = token
        self._api = f'{url}/api'
        ws = url.replace('http', 'ws', 1)
        # The Supervisor proxy serves the websocket at /core/websocket,
        # a direct connection at /api/websocket
        if urlparse(url).hostname == 'supervisor':
            self._ws_url = f'{ws}/websocket'
        else:
            self._ws_url = f'{ws}/api/websocket'
        self._headers = {'Authorization': f'Bearer {token}'}
        self._timeout = aiohttp.ClientTimeout(total=30)

    async def get_state(self, entity_id: str) -> str | None:
        async with self._session.get(f'{self._api}/states/{entity_id}',
                                     headers=self._headers, timeout=self._timeout) as resp:
            if resp.status == 404:
                return None
            resp.raise_for_status()
            return (await resp.json())['state']

    async def turn(self, entity_id: str, on: bool):
        service = 'turn_on' if on else 'turn_off'
        async with self._session.post(f'{self._api}/services/homeassistant/{service}',
                                      headers=self._headers, timeout=self._timeout,
                                      json={'entity_id': entity_id}) as resp:
            resp.raise_for_status()

    async def camera_image(self, entity_id: str) -> bytes:
        async with self._session.get(f'{self._api}/camera_proxy/{entity_id}',
                                     headers=self._headers, timeout=self._timeout) as resp:
            resp.raise_for_status()
            return await resp.read()

    async def watch_state(self, entity_id: str, to_state: str, on_trigger, on_connected):
        """Calls on_trigger() each time entity_id changes to to_state.

        Reconnects forever, so a Home Assistant restart is handled.
        on_connected() is awaited after every (re)connect.
        """
        while True:
            try:
                async with self._session.ws_connect(self._ws_url, heartbeat=30) as ws:
                    await ws.receive_json()  # auth_required
                    await ws.send_json({'type': 'auth', 'access_token': self._token})
                    msg = await ws.receive_json()
                    if msg.get('type') != 'auth_ok':
                        raise RuntimeError(f'Authentication failed: {msg}')

                    await ws.send_json({
                        'id': 1,
                        'type': 'subscribe_trigger',
                        'trigger': {'platform': 'state', 'entity_id': entity_id, 'to': to_state},
                    })
                    msg = await ws.receive_json()
                    if not msg.get('success'):
                        raise RuntimeError(f'Could not subscribe to {entity_id}: {msg}')

                    log.info('Connected to Home Assistant, watching %s', entity_id)
                    await on_connected()

                    async for msg in ws:
                        if msg.type != aiohttp.WSMsgType.TEXT:
                            break
                        if msg.json().get('type') == 'event':
                            on_trigger()
            except asyncio.CancelledError:
                raise
            except Exception as err:
                log.warning('Home Assistant connection error: %s', err)

            log.info('Lost connection to Home Assistant, reconnecting in %s s', RECONNECT_DELAY)
            await asyncio.sleep(RECONNECT_DELAY)


def describe_camera_error(err: Exception, entity_id: str) -> str:
    """A short, helpful explanation of why a camera image could not be fetched."""
    if isinstance(err, aiohttp.ClientResponseError):
        if err.status == 404:
            return f'{entity_id} was not found in Home Assistant - check the camera entity in the app configuration'
        if err.status == 503:
            return f'{entity_id} is turned off'
        return f'{entity_id} did not deliver an image (HTTP {err.status}) - the camera is probably asleep'
    if isinstance(err, (aiohttp.ClientConnectionError, asyncio.TimeoutError)):
        return 'No connection to Home Assistant'
    return f'{entity_id}: {err}'[:200]
