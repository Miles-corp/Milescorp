#!/usr/bin/env python
"""MILES_API endurance qualification - monotonic scheduling."""

import argparse
import csv
import json
import math
import sys
import time
import urllib.request
import urllib.error

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parent.parent

DURATION = 86400
INTERVAL = 60

SERVER_URL = "http://127.0.0.1:8000"

HEADER = [
    "timestamp_utc",
    "elapsed_s",
    "measurement_n",
    "api_health_status",
    "api_health_latency",
    "esp32_status_code",
    "esp32_rssi",
    "esp32_uptime",
    "esp32_free_heap",
    "esp32_wifi_channel",
    "api_latency_ms",
    "reconnections",
    "missed_deadlines",
    "processing_time_ms",
]


def get_api_health(base_url=SERVER_URL):

    start = time.monotonic()

    try:
        with urllib.request.urlopen(
            base_url.rstrip("/") + "/api/v1/health",
            timeout=5
        ) as response:

            return (
                response.status,
                (time.monotonic() - start) * 1000
            )

    except urllib.error.HTTPError as exc:

        exc.close()

        return (
            exc.code,
            (time.monotonic() - start) * 1000
        )

    except (OSError, ValueError):
        return 0, None


def get_esp32_status(base_url):

    try:
        with urllib.request.urlopen(
            base_url.rstrip("/") + "/api/status",
            timeout=5
        ) as response:

            data = json.loads(response.read())

            if not isinstance(data, dict):
                return 0, None, None, None, None

            return (
                response.status,
                data.get("rssi"),
                data.get("uptime"),
                data.get("free_heap"),
                data.get("wifi_channel"),
            )

    except urllib.error.HTTPError as exc:
        exc.close()
        return exc.code, None, None, None, None

    except (OSError, ValueError):
        return 0, None, None, None, None


def run_campaign(
    duration,
    interval,
    csv_path,
    api_health,
    esp32_status,
    clock=time.monotonic,
    sleep=time.sleep,
    deadline_tolerance=0.1,
):

    if (
        not math.isfinite(duration)
        or not math.isfinite(interval)
        or duration < 0
        or interval <= 0
    ):
        raise ValueError("Invalid duration or interval")

    if (
        not math.isfinite(deadline_tolerance)
        or deadline_tolerance < 0
    ):
        raise ValueError("Invalid deadline tolerance")

    csv_path = Path(csv_path)
    csv_path.parent.mkdir(parents=True, exist_ok=True)

    planned = math.floor(duration / interval) + 1

    completed = 0
    missed_deadlines = 0
    reconnections = 0
    api_failures = 0
    esp32_failures = 0

    previous_online = None
    interrupted = False

    with csv_path.open(
        "x",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.writer(file)
        writer.writerow(HEADER)
        file.flush()

        start = clock()

        try:

            for index in range(planned):

                target = start + index * interval

                while clock() < target:

                    remaining = target - clock()

                    if remaining > 0:
                        sleep(min(remaining, 1.0))

                process_start = clock()

                delay = max(
                    0.0, process_start - target
                )

                if delay > deadline_tolerance:
                    missed_deadlines += 1

                timestamp = datetime.now(
                    timezone.utc
                ).isoformat()

                api_status, api_latency = api_health()

                (
                    esp_status,
                    esp_rssi,
                    esp_uptime,
                    esp_heap,
                    esp_channel
                ) = esp32_status()

                api_online = (
                    200 <= api_status < 300
                )

                esp_online = (
                    200 <= esp_status < 300
                )

                if not api_online:
                    api_failures += 1

                if not esp_online:
                    esp32_failures += 1

                if (
                    previous_online is False
                    and esp_online
                ):
                    reconnections += 1

                previous_online = esp_online

                processing_ms = (
                    clock() - process_start
                ) * 1000

                elapsed = process_start - start

                row = [
                    timestamp,
                    round(elapsed, 6),
                    index,
                    api_status,
                    api_latency,
                    esp_status,
                    esp_rssi,
                    esp_uptime,
                    esp_heap,
                    esp_channel,
                    api_latency,
                    reconnections,
                    missed_deadlines,
                    round(processing_ms, 3),
                ]

                assert len(row) == len(HEADER)

                writer.writerow(row)
                file.flush()

                completed += 1

                print(
                    f"Measurement {index} "
                    f"| elapsed={elapsed:.3f}s "
                    f"| delay={delay:.3f}s "
                    f"| API={api_status} "
                    f"| ESP32={esp_status}",
                    flush=True
                )

        except KeyboardInterrupt:
            interrupted = True

    return {
        "planned": planned,
        "completed": completed,
        "missed_deadlines": missed_deadlines,
        "reconnections": reconnections,
        "api_failures": api_failures,
        "esp32_failures": esp32_failures,
        "interrupted": interrupted,
        "csv_path": str(csv_path),
    }


def main():

    parser = argparse.ArgumentParser(
        description="MILES_API physical endurance"
    )

    parser.add_argument(
        "--duration",
        type=int,
        default=DURATION
    )

    parser.add_argument(
        "--interval",
        type=int,
        default=INTERVAL
    )

    parser.add_argument(
        "--server-url",
        default=SERVER_URL
    )

    parser.add_argument(
        "--esp32-url",
        required=True
    )

    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "reports" / "campaigns"
    )

    parser.add_argument(
        "--deadline-tolerance",
        type=float,
        default=0.1
    )

    args = parser.parse_args()

    if not args.esp32_url.strip():
        parser.error("Missing ESP32 URL")

    if args.duration < 0 or args.interval <= 0:
        parser.error("Invalid duration or interval")

    if (
        not math.isfinite(args.deadline_tolerance)
        or args.deadline_tolerance < 0
    ):
        parser.error("Invalid deadline tolerance")

    stamp = datetime.now(
        timezone.utc
    ).strftime("%Y%m%d_%H%M%S")

    campaign_dir = args.output_dir / (
        stamp + "_" + uuid4().hex[:8]
    )

    csv_path = campaign_dir / "endurance_physical.csv"

    result = run_campaign(
        duration=args.duration,
        interval=args.interval,
        csv_path=csv_path,
        api_health=lambda: get_api_health(
            args.server_url
        ),
        esp32_status=lambda: get_esp32_status(
            args.esp32_url
        ),
        deadline_tolerance=args.deadline_tolerance
    )

    print("\n=== ENDURANCE REPORT ===")

    for key, value in result.items():
        print(f"{key}: {value}")

    if result["interrupted"]:
        return 130

    if result["completed"] != result["planned"]:
        return 1

    if (
        result["api_failures"]
        or result["esp32_failures"]
        or result["missed_deadlines"]
    ):
        return 2

    return 0


if __name__ == "__main__":
    sys.exit(main())
