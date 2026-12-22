"""Testes sem simulador, sem IVAO e sem apertar tecla de verdade.

    py -m unittest discover -s tests
"""

import ctypes
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import audio
import ptt
import server
from whazzup import WhazzupFeed, distance_nm


def station(callsign, lat, lon, freq=118.7):
    return {"callsign": callsign, "atcSession": {"frequency": freq},
            "lastTrack": {"latitude": lat, "longitude": lon}}


class Whazzup(unittest.TestCase):
    def test_distancia_conhecida(self):
        # um grau de latitude tem 60 milhas nauticas
        self.assertAlmostEqual(distance_nm(0, 0, 1, 0), 60, delta=0.1)

    def test_estacao_malformada_nao_derruba_a_lista(self):
        atcs = [station("SBPA_TWR", -30, -51), {"callsign": "RUIM"}, station("X", "nan", 0), None]
        self.assertEqual([s["callsign"] for s in WhazzupFeed._parse({"clients": {"atcs": atcs}})], ["SBPA_TWR"])

    def test_ordena_por_distancia_e_respeita_raio_e_limite(self):
        feed = WhazzupFeed({"whazzup_radius_nm": 200, "whazzup_max_stations": 2})
        feed.raw = WhazzupFeed._parse({"clients": {"atcs": [
            station("LONGE", 40, 0), station("C", 3, 0), station("A", 1, 0), station("B", 2, 0)]}})
        self.assertEqual([s["callsign"] for s in feed.nearby(0, 0)], ["A", "B"])


class Squelch(unittest.TestCase):
    def test_abre_segura_na_pausa_e_fecha(self):
        det = audio.RxDetector({"squelch_open": 0.03, "squelch_close": 0.01, "squelch_hang_ms": 350})
        with mock.patch.object(audio.time, "monotonic") as agora:
            for t, nivel, esperado in ((0, 0.02, False), (1, 0.2, True), (1.2, 0, True), (1.6, 0.02, True), (1.7, 0, False)):
                agora.return_value = t
                det._measure(nivel)
                self.assertEqual(det.rx, esperado, "t=%s" % t)


class Ptt(unittest.TestCase):
    def setUp(self):
        self.key = ptt.PttKey("f13")
        self.send = mock.patch.object(self.key, "_send", return_value=True).start()
        self.addCleanup(mock.patch.stopall)
        self.hub = server.Hub(self.key, 700)
        self.a, self.b = object(), object()

    @unittest.skipUnless(ctypes.sizeof(ctypes.c_void_p) == 8, "so x64")
    def test_tamanho_da_struct_do_windows(self):
        self.assertEqual(ctypes.sizeof(ptt._INPUT), 40)

    def test_tecla_desconhecida(self):
        with self.assertRaises(ValueError):
            ptt.PttKey("naoexiste")

    def test_deadman_solta_sem_heartbeat(self):
        self.hub.ptt_down(self.a)
        self.hub.check_deadman()
        self.assertTrue(self.key.is_down)
        self.hub.last_beat = time.monotonic() - 1
        self.hub.check_deadman()
        self.assertFalse(self.key.is_down)

    def test_segundo_celular_nao_solta_o_ptt_do_primeiro(self):
        self.hub.ptt_down(self.a)
        self.hub.ptt_up(self.b)
        self.assertTrue(self.key.is_down)
        self.hub.disconnect(self.a)
        self.assertFalse(self.key.is_down)

    def test_release_recusado_tenta_de_novo(self):
        self.hub.ptt_down(self.a)
        self.send.return_value = False
        self.hub.ptt_up(self.a)
        self.assertTrue(self.key.is_down)
        self.send.return_value = True
        self.hub.check_stuck()
        self.assertFalse(self.key.is_down)


if __name__ == "__main__":
    unittest.main()
