"""Loads the app options.

Inside Home Assistant the Supervisor writes the options to /data/options.json.
Outside Home Assistant (plain docker) point OPTIONS_FILE at your own file.
"""
import json
import os
import re
from dataclasses import dataclass


@dataclass
class Settings:
    meter_name: str
    camera_entity: str
    ready_entity: str
    light_entity: str | None
    sleep_entity: str | None
    light_delay: int
    snapshots: int
    snapshot_interval: int
    roi: tuple[int, int, int, int]
    contrast: float
    brightness: int
    confidence_threshold: int
    low_confidence_threshold: int
    device_class: str | None
    unit_of_measurement: str
    digits: int
    ocr_engine: str
    max_increase_per_hour: float
    trigger_timeout: int
    keep_images: int
    log_level: str

    ha_url: str
    ha_token: str

    mqtt_host: str
    mqtt_port: int
    mqtt_user: str | None
    mqtt_password: str | None

    data_dir: str
    share_dir: str

    @property
    def slug(self) -> str:
        return re.sub(r'[^a-z0-9]+', '_', self.meter_name.lower()).strip('_') or 'meter'


def load_settings() -> Settings:
    with open(os.environ.get('OPTIONS_FILE', '/data/options.json')) as file:
        opt = json.load(file)

    roi = opt['roi']
    device_class = opt.get('device_class', 'energy')

    return Settings(
        meter_name=opt['meter_name'],
        camera_entity=opt['camera_entity'],
        ready_entity=opt['ready_entity'],
        light_entity=opt.get('light_entity') or None,
        sleep_entity=opt.get('sleep_entity') or None,
        light_delay=opt.get('light_delay', 10),
        snapshots=opt.get('snapshots', 2),
        snapshot_interval=opt.get('snapshot_interval', 5),
        roi=(roi['x1'], roi['y1'], roi['x2'], roi['y2']),
        contrast=opt.get('contrast', 1.0),
        brightness=opt.get('brightness', 0),
        confidence_threshold=opt.get('confidence_threshold', 85),
        low_confidence_threshold=opt.get('low_confidence_threshold', 50),
        device_class=None if device_class == 'none' else device_class,
        unit_of_measurement=opt.get('unit_of_measurement', 'kWh'),
        digits=opt.get('digits', 0),
        ocr_engine=opt.get('ocr_engine', 'easyocr'),
        max_increase_per_hour=opt.get('max_increase_per_hour', 0),
        trigger_timeout=opt.get('trigger_timeout', 30),
        keep_images=opt.get('keep_images', 10),
        log_level=opt.get('log_level', 'info'),

        # The Supervisor provides SUPERVISOR_TOKEN. Standalone: use a long-lived access token.
        ha_url=os.environ.get('HA_URL', 'http://supervisor/core').rstrip('/'),
        ha_token=os.environ.get('SUPERVISOR_TOKEN') or os.environ.get('HA_TOKEN', ''),

        # Options override what run.sh found through the Supervisor MQTT service
        mqtt_host=opt.get('mqtt_host') or os.environ.get('MQTT_HOST', 'core-mosquitto'),
        mqtt_port=int(opt.get('mqtt_port') or os.environ.get('MQTT_PORT', 1883)),
        mqtt_user=opt.get('mqtt_user') or os.environ.get('MQTT_USER') or None,
        mqtt_password=opt.get('mqtt_password') or os.environ.get('MQTT_PASSWORD') or None,

        data_dir=os.environ.get('DATA_DIR', '/data'),
        share_dir=os.environ.get('SHARE_DIR', '/share/espmeter'),
    )
