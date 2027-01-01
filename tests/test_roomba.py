"""Tests découverte/contrôle locale Roomba (sans robot réel)."""

from __future__ import annotations

import json
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from app.devices import roomba


class ModelMappingTest(unittest.TestCase):
    def test_sku_connus(self) -> None:
        self.assertEqual(roomba.model_from_sku("R675020"), "Roomba 675")
        self.assertEqual(roomba.model_from_sku("R980020"), "Roomba 980")
        self.assertEqual(roomba.model_from_sku("i7158"), "Roomba i7")
        self.assertEqual(roomba.model_from_sku("j7558"), "Roomba j7")
        self.assertEqual(roomba.model_from_sku("e5150"), "Roomba e5")
        self.assertEqual(roomba.model_from_sku("m6110"), "Braava m6")
        self.assertEqual(roomba.model_from_sku(""), "Roomba (modèle inconnu)")

    def test_protocoles(self) -> None:
        self.assertEqual(roomba.control_protocol("2", "mqtt"), "mqtt-tls")
        self.assertEqual(roomba.control_protocol("3", "mqtt"), "mqtt-tls")
        self.assertEqual(roomba.control_protocol("1", "http"), "http-v1")
        self.assertEqual(roomba.control_protocol("4", "matter"), "unsupported")
        self.assertEqual(roomba.control_protocol("4", "mqtt"), "unsupported")


class DiscoveryTest(unittest.TestCase):
    def test_parse_announcement(self) -> None:
        payload = json.dumps(
            {
                "ver": "3",
                "hostname": "Roomba-BLID123456",
                "robotname": "Nono",
                "ip": "192.168.1.42",
                "mac": "70:66:55:0A:DD:83",
                "sw": "3.5.62",
                "sku": "R675020",
                "nc": 0,
                "proto": "mqtt",
                "cap": {"ota": 1},
            }
        ).encode("utf-8")
        device = roomba.parse_announcement(payload, "192.168.1.42")
        self.assertIsNotNone(device)
        assert device is not None
        self.assertEqual(device["id"], "BLID123456")
        self.assertEqual(device["blid"], "BLID123456")
        self.assertEqual(device["name"], "Nono")
        self.assertEqual(device["model"], "Roomba 675")
        self.assertEqual(device["sku"], "R675020")
        self.assertEqual(device["ip"], "192.168.1.42")
        self.assertEqual(device["firmware"], "3.5.62")
        self.assertEqual(device["control"], "mqtt-tls")

    def test_ignore_echo_et_non_roomba(self) -> None:
        self.assertIsNone(roomba.parse_announcement(b"irobotmcs", "192.168.1.10"))
        self.assertIsNone(roomba.parse_announcement(b'{"hostname": "PC-1"}', "192.168.1.10"))
        self.assertIsNone(roomba.parse_announcement(b"not json", "192.168.1.10"))

    def test_decouverte_udp_avec_faux_robot(self) -> None:
        server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        server.bind(("127.0.0.1", 0))
        robot_port = server.getsockname()[1]
        response = json.dumps(
            {
                "ver": "2",
                "hostname": "Roomba-FAKEBLID42",
                "robotname": "Aspirateur test",
                "ip": "192.168.1.77",
                "sw": "2.4.6-3",
                "sku": "R960060",
                "proto": "mqtt",
            }
        ).encode("utf-8")
        stop = threading.Event()

        def responder() -> None:
            server.settimeout(0.2)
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
            devices = roomba.discover_roombas(
                timeout=1.0,
                targets=["127.0.0.1"],
                target_port=robot_port,
                bind_port=0,
                repeat_interval=0.2,
            )
        finally:
            stop.set()
            thread.join(timeout=2)
            server.close()
        self.assertEqual(len(devices), 1)
        device = devices[0]
        self.assertEqual(device["id"], "FAKEBLID42")
        self.assertEqual(device["model"], "Roomba 960")
        self.assertEqual(device["ip"], "192.168.1.77")

    def test_decouverte_survit_a_un_reset_udp_windows(self) -> None:
        response = json.dumps(
            {
                "ver": "2",
                "hostname": "Roomba-RESETBLID",
                "robotname": "Aspirateur reset",
                "ip": "192.168.1.78",
                "sku": "R960060",
                "proto": "mqtt",
            }
        ).encode("utf-8")

        class FakeSocket:
            def __init__(self) -> None:
                self.calls = 0
                self.closed = False

            def setsockopt(self, *args) -> None:
                pass

            def ioctl(self, *args) -> None:
                pass

            def settimeout(self, *args) -> None:
                pass

            def bind(self, *args) -> None:
                pass

            def sendto(self, *args) -> None:
                pass

            def recvfrom(self, *args):
                self.calls += 1
                if self.calls == 1:
                    raise ConnectionResetError(10054, "reset simule")
                if self.calls == 2:
                    return response, ("192.168.1.78", 5678)
                raise socket.timeout()

            def close(self) -> None:
                self.closed = True

        fake = FakeSocket()
        with mock.patch.object(roomba.socket, "socket", return_value=fake):
            devices = roomba.discover_roombas(
                timeout=0.35,
                targets=["192.168.1.255"],
                target_port=5678,
                bind_port=0,
                repeat_interval=5.0,
            )
        self.assertEqual(len(devices), 1)
        self.assertEqual(devices[0]["id"], "RESETBLID")
        self.assertTrue(fake.closed)


class MqttPacketTest(unittest.TestCase):
    def test_connect_packet(self) -> None:
        packet = roomba.mqtt_connect_packet("BLID1", "BLID1", "secret")
        self.assertEqual(packet[0] >> 4, 1)
        self.assertIn(b"MQTT", packet)
        self.assertIn(b"BLID1", packet)
        self.assertIn(b"secret", packet)

    def test_publish_packet_decode(self) -> None:
        packet = roomba.mqtt_publish_packet("cmd", '{"command":"dock"}')
        # Retire l'en-tête et la longueur variable pour décoder le corps.
        idx = 1
        while packet[idx] & 0x80:
            idx += 1
        body = packet[idx + 1 :]
        decoded = roomba.decode_publish(0, body)
        self.assertIsNotNone(decoded)
        assert decoded is not None
        topic, payload = decoded
        self.assertEqual(topic, "cmd")
        self.assertEqual(json.loads(payload), {"command": "dock"})

    def test_commande_inconnue_refusee(self) -> None:
        client = roomba.RoombaLocalClient("127.0.0.1", "BLID", "secret")
        with self.assertRaises(ValueError):
            client.command("self_destruct")


class CredentialsTest(unittest.TestCase):
    def test_save_load_sans_fuite(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "roomba.json"
            roomba.save_credentials("BLID42", "mot-de-passe-test", ip="192.168.1.42", path=path)
            stored = roomba.load_credentials("BLID42", path=path)
            self.assertIsNotNone(stored)
            assert stored is not None
            self.assertEqual(stored["ip"], "192.168.1.42")
            self.assertEqual(stored["password"], "mot-de-passe-test")
            # Le contenu n'est jamais sérialisé dans les réponses publiques ;
            # seul le fichier local contient le secret.
            self.assertIn("BLID42", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
