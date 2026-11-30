"""Legendas: leitura do SRT e tempos da voz dublada."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
try:  # utils precisa de numpy/soundfile, que o CI leve não instala
    from utils import SRTCue, dubbed_subtitle_cues, read_srt, wrap_subtitle  # noqa: E402
except ImportError as error:
    raise unittest.SkipTest(f"sem dependências de áudio: {error}")


class Subtitles(unittest.TestCase):
    def test_text_starting_with_number_is_not_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pt.srt"
            path.write_text("1\n00:00:01,000 --> 00:00:03,000\nClique\n2 vezes no botão\n\n"
                            "2\n00:00:04,000 --> 00:00:05,500\n3 passos simples\n", encoding="utf-8")
            cues = read_srt(path)
        self.assertEqual([c.text for c in cues], ["Clique 2 vezes no botão", "3 passos simples"])
        self.assertEqual([c.index for c in cues], [1, 2])

    def test_round_trip_with_crlf_and_bom(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pt.srt"
            text = "1\r\n00:00:00,500 --> 00:00:02,000\r\nOlá\r\n\r\n2\r\n00:00:02,500 --> 00:00:04,000\r\nTudo bem?\r\n"
            path.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))
            self.assertEqual([c.text for c in read_srt(path)], ["Olá", "Tudo bem?"])

    def test_subtitle_follows_pushed_voice(self):
        cues = [SRTCue(1, 0.0, 2.0, "Primeira fala bem longa em português"),
                SRTCue(2, 2.2, 4.0, "Segunda fala")]
        # A voz da 1ª durou 3 s, então a 2ª foi empurrada para 3,1 s.
        out = dubbed_subtitle_cues(cues, {1: 0.0, 2: 3.1}, {1: 3.0, 2: 1.5}, 10.0)
        self.assertAlmostEqual(out[1].start, 3.1)
        self.assertAlmostEqual(out[1].end, 4.6)
        self.assertLessEqual(out[0].end, out[1].start)   # nunca duas na tela

    def test_empty_cues_dropped_and_long_lines_wrapped(self):
        cues = [SRTCue(1, 0, 1, " "), SRTCue(2, 1, 5, "Agora vamos abrir as configurações do projeto e ajustar a resolução")]
        out = dubbed_subtitle_cues(cues, {}, {}, 0)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].index, 1)
        self.assertEqual(out[0].text.count("\n"), 1)
        self.assertEqual(wrap_subtitle("curta"), "curta")


if __name__ == "__main__":
    unittest.main()
