"""Tests de la mise en service automatique Roomba (sans réseau réel)."""

from __future__ import annotations

import io
import json
import socket
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from app.devices import roomba
from app.devices import roomba_setup as rs

# Faux secrets de test uniquement (jamais des secrets réels).
HOME_SSID = "Maison-2.4G"
HOME_PSK = "FakeWifiPass-123!"
STORED_LOCAL_PASSWORD = ":1:1700000000:StoredFakePass01"
FAKE_BLID = "SIMBLID42"


def _fast_config(**overrides: object) -> rs.OnboardingConfig:
    values: dict[str, object] = {
        "lan_timeout": 0.01,
        "setup_ap_wait_seconds": 0.0,
        "setup_discovery_timeout": 0.01,
        "home_rediscovery_timeout": 0.01,
        "home_rediscovery_poll_interval": 0.002,
        "home_restore_attempts": 2,
        "home_restore_retry_interval": 0.0,
        "verify_timeout": 0.1,
        "provisioning_pause": 0.0,
        "timezone_name": "Europe/Paris",
    }
    values.update(overrides)
    return rs.OnboardingConfig(**values)  # type: ignore[arg-type]


def _run_simulated(
    *,
    world: rs.SimulatedWorld | None = None,
    stored: dict[str, dict[str, str]] | None = None,
    config: rs.OnboardingConfig | None = None,
    home_ssid: str = HOME_SSID,
    home_psk: str = HOME_PSK,
    confirm: bool = True,
    event_sink: object = None,
) -> tuple[rs.OnboardingReport, rs.SimulatedSetup]:
    env = rs.build_simulated_setup(world, stored_credentials=stored)
    onboarding = rs.RoombaOnboarding(
        env.adapters,
        config or _fast_config(),
        event_sink=event_sink,  # type: ignore[arg-type]
        sleeper=lambda _seconds: None,
        simulated=True,
    )
    report = onboarding.run(home_ssid=home_ssid, home_psk=home_psk, confirm=confirm)
    return report, env


