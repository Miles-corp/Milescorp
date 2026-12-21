import csv
import sys
import tempfile

from pathlib import Path
from unittest.mock import patch, MagicMock

from scripts.test_endurance_physical import (
    HEADER,
    run_campaign,
    get_api_health,
    get_esp32_status,
)

results = []


def check(name, condition):
    results.append(bool(condition))
    print("PASS" if condition else "FAIL", "|", name)


def raises(error, function, **kwargs):

    try:
        function(**kwargs)
    except error:
        return True

    return False


class VirtualClock:

    def __init__(self):
        self.value = 100000.0

    def now(self):
        return self.value

    def sleep(self, duration):

        assert duration >= 0

        self.value += duration


with tempfile.TemporaryDirectory(
    prefix="miles_endurance_tests_"
) as temp:

    root = Path(temp)

    clock = VirtualClock()

    def api_ok():
        return 200, 2.5

    def esp_ok():
        return 200, -55, "00:01:00", 150000, 6

    def run(name, duration, interval, **extra):

        local_clock = VirtualClock()

        options = {
            "duration": duration,
            "interval": interval,
            "csv_path": root / name,
            "api_health": api_ok,
            "esp32_status": esp_ok,
            "clock": local_clock.now,
            "sleep": local_clock.sleep,
        }

        options.update(extra)

        result = run_campaign(**options)

        with (root / name).open(
            encoding="utf-8", newline=""
        ) as file:
            rows = list(csv.reader(file))

        return result, rows

    # Nominal 20-minute campaign

    with patch("builtins.print"):
        result, rows = run(
            "preliminary.csv", 1200, 60
        )

    check("E01 Expected 21 measurements",
          result["planned"] == 21)

    check("E02 Completed 21 measurements",
          result["completed"] == 21)

    check("E03 Header preserved",
          rows[0] == HEADER)

    check("E04 Fourteen columns",
          all(len(row) == 14 for row in rows))

    check("E05 Continuous numbering",
          [int(row[2]) for row in rows[1:]]
          == list(range(21)))

    check("E06 Initial measurement at zero",
          float(rows[1][1]) == 0)

    check("E07 Final measurement at 1200s",
          float(rows[-1][1]) == 1200)

    check("E08 Absolute scheduling",
          [float(row[1]) for row in rows[1:]]
          == [i*60 for i in range(21)])

    check("E09 No missed deadlines",
          result["missed_deadlines"] == 0)

    check("E10 No false reconnections",
          result["reconnections"] == 0)

    check("E11 No false failures",
          result["api_failures"] == 0
          and result["esp32_failures"] == 0)

    # Full 24-hour virtual campaign

    with patch("builtins.print"):
        full, rows = run(
            "full.csv", 86400, 60
        )

    check("E12 Full 24h measurement count",
          full["completed"] == 1441)

    check("E13 Full 24h final deadline",
          float(rows[-1][1]) == 86400)

    check("E14 Full 24h CSV structure",
          len(rows) == 1442
          and all(len(row) == 14 for row in rows))

    # Non-divisible duration

    with patch("builtins.print"):
        partial, rows = run(
            "partial.csv", 125, 60
        )

    check("E15 No extra deadline after duration",
          partial["completed"] == 3
          and float(rows[-1][1]) == 120)

    # Simulated connection loss and recovery

    sequence = iter([
        esp_ok(),
        (0, None, None, None, None),
        (0, None, None, None, None),
        esp_ok()
    ])

    with patch("builtins.print"):
        recovery, rows = run(
            "recovery.csv", 180, 60,
            esp32_status=lambda: next(sequence)
        )

    check("E16 ESP32 failures counted",
          recovery["esp32_failures"] == 2)

    check("E17 One reconnection detected",
          recovery["reconnections"] == 1)

    check("E18 Missing metrics stay empty",
          rows[2][6:10] == ["", "", "", ""])

    # Slow processing and late deadlines

    slow_clock = VirtualClock()

    def slow_api():
        slow_clock.sleep(2)
        return 200, 2000

    with patch("builtins.print"):
        slow, rows = run(
            "slow.csv", 3, 1,
            clock=slow_clock.now,
            sleep=slow_clock.sleep,
            api_health=slow_api
        )

    check("E19 Missed deadlines detected",
          slow["missed_deadlines"] == 3)

    check("E20 Processing time recorded",
          all(float(row[13]) == 2000
              for row in rows[1:]))

    # Interrupted campaign

    calls = [0]

    def interrupted_api():

        calls[0] += 1

        if calls[0] == 3:
            raise KeyboardInterrupt

        return api_ok()

    with patch("builtins.print"):
        stopped, rows = run(
            "interrupted.csv", 180, 60,
            api_health=interrupted_api
        )

    check("E21 Interruption recorded",
          stopped["interrupted"])

    check("E22 Completed rows preserved",
          stopped["completed"] == 2
          and len(rows) == 3)

    # Parameter validation

    options = {
        "duration": 60,
        "interval": 0,
        "csv_path": root / "invalid.csv",
        "api_health": api_ok,
        "esp32_status": esp_ok,
    }

    check("E23 Invalid interval rejected",
          raises(ValueError, run_campaign, **options))

    options["interval"] = 60
    options["duration"] = -1

    check("E24 Invalid duration rejected",
          raises(ValueError, run_campaign, **options))

    options["duration"] = 60
    options["csv_path"] = root / "preliminary.csv"

    check("E25 Existing results protected",
          raises(FileExistsError, run_campaign, **options))

    # Mocked HTTP

    response = MagicMock()
    response.status = 200
    response.read.return_value = b'{"rssi":-55,"wifi_channel":6}'
    response.__enter__.return_value = response

    with patch(
        "urllib.request.urlopen",
        return_value=response
    ):

        health = get_api_health()
        esp = get_esp32_status("http://127.0.0.1:1")

    check("E26 API HTTP success",
          health[0] == 200
          and health[1] >= 0)

    check("E27 ESP32 JSON decoding",
          esp[0] == 200
          and esp[1] == -55
          and esp[4] == 6)

    response.read.return_value = b'[]'

    with patch(
        "urllib.request.urlopen",
        return_value=response
    ):

        check("E28 Invalid JSON shape",
              get_esp32_status("http://127.0.0.1:1")[0] == 0)

    response.read.return_value = b'invalid json'

    with patch(
        "urllib.request.urlopen",
        return_value=response
    ):

        check("E29 Invalid JSON syntax",
              get_esp32_status("http://127.0.0.1:1")[0] == 0)

    with patch(
        "urllib.request.urlopen",
        side_effect=TimeoutError("Injected timeout")
    ):

        check("E30 HTTP timeout handled",
              get_api_health() == (0, None)
              and get_esp32_status("http://127.0.0.1:1")[0] == 0)

print("\n=== FINAL ENDURANCE REPORT ===")
print("TOTAL:", len(results))
print("PASS:", sum(results))
print("FAIL:", len(results)-sum(results))
print("CAMPAIGN COMPLETE")

sys.exit(
    0 if len(results) == 30 and all(results) else 1
)
