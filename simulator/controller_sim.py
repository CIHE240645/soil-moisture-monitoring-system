"""Simulated ESP32 controller for SoilWatch.

Stands in for the field hardware while sensors are being sourced (risk mitigation
in the ICT307 plan). It produces the same message the firmware will send:
    {device_id, sensor_id, raw_value, recorded_at, message_id}

Behaviour modelled:
  * each zone dries out gradually and is "watered" when it gets very dry
  * readings are taken every --interval seconds (15 min in the field)
  * if the server is unreachable, readings are buffered to disk and re-sent,
    oldest first, when the connection returns (edge buffering, NFR2)
  * --backfill N sends N hours of historical readings so charts have data

Examples:
  python simulator/controller_sim.py --backfill 24          # one day of history, then exit
  python simulator/controller_sim.py --interval 10          # live demo, a reading every 10 s
  python simulator/controller_sim.py --interval 10 --force-dry z3   # drive Zone 3 Dry for the demo
"""
import argparse
import json
import math
import random
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

DRY_RAW, WET_RAW = 3000, 1300


class Zone:
    def __init__(self, sensor_id: str, start_pct: float, dry_rate: float):
        self.sensor_id = sensor_id
        self.pct = start_pct          # true moisture index, %
        self.dry_rate = dry_rate      # % lost per hour

    def step(self, hours: float, when: datetime, force_dry: bool = False) -> int:
        # Faster drying in the afternoon (simple daily cycle).
        sun = 1 + 0.6 * max(0.0, math.sin((when.hour - 6) / 24 * 2 * math.pi))
        self.pct -= self.dry_rate * sun * hours * (6 if force_dry else 1)
        if self.pct < 30 and not force_dry:
            self.pct = random.uniform(78, 86)   # grower waters the zone
        self.pct = max(5.0, min(98.0, self.pct))
        raw = DRY_RAW - (self.pct / 100) * (DRY_RAW - WET_RAW)
        return int(round(raw + random.gauss(0, 12)))   # sensor noise


class Controller:
    def __init__(self, server: str, device_id: str, key: str, buffer_file: Path):
        self.url = server.rstrip("/") + "/api/readings"
        self.device_id, self.key = device_id, key
        self.buffer_file = buffer_file
        self.buffer = json.loads(buffer_file.read_text()) if buffer_file.exists() else []

    def _save(self):
        self.buffer_file.write_text(json.dumps(self.buffer))

    def publish(self, sensor_id: str, raw: int, when: datetime, offline: bool = False):
        self.buffer.append({
            "device_id": self.device_id, "sensor_id": sensor_id, "raw_value": raw,
            "recorded_at": when.strftime("%Y-%m-%dT%H:%M:%SZ"), "message_id": str(uuid.uuid4()),
        })
        self._save()
        if not offline:
            self.flush()

    def flush(self):
        """Send buffered messages oldest first; stop at the first network failure."""
        while self.buffer:
            msg = self.buffer[0]
            try:
                r = requests.post(self.url, json=msg, headers={"X-Device-Key": self.key}, timeout=5)
            except requests.RequestException as exc:
                print(f"  offline ({exc.__class__.__name__}); {len(self.buffer)} reading(s) buffered")
                return
            body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
            if r.status_code in (200, 201):
                tag = "dup " if body.get("duplicate") else "sent"
                alert = f"  -> {body['alerts_sent']} alert email(s)" if body.get("alerts_sent") else ""
                print(f"  {tag} {msg['sensor_id']} {msg['recorded_at']} raw={msg['raw_value']} "
                      f"=> {body.get('moisture_pct')}% {body.get('status')}{alert}")
            else:
                print(f"  rejected {msg['sensor_id']} ({r.status_code}): {body}")
            self.buffer.pop(0)   # accepted, duplicate or permanently rejected
            self._save()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--server", default="http://127.0.0.1:5000")
    p.add_argument("--device", default="ctrl-01")
    p.add_argument("--key", default="dev-key-ctrl-01")
    p.add_argument("--zones", default="z1,z2,z3")
    p.add_argument("--interval", type=float, default=900, help="seconds between readings (900 = 15 min)")
    p.add_argument("--backfill", type=float, default=0, help="hours of history to send, then exit")
    p.add_argument("--force-dry", default="", help="comma list of zones to dry quickly (demo)")
    p.add_argument("--offline-after", type=int, default=0,
                   help="simulate a network outage after N live readings for 3 cycles (demo)")
    p.add_argument("--seed", type=int, default=7)
    args = p.parse_args()

    random.seed(args.seed)
    zone_ids = args.zones.split(",")
    starts = [72, 58, 49]
    zones = [Zone(z, starts[i % 3], random.uniform(1.0, 1.8)) for i, z in enumerate(zone_ids)]
    forced = set(filter(None, args.force_dry.split(",")))
    ctrl = Controller(args.server, args.device, args.key, Path(f".buffer_{args.device}.json"))

    if args.backfill:
        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        start = now - timedelta(hours=args.backfill)
        t = start
        print(f"Backfilling {args.backfill} h of readings at 15-minute intervals...")
        while t <= now:
            for z in zones:
                ctrl.publish(z.sensor_id, z.step(0.25, t), t)
            t += timedelta(minutes=15)
        return

    print(f"Simulated controller {args.device} -> {ctrl.url} every {args.interval}s (Ctrl+C to stop)")
    count, outage_left = 0, 0
    while True:
        now = datetime.now(timezone.utc).replace(microsecond=0)
        if args.offline_after and count == args.offline_after:
            outage_left = 3
            print("  --- simulated network outage starts ---")
        offline = outage_left > 0
        for z in zones:
            ctrl.publish(z.sensor_id, z.step(0.25, now, force_dry=z.sensor_id in forced), now, offline=offline)
        if offline:
            outage_left -= 1
            print(f"  offline: {len(ctrl.buffer)} reading(s) held in buffer")
            if outage_left == 0:
                print("  --- connection restored, flushing buffer ---")
                ctrl.flush()
        count += 1
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
