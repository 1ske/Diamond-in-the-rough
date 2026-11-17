"""Thin wrapper around paho-mqtt: one connection per process, plus the message envelope.

    bus = Bus("perception").start()
    bus.subscribe("robot/camera/rgb", on_image)       # on_image(topic, envelope, blob)
    bus.publish("agent/tags", {"tags": [...]})
    bus.log("found tag 1")                            # -> log/perception -> CoppeliaSim's log

Callbacks run on paho's network thread: keep them short (store the data, the process's own
loop does the work). Trimmed from Logistics-Env-Robotics/common/bus.py.
"""
import logging
import os
import threading
from collections import defaultdict

import paho.mqtt.client as mqtt

from . import msg, topics

log = logging.getLogger(__name__)

MQTT_HOST = os.environ.get("MQTT_HOST", "localhost")
MQTT_PORT = int(os.environ.get("MQTT_PORT", "1883"))


class Bus:
    def __init__(self, name, host=MQTT_HOST, port=MQTT_PORT):
        self.name = name
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{name}-{os.getpid()}")
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message
        self.host, self.port = host, port
        self._subs = {}                          # topic filter -> callback
        self._seq = defaultdict(int)
        self.connected = threading.Event()

    def start(self, timeout=10.0):
        self.client.connect_async(self.host, self.port, keepalive=10)
        self.client.loop_start()
        if not self.connected.wait(timeout):
            raise ConnectionError(f"{self.name}: no MQTT broker at {self.host}:{self.port}")
        return self

    def stop(self):
        self.client.loop_stop()
        self.client.disconnect()

    def _on_connect(self, client, userdata, flags, reason, props):
        if reason.is_failure:
            log.error("%s: broker refused connection: %s", self.name, reason)
            return
        for topic in self._subs:                 # (re)subscribe after every (re)connect
            self.client.subscribe(topic)
        self.connected.set()

    def subscribe(self, topic, callback):
        """callback(topic, envelope, blob); blob is None for JSON messages."""
        self._subs[topic] = callback
        if self.connected.is_set():
            self.client.subscribe(topic)

    def _on_message(self, client, userdata, m):
        try:
            env, blob = msg.decode(m.payload)
        except Exception:
            log.warning("%s: undecodable message on %s", self.name, m.topic)
            return
        for pattern, cb in self._subs.items():
            if mqtt.topic_matches_sub(pattern, m.topic):
                try:
                    cb(m.topic, env, blob)
                except Exception:
                    log.exception("%s: handler for %s failed", self.name, m.topic)

    def publish(self, topic, data, t_sim=None, qos=0, retain=False):
        self._seq[topic] += 1
        env = msg.envelope(data, self.name, self._seq[topic], t_sim)
        self.client.publish(topic, msg.encode_json(env), qos=qos, retain=retain)
        return env

    def publish_binary(self, topic, meta, blob, t_sim=None):
        self._seq[topic] += 1
        env = msg.envelope(meta, self.name, self._seq[topic], t_sim)
        self.client.publish(topic, msg.encode_binary(env, blob))
        return env

    def log(self, text):
        """A human-readable line for the CoppeliaSim log (the bridge shows it) and the terminal."""
        print(f"[{self.name}] {text}", flush=True)
        self.publish(topics.LOG.format(self.name), {"text": text}, qos=1)
