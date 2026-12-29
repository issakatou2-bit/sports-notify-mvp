"""football-data.org の一時的な故障で、その日の回を落とさない（12/28 の500）。通信なし。"""
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import notability_engine as ne
import requests


def answer(code):
    error = requests.exceptions.HTTPError(str(code))
    return Mock(status_code=code, headers={}, raise_for_status=Mock(side_effect=error if code >= 400 else None))


class Retry(unittest.TestCase):
    def ask(self, *answers):
        with patch.object(ne.requests, 'get', side_effect=answers) as get, patch.object(ne.time, 'sleep') as sleep:
            try:
                return ne._football_data_get('https://example.test', {}).status_code, get.call_count, sleep.call_count
            except Exception as exc:                        # noqa: BLE001
                return type(exc).__name__, get.call_count, sleep.call_count

    def test_a_short_outage_is_waited_out(self):
        self.assertEqual(self.ask(answer(500), answer(200)), (200, 2, 1))
        self.assertEqual(self.ask(answer(503), requests.exceptions.ReadTimeout(), answer(200)), (200, 3, 2))

    def test_a_long_outage_still_stops(self):
        self.assertEqual(self.ask(*[answer(500)]*3), ('HTTPError', 3, 2))
        self.assertEqual(self.ask(*[requests.exceptions.ConnectionError()]*3), ('ConnectionError', 3, 2))

    def test_a_refusal_is_not_repeated(self):
        for code in (400, 403, 404):
            self.assertEqual(self.ask(answer(code)), ('HTTPError', 1, 0))


if __name__ == '__main__':
    unittest.main(argv=[__file__])