class ProtocolTest(unittest.TestCase):
    def test_trame_echange_mot_de_passe(self) -> None:
        password = ":1:1700000000:AbCdEfGhIjKlMnOp"
        packet = rs.build_auth_exchange_packet(password)
        self.assertEqual(packet[0], 0xF0)
        self.assertEqual(packet[1], len(rs.AUTH_MAGIC) + len(password))
        self.assertEqual(packet[1], 0x23)
        self.assertEqual(packet[2:7], b"\xef\xcc\x3b\x29\x00")
        self.assertEqual(packet[7:], password.encode("utf-8"))
        with self.assertRaises(ValueError):
            rs.build_auth_exchange_packet("")
        with self.assertRaises(ValueError):
            rs.build_auth_exchange_packet("x" * 130)

    def test_generation_mot_de_passe_roomba(self) -> None:
        first = rs.generate_roomba_password(1700000000)
        second = rs.generate_roomba_password(1700000000)
        self.assertRegex(first, r"^:1:1700000000:[A-Za-z0-9]{16}$")
        self.assertEqual(len(first), 30)
        self.assertNotEqual(first, second)

    def test_sequence_provision_ver2_texte(self) -> None:
        messages = rs.build_provision_messages(
            HOME_SSID,
            HOME_PSK,
            protocol_version="2",
            password_encoding="auto",
            timezone="Europe/Paris",
            utctime=1700000000,
            localtime_offset_minutes=60,
        )
        self.assertEqual(len(messages), 9)
        topics = [message.topic for message in messages]
        self.assertEqual(
            topics,
            ["wifictl", "wifictl", "wifictl", "delta", "wifictl", "wifictl", "wifictl", "wifictl", "wifictl"],
        )
        self.assertEqual(messages[0].state, {"wactivate": False})
        self.assertEqual(messages[1].state, {"utctime": 1700000000})
        self.assertEqual(messages[2].state, {"localtimeoffset": 60})
        self.assertEqual(messages[3].state, {"timezone": "Europe/Paris"})
        wlcfg = messages[4].state["wlcfg"]
        self.assertEqual(wlcfg["ssid"], HOME_SSID.encode("utf-8").hex())
        self.assertEqual(wlcfg["pass"], HOME_PSK)
        self.assertEqual(wlcfg["sec"], 7)
        self.assertEqual(messages[5].state, {"chkssid": True})
        self.assertEqual(messages[6].state, {"wactivate": True})
        self.assertEqual(messages[7].state, {"get": "netinfo"})
        self.assertEqual(messages[8].state, {"uap": False})
        self.assertNotIn(HOME_PSK, repr(messages))
        self.assertNotIn(HOME_PSK, str(messages))

    def test_sequence_provision_ver3_hex_et_surcharge(self) -> None:
        auto = rs.build_provision_messages(
            HOME_SSID,
            HOME_PSK,
            protocol_version="3",
            password_encoding="auto",
            timezone="",
            utctime=1,
            localtime_offset_minutes=0,
        )
        self.assertEqual(len(auto), 8)
        self.assertEqual(
            next(m for m in auto if "wlcfg" in m.state).state["wlcfg"]["pass"],
            HOME_PSK.encode("utf-8").hex(),
        )
        plain = rs.build_provision_messages(
            HOME_SSID,
            HOME_PSK,
            protocol_version="3",
            password_encoding="plain",
            timezone="",
            utctime=1,
            localtime_offset_minutes=0,
        )
        self.assertEqual(
            next(m for m in plain if "wlcfg" in m.state).state["wlcfg"]["pass"],
            HOME_PSK,
        )
        self.assertEqual(rs.wifi_password_encoding("2", "auto"), "plain")
        self.assertEqual(rs.wifi_password_encoding("3", "auto"), "hex")
        with self.assertRaises(ValueError):
            rs.wifi_password_encoding("3", "octal")

    def test_validation_wifi_et_ssid(self) -> None:
        self.assertEqual(rs.validate_home_wifi(HOME_SSID, HOME_PSK), (HOME_SSID, HOME_PSK))
        with self.assertRaises(rs.RoombaSetupError) as ctx:
            rs.validate_home_wifi("", HOME_PSK)
        self.assertEqual(ctx.exception.code, "wifi_ssid_missing")
        with self.assertRaises(rs.RoombaSetupError) as ctx:
            rs.validate_home_wifi("x" * 33, HOME_PSK)
        self.assertEqual(ctx.exception.code, "wifi_ssid_invalid")
        with self.assertRaises(rs.RoombaSetupError):
            rs.validate_home_wifi("Maison\n", HOME_PSK)
        with self.assertRaises(rs.RoombaSetupError) as ctx:
            rs.validate_home_wifi(HOME_SSID, "court")
        self.assertEqual(ctx.exception.code, "wifi_psk_invalid")
        with self.assertRaises(rs.RoombaSetupError):
            rs.validate_home_wifi(HOME_SSID, "é" * 9)
        raw_key = "a" * 64
        self.assertEqual(rs.validate_home_wifi(HOME_SSID, raw_key)[1], raw_key)

    def test_ssid_ap_configuration(self) -> None:
        self.assertTrue(rs.is_setup_ap_ssid("Roomba-3117440C10925780"))
        self.assertTrue(rs.is_setup_ap_ssid("iRobot-ABC123DEF"))
        self.assertFalse(rs.is_setup_ap_ssid("Maison-2.4G"))
        self.assertFalse(rs.is_setup_ap_ssid("Roomba-"))
        self.assertFalse(rs.is_setup_ap_ssid("Roomba-abc def"))
        self.assertFalse(rs.is_setup_ap_ssid("Roomba-ABCD\n"))

    def test_redaction(self) -> None:
        self.assertEqual(rs.redact("erreur " + HOME_PSK + " ici", [HOME_PSK]), "erreur *** ici")
        nested = rs._sanitize({"message": f"fuite {HOME_PSK}", "liste": [HOME_PSK]}, [HOME_PSK])
        self.assertNotIn(HOME_PSK, json.dumps(nested))


