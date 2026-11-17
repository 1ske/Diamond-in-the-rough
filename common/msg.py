"""Message envelope used on every MQTT topic.

JSON messages:
    {"t_sim": 12.35, "t_wall": 1731670000.12, "seq": 42, "src": "bridge", "data": {...}}
  t_sim   simulation time at which the data was measured (s); None if not tied to a measurement
  t_wall  wall-clock time when the message was created (Unix s), for latency measurements
  seq     per-topic counter of the sender, to spot dropped messages
  src     name of the sending service

Binary messages (camera images) carry the same envelope as a JSON header, then the raw blob:
    b"BIN1" | uint32 big-endian header length | header JSON (envelope, data = metadata) | blob
A browser can split this with a DataView and show the JPEG straight away.
"""
import json
import struct
import time

MAGIC = b"BIN1"


def envelope(data, src, seq, t_sim=None):
    return {"t_sim": t_sim, "t_wall": time.time(), "seq": seq, "src": src, "data": data}


def encode_json(env):
    return json.dumps(env, separators=(",", ":"))


def encode_binary(env, blob):
    header = json.dumps(env, separators=(",", ":")).encode()
    return MAGIC + struct.pack(">I", len(header)) + header + blob


def decode(payload):
    """-> (envelope dict, blob or None). Accepts both JSON and binary messages."""
    if isinstance(payload, str):
        return json.loads(payload), None
    if payload[:4] == MAGIC:
        (n,) = struct.unpack(">I", payload[4:8])
        return json.loads(payload[8:8 + n]), payload[8 + n:]
    return json.loads(payload), None
