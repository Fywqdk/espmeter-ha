"""ESPMeter - reads a utility meter from a Home Assistant camera with OCR.

Flow for every reading:
  ready entity turns "on"  ->  light on  ->  snapshot(s)  ->  OCR
  ->  publish to MQTT  ->  light off + sleep switch on
"""
import asyncio
import json
import logging
import math
import os
import signal
import time
from datetime import datetime, timezone
from pathlib import Path

import aiohttp
from aiohttp import web

from ha import HomeAssistant, describe_camera_error
from ocr import MeterReader, Reading
from publisher import Publisher
from settings import Settings, load_settings
from webui import create_web_app

log = logging.getLogger('espmeter')

# Largest increase over the last accepted value that is accepted with
# low_confidence_threshold instead of confidence_threshold.
LOW_CONFIDENCE_MAX_STEP = 1

class App:
    def __init__(self, s: Settings, ha: HomeAssistant, reader: MeterReader, pub: Publisher):
        self._s = s
        self._ha = ha
        self._reader = reader
        self._pub = pub

        self._busy = False
        self._tasks = set()
        self._last_cycle = time.monotonic()
        self._timeout_reported = False

        self._share = Path(s.share_dir)
        self._state_file = Path(s.data_dir) / 'state.json'
        # Last accepted value and when it was accepted (unix time)
        self.last_value, self.last_value_time = self._load_last_value()

        # Shown in the web UI
        self.last_image = self._load_last_image()
        self.last_result = None
        self.missing_entities = []

    # ---- Triggers ---------------------------------------------------------

    def trigger(self):
        """Called when the camera reports ready. Ignored if a reading is running."""
        if self._busy:
            log.info('Reading already in progress - ignoring trigger')
            return
        self._busy = True
        task = asyncio.get_running_loop().create_task(self.run_cycle())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def on_connected(self):
        """After (re)connecting to HA: if the camera is already waiting, read it now.

        This covers an HA restart while the ESP32 was awake.
        """
        await self._check_entities()
        try:
            if await self._ha.get_state(self._s.ready_entity) == 'on':
                log.info('%s is already on - taking a reading', self._s.ready_entity)
                self.trigger()
        except Exception as err:
            log.warning('Could not read state of %s: %s', self._s.ready_entity, err)

    async def _check_entities(self):
        """Warn about configured entities that do not exist in Home Assistant."""
        s = self._s
        missing = []
        for entity in (s.camera_entity, s.ready_entity, s.light_entity, s.sleep_entity):
            if not entity:
                continue
            try:
                if await self._ha.get_state(entity) is None:
                    missing.append(entity)
            except Exception as err:
                log.warning('Could not check %s: %s', entity, err)
        self.missing_entities = missing
        if missing:
            log.error('These entities do not exist in Home Assistant: %s - check the app configuration',
                      ', '.join(missing))
            self._pub.state('status', 'Entity not found: ' + ', '.join(missing))

    async def watchdog(self):
        while True:
            await asyncio.sleep(60)
            timeout = self._s.trigger_timeout * 60
            idle = time.monotonic() - self._last_cycle
            if timeout and not self._busy and not self._timeout_reported and idle > timeout:
                log.warning('No reading for %d minutes - check the camera and %s',
                            idle // 60, self._s.ready_entity)
                self._pub.state('status', 'No trigger received')
                self._timeout_reported = True

    # ---- One reading ------------------------------------------------------

    async def run_cycle(self):
        s = self._s
        try:
            log.info('Camera ready - starting reading')
            if s.light_entity:
                await self._ha.turn(s.light_entity, True)
                await asyncio.sleep(s.light_delay)

            # The first snapshots let the camera adjust exposure - use the last one
            jpeg = b''
            for i in range(s.snapshots):
                if i:
                    await asyncio.sleep(s.snapshot_interval)
                try:
                    jpeg = await self._ha.camera_image(s.camera_entity)
                except Exception as err:
                    raise RuntimeError(describe_camera_error(err, s.camera_entity)) from err
            log.debug('Got %d byte image from %s', len(jpeg), s.camera_entity)
            self._pub.state('camera_image', jpeg)

            # OCR is CPU heavy - keep it out of the event loop
            self.last_image = jpeg
            reading = await asyncio.get_running_loop().run_in_executor(
                None, self._reader.read, jpeg, s.roi, s.contrast, s.brightness)
            self._handle_reading(reading, jpeg)

        except Exception as err:
            log.exception('Reading failed: %s', err)
            self._pub.state('status', f'Error: {err}'[:250])
            self.last_result = {'raw': '', 'confidence': 0, 'status': f'Error: {err}',
                                'time': datetime.now(timezone.utc).isoformat()}

        finally:
            await self._send_to_sleep()
            self._last_cycle = time.monotonic()
            self._timeout_reported = False
            self._busy = False

    async def _send_to_sleep(self):
        # Always runs, also after errors - otherwise the ESP32 stays awake
        for entity, on in ((self._s.light_entity, False), (self._s.sleep_entity, True)):
            if not entity:
                continue
            try:
                await self._ha.turn(entity, on)
            except Exception as err:
                log.warning('Could not turn %s %s: %s', entity, 'on' if on else 'off', err)

    def _handle_reading(self, reading: Reading, jpeg: bytes):
        s = self._s
        self._pub.state('roi_image', reading.roi_jpeg)
        self._pub.state('raw', reading.raw)
        self._pub.state('confidence', reading.confidence)
        self._save_images(jpeg, reading.roi_jpeg)

        status = self._check(reading)
        self.last_result = {'raw': reading.raw, 'confidence': reading.confidence, 'status': status,
                            'time': datetime.now(timezone.utc).isoformat()}
        self._log_csv(reading, status)
        self._pub.state('status', status)
        log.info('Read %s (%s%%): %s', reading.raw or '-', reading.confidence, status)

        if status == 'OK':
            self.last_value, self.last_value_time = reading.value, time.time()
            self._save_last_value()
            self._pub.state('reading', reading.value)
            self._pub.state('last_reading', datetime.now(timezone.utc).isoformat())

    def _check(self, reading: Reading) -> str:
        """Returns 'OK' or the reason the reading is rejected.

        OCR errors are systematic - the same picture gives the same wrong
        digits - so a rejected value is never accepted just because it repeats.
        """
        s = self._s
        if reading.value is None:
            return 'Rejected: unreadable digit' if reading.raw else 'No digits found'
        # A missing or extra digit gives a value 10x too small or too large
        if s.digits and len(reading.raw) != s.digits:
            return f'Rejected: {len(reading.raw)} digits, expected {s.digits}'
        last = self.last_value
        if reading.confidence < s.confidence_threshold:
            # The narrow "1" of a seven-segment display gives low confidence even
            # when it is read right. A value equal to or 1 above the last accepted
            # one is accepted from the lower threshold - such a small step cannot
            # cause a visible error, while larger jumps still need full confidence.
            if not (s.low_confidence_threshold and last is not None
                    and reading.confidence >= s.low_confidence_threshold
                    and 0 <= reading.value - last <= LOW_CONFIDENCE_MAX_STEP):
                return 'Confidence too low'

        if last is None:
            return 'OK'
        # A total_increasing sensor that drops is seen as a meter reset by HA,
        # which shows up as a huge fake consumption in the energy dashboard.
        if reading.value < last:
            return f'Rejected: lower than last accepted value ({last})'
        if s.max_increase_per_hour:
            allowed = self.allowed_increase()
            if reading.value - last > allowed:
                return f'Rejected: increase of {reading.value - last} is more than the {allowed} allowed'
        return 'OK'

    def allowed_increase(self) -> int:
        """Largest believable increase since the last accepted value."""
        hours = max(0.0, time.time() - self.last_value_time) / 3600
        return math.ceil(self._s.max_increase_per_hour * hours)

    def reset_last_value(self):
        """Forget the last value, so the next good reading is accepted (e.g. new meter)."""
        log.warning('Last value %s reset from the web UI', self.last_value)
        self.last_value, self.last_value_time = None, time.time()
        self._save_last_value()
        self._pub.state('status', 'Last value reset - waiting for next reading')

    # ---- Files ------------------------------------------------------------

    def _load_last_value(self) -> tuple[int | None, float]:
        try:
            state = json.loads(self._state_file.read_text())
        except (FileNotFoundError, ValueError):
            return None, time.time()
        # Files from before 0.3.0 have no time - count from now
        return state.get('last_value'), state.get('last_value_time') or time.time()

    def _save_last_value(self):
        self._state_file.write_text(json.dumps({'last_value': self.last_value,
                                                'last_value_time': self.last_value_time}))

    def _load_last_image(self) -> bytes | None:
        try:
            return sorted((self._share / 'raw').glob('*.jpg'))[-1].read_bytes()
        except (IndexError, OSError):
            return None

    def _save_images(self, jpeg: bytes, roi_jpeg: bytes):
        if not self._s.keep_images:
            return
        try:
            name = datetime.now().strftime('%Y%m%d_%H%M%S') + '.jpg'
            for sub, data in (('raw', jpeg), ('roi', roi_jpeg)):
                folder = self._share / sub
                folder.mkdir(parents=True, exist_ok=True)
                (folder / name).write_bytes(data)
                for old in sorted(folder.glob('*.jpg'))[:-self._s.keep_images]:
                    old.unlink()
        except OSError as err:
            log.warning('Could not save images: %s', err)

    def _log_csv(self, reading: Reading, status: str):
        try:
            self._share.mkdir(parents=True, exist_ok=True)
            with open(self._share / 'readings.csv', 'a') as file:
                file.write(f'{datetime.now().isoformat(timespec="seconds")},'
                           f'{reading.raw},{reading.confidence},{status}\n')
        except OSError as err:
            log.warning('Could not write readings.csv: %s', err)


async def main():
    s = load_settings()
    logging.basicConfig(level=s.log_level.upper(),
                        format='%(asctime)s %(levelname)-7s %(name)s: %(message)s',
                        datefmt='%Y-%m-%d %H:%M:%S')

    if not s.ha_token:
        log.error('No Home Assistant token. Set HA_TOKEN when running outside Home Assistant.')
        return

    pub = Publisher(s)
    pub.start()

    log.info('Loading OCR engine: %s', s.ocr_engine)
    reader = await asyncio.to_thread(MeterReader, s)
    log.info('OCR engine ready')

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)

    async with aiohttp.ClientSession() as session:
        ha = HomeAssistant(session, s.ha_url, s.ha_token)
        app = App(s, ha, reader, pub)

        runner = web.AppRunner(create_web_app(app, s, ha, reader, session), access_log=None)
        await runner.setup()
        port = int(os.environ.get('INGRESS_PORT', 8099))
        await web.TCPSite(runner, '0.0.0.0', port).start()
        log.info('Web UI listening on port %d', port)

        tasks = [
            asyncio.create_task(ha.watch_state(s.ready_entity, 'on', app.trigger, app.on_connected)),
            asyncio.create_task(app.watchdog()),
        ]
        await stop.wait()
        log.info('Stopping')
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await runner.cleanup()

    pub.stop()


if __name__ == '__main__':
    asyncio.run(main())