class ScannerHelpersTest(unittest.TestCase):
    def test_expand_subnet_targets(self) -> None:
        targets, truncated = rs.expand_subnet_targets(["192.168.1.0/30"])
        self.assertEqual(targets, ["192.168.1.1", "192.168.1.2"])
        self.assertFalse(truncated)
        single, _ = rs.expand_subnet_targets(["127.0.0.1/32"])
        self.assertEqual(single, ["127.0.0.1"])
        capped, truncated = rs.expand_subnet_targets(["192.168.1.0/24"], max_hosts=10)
        self.assertEqual(len(capped), 10)
        self.assertTrue(truncated)
        # Adresse sans masque traitée comme /24.
        auto, _ = rs.expand_subnet_targets(["192.168.5.10"])
        self.assertEqual(len(auto), 254)
        self.assertIn("192.168.5.1", auto)
        with self.assertRaises(ValueError):
            rs.normalize_subnet("   ")

    def test_broadcast_targets(self) -> None:
        targets = rs.broadcast_targets_for(["192.168.1.0/24", "10.0.0.5"], include_global=True)
        self.assertEqual(targets[0], "255.255.255.255")
        self.assertIn("192.168.1.255", targets)
        self.assertIn("10.0.0.255", targets)
        self.assertNotIn("192.168.1.255", rs.broadcast_targets_for(["192.168.1.0/32"], include_global=False))

    def test_parse_arp_et_oui(self) -> None:
        proc = (
            "IP address       HW type     Flags       HW address            Mask     Device\n"
            "192.168.1.42     0x1         0x2         50:14:79:aa:bb:cc     *        wlan0\n"
            "192.168.1.50     0x1         0x0         00:00:00:00:00:00     *        wlan0\n"
            "192.168.1.51     0x1         0x2         70:66:55:11:22:33     *        wlan0\n"
            "192.168.1.52     0x1         0x2         00:11:22:33:44:55     *        wlan0\n"
        )
        parsed = rs.parse_proc_net_arp(proc)
        self.assertEqual(parsed["192.168.1.42"], "50:14:79:AA:BB:CC")
        self.assertEqual(parsed["192.168.1.51"], "70:66:55:11:22:33")
        self.assertNotIn("192.168.1.50", parsed)
        self.assertEqual(parsed["192.168.1.52"], "00:11:22:33:44:55")
        self.assertFalse(rs.is_irobot_mac(parsed["192.168.1.52"]))

        windows = (
            "\nInterface: 192.168.1.20 --- 0x8\n"
            "  Internet Address      Physical Address      Type\n"
            "  192.168.1.42          50-14-79-aa-bb-cc     dynamique\n"
            "  192.168.1.60          70-66-55-01-02-03     dynamique\n"
            "  192.168.1.255         ff-ff-ff-ff-ff-ff     statique\n"
            "  224.0.0.22            01-00-5e-00-00-16     statique\n"
        )
        win = rs.parse_windows_arp(windows)
        self.assertEqual(win["192.168.1.42"], "50:14:79:AA:BB:CC")
        self.assertEqual(win["192.168.1.60"], "70:66:55:01:02:03")
        self.assertNotIn("192.168.1.255", win)
        self.assertNotIn("224.0.0.22", win)

        self.assertTrue(rs.is_irobot_mac("50:14:79:00:00:01"))
        self.assertTrue(rs.is_irobot_mac("70-66-55-aa-bb-cc"))
        self.assertFalse(rs.is_irobot_mac("00:11:22:33:44:55"))
        self.assertFalse(rs.is_irobot_mac(""))

    def test_probe_tcp_ports(self) -> None:
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        open_port = server.getsockname()[1]
        closed_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        closed_socket.bind(("127.0.0.1", 0))
        closed_port = closed_socket.getsockname()[1]
        closed_socket.close()
        try:
            result = rs.probe_tcp_ports(
                ["127.0.0.1"], [open_port, closed_port], timeout=0.3, max_workers=2
            )
            self.assertIn(open_port, result.get("127.0.0.1", []))
            self.assertNotIn(closed_port, result.get("127.0.0.1", []))
        finally:
            server.close()


class LoopbackScannerTest(unittest.TestCase):
    def test_scan_lan_boucle_locale(self) -> None:
        server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        server.bind(("127.0.0.1", 0))
        robot_port = server.getsockname()[1]
        response = json.dumps(
            {
                "ver": "3",
                "hostname": "Roomba-BOUCLE42",
                "robotname": "Roomba test",
                "ip": "127.0.0.1",
                "sw": "3.5.62",
                "sku": "j7558",
                "proto": "mqtt",
            }
        ).encode("utf-8")
        stop = threading.Event()

        def responder() -> None:
            server.settimeout(0.1)
            while not stop.is_set():
                try:
                    data, peer = server.recvfrom(2048)
                except socket.timeout:
                    continue
                except OSError:
                    break
                if data == roomba.DISCOVERY_PAYLOAD:
                    server.sendto(response, peer)

        thread = threading.Thread(target=responder, daemon=True)
        thread.start()
        try:
            scanner = rs.SocketLanScanner(
                subnets=["127.0.0.1/32"],
                discovery_port=robot_port,
                bind_port=0,
                probe_ports=(),
                include_global_broadcast=False,
                arp_reader=lambda: {"127.0.0.1": "50:14:79:aa:bb:cc"},
                repeat_interval=0.05,
            )
            report = scanner.scan(timeout=1.0)
        finally:
            stop.set()
            thread.join(timeout=2)
            server.close()
        self.assertEqual(len(report.devices), 1)
        device = report.devices[0]
        self.assertEqual(device["id"], "BOUCLE42")
        self.assertEqual(device["model"], "Roomba j7")
        self.assertEqual(report.targets_udp, 1)
        self.assertIn("127.0.0.1", report.arp_candidates)
        public = report.to_public_dict()
        self.assertEqual(public["devices"][0]["blid"], "BOUCLE42")


