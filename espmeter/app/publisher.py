"""Publishes readings to Home Assistant through MQTT discovery."""
import json
import logging

import paho.mqtt.client as mqtt

from settings import Settings

log = logging.getLogger(__name__)


class Publisher:
    def __init__(self, s: Settings):
        self._s = s
        self.base = f'espmeter/{s.slug}'
        self.availability = f'{self.base}/availability'

        self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f'espmeter-{s.slug}')
        if s.mqtt_user:
            self._client.username_pw_set(s.mqtt_user, s.mqtt_password)
        self._client.will_set(self.availability, 'offline', qos=1, retain=True)
        self._client.reconnect_delay_set(min_delay=1, max_delay=60)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message

    def start(self):
        # connect_async + loop_start keeps retrying until the broker is reachable
        self._client.connect_async(self._s.mqtt_host, self._s.mqtt_port, 60)
        self._client.loop_start()

    def stop(self):
        self._client.publish(self.availability, 'offline', qos=1, retain=True)
        self._client.disconnect()
        self._client.loop_stop()

    def state(self, key: str, value):
        self._client.publish(f'{self.base}/{key}', value, qos=1, retain=True)

    # NOTE: paho callbacks run in paho's network thread. An uncaught exception
    # there kills the thread silently - always catch everything.

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        try:
            if reason_code.is_failure:
                log.error('MQTT connection refused: %s', reason_code)
                return
            log.info('Connected to MQTT broker %s', self._s.mqtt_host)
            client.subscribe('homeassistant/status')
            self._send_discovery()
            client.publish(self.availability, 'online', qos=1, retain=True)
        except Exception as err:
            log.exception('Error in MQTT on_connect: %s', err)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        log.warning('Disconnected from MQTT broker (%s), reconnecting', reason_code)

    def _on_message(self, client, userdata, msg):
        try:
            if msg.topic == 'homeassistant/status' and msg.payload == b'online':
                self._send_discovery()
                client.publish(self.availability, 'online', qos=1, retain=True)
        except Exception as err:
            log.exception('Error in MQTT on_message: %s', err)

    def _send_discovery(self):
        s = self._s
        device = {
            'identifiers': [f'espmeter_{s.slug}'],
            'name': s.meter_name,
            'manufacturer': 'ESPMeter',
            'model': 'OCR meter reader',
        }
        reading = {
            'unit_of_measurement': s.unit_of_measurement,
            'state_class': 'total_increasing',
        }
        if s.device_class:
            reading['device_class'] = s.device_class

        entities = [
            # (component, key, name, extra config). name None = use the device name.
            ('sensor', 'reading', None, reading),
            ('sensor', 'confidence', 'Confidence', {
                'unit_of_measurement': '%', 'state_class': 'measurement',
                'entity_category': 'diagnostic'}),
            ('sensor', 'raw', 'Raw value', {'entity_category': 'diagnostic'}),
            ('sensor', 'status', 'Status', {'entity_category': 'diagnostic'}),
            ('sensor', 'last_reading', 'Last reading', {
                'device_class': 'timestamp', 'entity_category': 'diagnostic'}),
            ('image', 'roi_image', 'Digits image', {'content_type': 'image/jpeg'}),
            ('image', 'camera_image', 'Camera image', {
                'content_type': 'image/jpeg', 'entity_category': 'diagnostic'}),
        ]

        for component, key, name, extra in entities:
            config = {
                'name': name,
                'unique_id': f'espmeter_{s.slug}_{key}',
                'availability_topic': self.availability,
                'device': device,
                **extra,
            }
            topic_key = 'image_topic' if component == 'image' else 'state_topic'
            config[topic_key] = f'{self.base}/{key}'
            self._client.publish(f'homeassistant/{component}/espmeter_{s.slug}/{key}/config',
                                 json.dumps(config), qos=1, retain=True)

        log.info('Published MQTT discovery for "%s"', s.meter_name)