class SimulatedFlowTest(unittest.TestCase):
    def test_parcours_neuf_jusqu_a_done(self) -> None:
        sink_events: list[dict[str, object]] = []
        report, env = _run_simulated(event_sink=sink_events.append)
        self.assertEqual(report.state, rs.SetupState.DONE)
        self.assertTrue(report.ok)
        self.assertTrue(report.provisioned)
        self.assertFalse(report.dry_run)
        assert report.device is not None
        self.assertEqual(report.device["ip"], env.world.robot.home_ip)
        self.assertEqual(report.device["model"], "Roomba 960")
        self.assertEqual(env.world.current_network, HOME_SSID)
        self.assertEqual(env.world.wifi_enter_calls, 1)
        self.assertEqual(env.world.wifi_restore_calls, 1)
        self.assertEqual(env.world.exchange_calls, 1)
        self.assertEqual(env.world.provision_calls, 1)
        stored = env.store.load(FAKE_BLID)
        self.assertIsNotNone(stored)
        assert stored is not None
        self.assertEqual(stored["ip"], env.world.robot.home_ip)
        self.assertEqual(stored["password"], env.world.robot_password)
        self.assertRegex(stored["password"], r"^:1:\d+:[A-Za-z0-9]{16}$")
        self.assertEqual(len(env.world.provision_messages), 9)
        wlcfg = next(m for m in env.world.provision_messages if "wlcfg" in m.state).state["wlcfg"]
        self.assertEqual(wlcfg["ssid"], HOME_SSID.encode("utf-8").hex())
        # ver "3" + auto -> hex (voir documentation pour la surcharge plain).
        self.assertEqual(wlcfg["pass"], HOME_PSK.encode("utf-8").hex())
        states = [event["state"] for event in report.events if event["event"] == "state"]
        for expected in (
            "lan_scan",
            "needs_setup_mode",
            "enter_setup_ap",
            "setup_discovery",
            "compatibility",
            "provision_password",
            "provision_wifi",
            "restore_home",
            "home_rediscovery",
            "verify_local",
            "done",
        ):
            self.assertIn(expected, states)
        # Aucun secret dans le rapport, le JSON public ni les événements.
        serialized = json.dumps(report.to_public_dict(), ensure_ascii=False)
        for secret in (HOME_PSK, stored["password"]):
            self.assertNotIn(secret, serialized)
            self.assertNotIn(secret, json.dumps(sink_events, ensure_ascii=False))
        self.assertEqual(len(sink_events), len(report.events))

    def test_dry_run_ne_modifie_rien(self) -> None:
        report, env = _run_simulated(config=_fast_config(dry_run=True), confirm=False)
        self.assertEqual(report.state, rs.SetupState.DRY_RUN)
        self.assertFalse(report.ok)
        self.assertTrue(report.dry_run)
        self.assertEqual(report.next_step, "enter_setup_ap")
        self.assertIn("provision_wifi", report.planned_steps)
        self.assertEqual(env.world.wifi_enter_calls, 0)
        self.assertEqual(env.world.wifi_restore_calls, 0)
        self.assertEqual(env.world.exchange_calls, 0)
        self.assertEqual(env.world.provision_calls, 0)
        self.assertEqual(env.store.save_calls, 0)
        self.assertTrue(any(event["event"] == "would_execute" for event in report.events))
        self.assertEqual(env.world.current_network, HOME_SSID)

    def test_dry_run_ap_absent(self) -> None:
        world = rs.SimulatedWorld(home_ssid=HOME_SSID, setup_ap_visible=False)
        report, env = _run_simulated(world=world, config=_fast_config(dry_run=True), confirm=False)
        self.assertEqual(report.state, rs.SetupState.NEEDS_SETUP_MODE)
        self.assertEqual(report.reason_code, "setup_mode_required")
        self.assertIn("HOME+SPOT", report.action_required)
        self.assertEqual(env.world.wifi_enter_calls, 0)

    def test_confirmation_admin_obligatoire(self) -> None:
        report, env = _run_simulated(confirm=False)
        self.assertEqual(report.state, rs.SetupState.FAILED)
        self.assertEqual(report.reason_code, "confirmation_required")
        self.assertEqual(env.world.scanner_calls, 0)
        self.assertEqual(env.world.wifi_enter_calls, 0)
        self.assertEqual(env.store.save_calls, 0)

    def test_mode_configuration_requis(self) -> None:
        world = rs.SimulatedWorld(home_ssid=HOME_SSID, setup_ap_visible=False)
        report, env = _run_simulated(world=world)
        self.assertEqual(report.state, rs.SetupState.NEEDS_SETUP_MODE)
        self.assertFalse(report.ok)
        self.assertEqual(report.reason_code, "setup_mode_required")
        self.assertIn("HOME+SPOT", report.action_required)
        self.assertIn("DOCK+SPOT", report.action_required)
        self.assertEqual(env.world.wifi_enter_calls, 0)
        self.assertEqual(env.world.wifi_restore_calls, 0)
        self.assertEqual(env.world.exchange_calls, 0)

    def test_scan_wifi_indisponible(self) -> None:
        world = rs.SimulatedWorld(home_ssid=HOME_SSID, wifi_scan_error=True)
        report, env = _run_simulated(world=world)
        self.assertEqual(report.state, rs.SetupState.FAILED)
        self.assertEqual(report.reason_code, "wifi_scan_unavailable")
        self.assertEqual(env.world.wifi_enter_calls, 0)

    def test_modele_v4_matter_non_supporte_et_retour_maison(self) -> None:
        world = rs.SimulatedWorld(home_ssid=HOME_SSID)
        world.robot.version = "4"
        world.robot.proto = "matter"
        world.robot.sku = "j7558"
        report, env = _run_simulated(world=world)
        self.assertEqual(report.state, rs.SetupState.UNSUPPORTED)
        self.assertEqual(report.reason_code, "v4_matter_unsupported")
        self.assertFalse(report.ok)
        self.assertEqual(env.world.current_network, HOME_SSID)
        self.assertEqual(env.world.wifi_restore_calls, 1)
        self.assertEqual(env.world.exchange_calls, 0)
        self.assertEqual(env.world.provision_calls, 0)
        self.assertEqual(env.store.save_calls, 0)
        self.assertEqual(env.store.entries, {})

    def test_mot_de_passe_deja_defini_refuse_et_retour_maison(self) -> None:
        world = rs.SimulatedWorld(home_ssid=HOME_SSID)
        world.robot_password = ":1:1600000000:ExistingRobotPw1"
        report, env = _run_simulated(world=world)
        self.assertEqual(report.state, rs.SetupState.FAILED)
        self.assertEqual(report.reason_code, "password_refused")
        self.assertEqual(env.world.current_network, HOME_SSID)
        self.assertEqual(env.world.wifi_restore_calls, 1)
        self.assertEqual(env.world.exchange_calls, 1)
        self.assertEqual(env.world.provision_calls, 0)
        self.assertEqual(env.store.entries, {})

    def test_echec_envoi_wifi_restaure_le_reseau_maison(self) -> None:
        world = rs.SimulatedWorld(home_ssid=HOME_SSID, provision_failure=True)
        report, env = _run_simulated(world=world)
        self.assertEqual(report.state, rs.SetupState.FAILED)
        self.assertEqual(report.reason_code, "provision_failed")
        self.assertEqual(env.world.current_network, HOME_SSID)
        self.assertEqual(env.world.wifi_restore_calls, 1)
        stored = env.store.load(FAKE_BLID)
        self.assertIsNotNone(stored)
        assert stored is not None
        # Le mot de passe local a été accepté par la Roomba : il est conservé.
        self.assertEqual(stored["password"], world.robot_password)
        self.assertNotIn("ip", stored)

    def test_retour_maison_avec_reprise(self) -> None:
        world = rs.SimulatedWorld(home_ssid=HOME_SSID, restore_failures_remaining=1)
        report, env = _run_simulated(
            world=world, config=_fast_config(home_restore_attempts=2)
        )
        self.assertEqual(report.state, rs.SetupState.DONE)
        self.assertTrue(report.ok)
        self.assertEqual(env.world.wifi_restore_calls, 2)
        self.assertEqual(env.world.current_network, HOME_SSID)

    def test_retour_maison_impossible(self) -> None:
        world = rs.SimulatedWorld(home_ssid=HOME_SSID, fail_restore_always=True)
        report, env = _run_simulated(
            world=world, config=_fast_config(home_restore_attempts=2)
        )
        self.assertEqual(report.state, rs.SetupState.FAILED)
        self.assertEqual(report.reason_code, "home_network_not_restored")
        self.assertEqual(env.world.wifi_restore_calls, 2)
        self.assertIn(HOME_SSID, report.message)
        self.assertTrue(any(event["event"] == "home_restore_failed" for event in report.events))

    def test_roomba_ne_rejoint_pas_le_reseau_maison(self) -> None:
        world = rs.SimulatedWorld(home_ssid=HOME_SSID, wifi_join_succeeds=False)
        report, env = _run_simulated(
            world=world, config=_fast_config(home_rediscovery_timeout=0.01)
        )
        self.assertEqual(report.state, rs.SetupState.FAILED)
        self.assertEqual(report.reason_code, "robot_not_found_after_provisioning")
        self.assertEqual(env.world.current_network, HOME_SSID)
        self.assertEqual(env.world.wifi_restore_calls, 1)
        stored = env.store.load(FAKE_BLID)
        self.assertIsNotNone(stored)
        assert stored is not None
        self.assertEqual(stored["password"], world.robot_password)
        self.assertIn("2,4 GHz", report.action_required)

    def test_reutilisation_mot_de_passe_local_existant(self) -> None:
        world = rs.SimulatedWorld(home_ssid=HOME_SSID, robot_password=STORED_LOCAL_PASSWORD)
        stored = {FAKE_BLID: {"blid": FAKE_BLID, "password": STORED_LOCAL_PASSWORD}}
        report, env = _run_simulated(world=world, stored=stored)
        self.assertEqual(report.state, rs.SetupState.DONE)
        self.assertTrue(report.provisioned)
        self.assertEqual(env.world.exchange_calls, 0)
        self.assertEqual(env.world.provision_calls, 1)
        self.assertTrue(any(event["event"] == "local_password_reused" for event in report.events))
        after = env.store.load(FAKE_BLID)
        assert after is not None
        self.assertEqual(after["password"], STORED_LOCAL_PASSWORD)
        self.assertEqual(after["ip"], world.robot.home_ip)
        self.assertNotIn(STORED_LOCAL_PASSWORD, json.dumps(report.to_public_dict()))

    def test_roomba_deja_sur_le_lan_avec_identifiants(self) -> None:
        world = rs.SimulatedWorld(
            home_ssid=HOME_SSID, robot_on_home=True, robot_password=STORED_LOCAL_PASSWORD
        )
        stored = {
            FAKE_BLID: {
                "blid": FAKE_BLID,
                "password": STORED_LOCAL_PASSWORD,
                "ip": "192.168.1.99",
            }
        }
        report, env = _run_simulated(world=world, stored=stored, home_psk="")
        self.assertEqual(report.state, rs.SetupState.DONE)
        self.assertTrue(report.ok)
        self.assertFalse(report.provisioned)
        self.assertEqual(env.world.wifi_enter_calls, 0)
        self.assertEqual(env.world.wifi_restore_calls, 0)
        self.assertEqual(env.store.save_calls, 1)
        after = env.store.load(FAKE_BLID)
        assert after is not None
        self.assertEqual(after["ip"], world.robot.home_ip)

    def test_roomba_sur_le_lan_sans_identifiants(self) -> None:
        world = rs.SimulatedWorld(home_ssid=HOME_SSID, robot_on_home=True)
        report, env = _run_simulated(world=world)
        self.assertEqual(report.state, rs.SetupState.NEEDS_CREDENTIALS)
        self.assertEqual(report.reason_code, "local_password_missing")
        self.assertEqual(env.world.wifi_enter_calls, 0)
        self.assertEqual(env.world.provision_calls, 0)

    def test_roomba_sur_le_lan_echec_verification(self) -> None:
        world = rs.SimulatedWorld(
            home_ssid=HOME_SSID, robot_on_home=True, robot_password=":1:1600000000:OtherRobotPass1"
        )
        stored = {
            FAKE_BLID: {"blid": FAKE_BLID, "password": STORED_LOCAL_PASSWORD, "ip": "192.168.1.42"}
        }
        report, env = _run_simulated(world=world, stored=stored)
        self.assertEqual(report.state, rs.SetupState.FAILED)
        self.assertEqual(report.reason_code, "local_login_failed")
        self.assertEqual(env.world.wifi_enter_calls, 0)
        self.assertEqual(env.store.save_calls, 0)

    def test_roomba_sur_le_lan_dry_run(self) -> None:
        world = rs.SimulatedWorld(
            home_ssid=HOME_SSID, robot_on_home=True, robot_password=STORED_LOCAL_PASSWORD
        )
        stored = {
            FAKE_BLID: {
                "blid": FAKE_BLID,
                "password": STORED_LOCAL_PASSWORD,
                "ip": "192.168.1.42",
            }
        }
        report, env = _run_simulated(
            world=world, stored=stored, config=_fast_config(dry_run=True), confirm=False
        )
        self.assertEqual(report.state, rs.SetupState.DONE)
        self.assertTrue(report.ok)
        self.assertTrue(report.dry_run)
        self.assertEqual(env.store.save_calls, 0)

    def test_echec_bascule_ap_sans_restore(self) -> None:
        world = rs.SimulatedWorld(home_ssid=HOME_SSID, enter_failure=True)
        report, env = _run_simulated(world=world)
        self.assertEqual(report.state, rs.SetupState.FAILED)
        self.assertEqual(report.reason_code, "setup_ap_join_failed")
        self.assertEqual(env.world.wifi_restore_calls, 0)
        self.assertEqual(env.world.current_network, HOME_SSID)

    def test_exception_adaptateur_avec_secret_ne_fuit_pas(self) -> None:
        class LeakyTransport:
            def __init__(self, inner: rs.SimulatedSetupTransport) -> None:
                self.inner = inner

            def discover_setup_robot(self, **kwargs: object) -> object:
                return self.inner.discover_setup_robot(**kwargs)  # type: ignore[arg-type]

            def exchange_password(self, host: str, password: str) -> bool:
                return self.inner.exchange_password(host, password)

            def provision_wifi(
                self,
                host: str,
                blid: str,
                password: str,
                ssid: str,
                wifi_psk: str,
                **kwargs: object,
            ) -> None:
                raise RuntimeError(f"panne {wifi_psk} {password}")

            def verify_local(self, host: str, blid: str, password: str, **kwargs: object) -> dict[str, object]:
                return self.inner.verify_local(host, blid, password, **kwargs)  # type: ignore[arg-type]

        world = rs.SimulatedWorld(home_ssid=HOME_SSID)
        env = rs.build_simulated_setup(world)
        leaking = rs.RoombaAdapters(
            scanner=env.scanner,
            wifi=env.wifi,
            transport=LeakyTransport(env.transport),
            store=env.store,
        )
        onboarding = rs.RoombaOnboarding(
            leaking, _fast_config(), sleeper=lambda _seconds: None, simulated=True
        )
        report = onboarding.run(home_ssid=HOME_SSID, home_psk=HOME_PSK, confirm=True)
        self.assertEqual(report.state, rs.SetupState.FAILED)
        self.assertEqual(report.reason_code, "provision_failed")
        self.assertEqual(world.current_network, HOME_SSID)
        serialized = json.dumps(report.to_public_dict(), ensure_ascii=False)
        self.assertNotIn(HOME_PSK, serialized)
        self.assertNotIn(world.robot_password, serialized)


class ProductionAdaptersTest(unittest.TestCase):
    def test_companion_wifi_status_scan(self) -> None:
        calls: list[tuple[str, dict[str, object]]] = []

        def fake_call(command: str, **fields: object) -> dict[str, object]:
            calls.append((command, fields))
            if command == "status":
                return {
                    "ok": True,
                    "cmd": "status",
                    "status": {
                        "wifi": {
                            "state": "connected",
                            "ssid": HOME_SSID,
                            "ipv4": ["192.168.1.10/24"],
                            "device": "wlan0",
                            "type": "wifi",
                            "connection": "miles-wifi",
                        },
                        "ethernet": {"state": "disconnected"},
                    },
                }
            if command == "scan":
                return {
                    "ok": True,
                    "cmd": "scan",
                    "networks": [
                        {
                            "ssid": "Roomba-ABCD1234",
                            "signal": 70,
                            "security": "",
                            "in_use": False,
                            "key_mgmt": "wpa-psk",
                        },
                        {"ssid": "", "signal": 10},
                    ],
                }
            raise AssertionError(command)

        control = rs.CompanionWifiControl(call=fake_call)
        status = control.status()
        self.assertTrue(status.wifi_connected)
        self.assertEqual(status.wifi_ssid, HOME_SSID)
        self.assertEqual(status.wifi_ipv4, ("192.168.1.10/24",))
        self.assertFalse(status.ethernet_connected)
        networks = control.scan()
        self.assertEqual(len(networks), 1)
        self.assertEqual(networks[0].ssid, "Roomba-ABCD1234")
        self.assertEqual(networks[0].signal, 70)
        self.assertEqual([item[0] for item in calls], ["status", "scan"])

    def test_companion_wifi_erreurs_generiques(self) -> None:
        def leaky_call(command: str, **fields: object) -> dict[str, object]:
            raise RuntimeError("détail " + HOME_PSK)

        control = rs.CompanionWifiControl(call=leaky_call)
        with self.assertRaises(rs.RoombaSetupError) as ctx:
            control.status()
        self.assertEqual(ctx.exception.code, "wifi_helper_unavailable")
        self.assertNotIn(HOME_PSK, str(ctx.exception))

        refused = rs.CompanionWifiControl(call=lambda command, **fields: {"ok": False, "error": "x"})
        with self.assertRaises(rs.RoombaSetupError) as ctx:
            refused.scan()
        self.assertEqual(ctx.exception.code, "wifi_helper_refused")

    def test_bascule_ap_verbes_helper_et_ssid_strict(self) -> None:
        calls: list[tuple[str, dict[str, object]]] = []

        def fake_call(command: str, **fields: object) -> dict[str, object]:
            calls.append((command, dict(fields)))
            if command == "setup_ap_enter":
                return {
                    "ok": True,
                    "cmd": "setup_ap_enter",
                    "status": {
                        "wifi": {
                            "state": "connected",
                            "ssid": fields.get("ssid"),
                            "ipv4": ["192.168.10.20/24"],
                        },
                        "ethernet": {"state": "disconnected"},
                    },
                }
            if command == "setup_ap_leave":
                return {
                    "ok": True,
                    "cmd": "setup_ap_leave",
                    "status": {
                        "wifi": {
                            "state": "connected",
                            "ssid": HOME_SSID,
                            "ipv4": ["192.168.1.10/24"],
                        },
                        "ethernet": {"state": "disconnected"},
                    },
                }
            raise AssertionError(command)

        control = rs.CompanionWifiControl(call=fake_call)
        status = control.enter_setup_ap("Roomba-ABCD1234")
        self.assertTrue(status.wifi_connected)
        self.assertEqual(status.wifi_ssid, "Roomba-ABCD1234")
        status = control.restore_home(HOME_SSID)
        self.assertEqual(status.wifi_ssid, HOME_SSID)
        self.assertEqual(
            calls,
            [
                ("setup_ap_enter", {"ssid": "Roomba-ABCD1234"}),
                ("setup_ap_leave", {}),
            ],
        )
        self.assertNotIn(HOME_PSK, json.dumps(calls))
        with self.assertRaises(rs.RoombaSetupError) as ctx:
            control.enter_setup_ap("Maison")
        self.assertEqual(ctx.exception.code, "invalid_setup_ap")
        with self.assertRaises(rs.RoombaSetupError) as ctx:
            control.enter_setup_ap("Roomba-abc def")
        self.assertEqual(ctx.exception.code, "invalid_setup_ap")
        self.assertEqual(len(calls), 2)

    def test_bascule_ap_helper_refuse_ou_indisponible(self) -> None:
        refused = rs.CompanionWifiControl(
            call=lambda command, **fields: {"ok": False, "error": "opération impossible"}
        )
        with self.assertRaises(rs.RoombaSetupError) as ctx:
            refused.enter_setup_ap("Roomba-ABCD1234")
        self.assertEqual(ctx.exception.code, "wifi_helper_refused")
        with self.assertRaises(rs.RoombaSetupError) as ctx:
            refused.restore_home(HOME_SSID)
        self.assertEqual(ctx.exception.code, "wifi_helper_refused")

        def leaky_call(command: str, **fields: object) -> dict[str, object]:
            raise RuntimeError("détail " + HOME_PSK)

        unavailable = rs.CompanionWifiControl(call=leaky_call)
        with self.assertRaises(rs.RoombaSetupError) as ctx:
            unavailable.enter_setup_ap("Roomba-ABCD1234")
        self.assertEqual(ctx.exception.code, "wifi_helper_unavailable")
        self.assertNotIn(HOME_PSK, str(ctx.exception))

    def test_file_credential_store_via_roomba(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "roomba.json"
            store = rs.FileCredentialStore(path=path)
            self.assertIsNone(store.load("BLID1"))
            store.save("BLID1", STORED_LOCAL_PASSWORD, ip="")
            store.save("BLID1", STORED_LOCAL_PASSWORD, ip="192.168.1.42")
            loaded = store.load("BLID1")
            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertEqual(loaded["password"], STORED_LOCAL_PASSWORD)
            self.assertEqual(loaded["ip"], "192.168.1.42")
            self.assertTrue(path.exists())


class CliTest(unittest.TestCase):
    def test_cli_simulate_sans_fuite(self) -> None:
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = rs.main(["simulate", "--scenario", "fresh"])
        self.assertEqual(code, 0)
        output = buffer.getvalue()
        payload = json.loads(output)
        self.assertEqual(payload["state"], "done")
        self.assertTrue(payload["ok"])
        self.assertNotIn("MotDePasseWiFiSimule-123", output)
        self.assertNotIn("SimuLocalPass0001", output)

    def test_cli_simulate_scenarios(self) -> None:
        for scenario, expected in (
            ("needs_button", "needs_setup_mode"),
            ("already_on_lan", "done"),
            ("unsupported_v4", "unsupported"),
            ("wifi_join_failure", "failed"),
        ):
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                code = rs.main(["simulate", "--scenario", scenario])
            payload = json.loads(buffer.getvalue())
            self.assertEqual(payload["state"], expected, scenario)
            self.assertIn(code, (0, 1))

    def test_cli_provision_sans_confirmation(self) -> None:
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = rs.main(["provision", "--ssid", HOME_SSID])
        self.assertEqual(code, 2)
        payload = json.loads(buffer.getvalue())
        self.assertEqual(payload["reason_code"], "confirmation_required")


if __name__ == "__main__":
    unittest.main()
