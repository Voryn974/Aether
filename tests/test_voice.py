"""Speech tests use artificial PCM and synthetic recognizers. No hardware or external services."""

import io
import json
import os
import threading
import unittest
import wave
from array import array
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import MagicMock, patch

from aether import voice
from aether.voice import Converter, Utterance, VoiceError

LOUD = array("h", [-1500, 1500] * (voice.FRAME_BYTES // 4)).tobytes()
QUIET = bytes(voice.FRAME_BYTES)


class CaptureTests(unittest.TestCase):
    def test_mono_and_stereo_formats_can_split_across_reads(self):
        for kind, code, values, expected in (
            ("Int16", "h", [100, 300], 200),
            ("Int32", "i", [100 * 65536, 300 * 65536], 200),
            ("Float", "f", [0.25, 0.75], 16383),
            ("UInt8", "B", [130, 132], 768),
        ):
            with self.subTest(kind=kind):
                converter = Converter(48000, 2, kind)
                raw = array(code, values * 480).tobytes()
                pcm = b"".join(converter.convert(raw[i : i + 19]) for i in range(0, len(raw), 19))
                self.assertEqual(pcm, array("h", [expected] * 160).tobytes())
        straight = Converter(16000, 1, "Int16")
        self.assertEqual(straight.convert(LOUD[:5]) + straight.convert(LOUD[5:]), LOUD)
        rate = Converter(44100, 1, "Int16")
        self.assertEqual(len(rate.convert(bytes(44100 * 2))), voice.RATE * 2)

    def test_invalid_capture_format(self):
        for params in ((96001, 2, "Int16"), (48000, 6, "Float"), (16000, 1, "Other")):
            with self.subTest(params=params), self.assertRaises(VoiceError):
                Converter(*params)

    def test_silence_does_not_trigger_or_accumulate(self):
        mic = Utterance(True)
        for _ in range(100):
            self.assertFalse(mic.feed(LOUD + QUIET * 49))
            self.assertLessEqual(len(mic.audio), voice.FRAME_BYTES * 15)
        with self.assertRaisesRegex(VoiceError, "No speech"):
            mic.clip()

    def test_automatic_clip_finishes_on_pause_with_pre_roll(self):
        mic = Utterance(True)
        self.assertFalse(mic.feed(QUIET * 100 + LOUD * 15 + QUIET * 44))
        self.assertTrue(mic.feed(QUIET))
        self.assertTrue(mic.clip().startswith(QUIET * 10))
        self.assertIn(LOUD * 15, mic.clip())
        self.assertTrue(mic.clip().endswith(QUIET * 45))

    def test_manual_clip_keeps_internal_pauses_and_stops_at_limit(self):
        mic = Utterance(False)
        self.assertFalse(mic.feed(LOUD * 10 + QUIET * 60))
        self.assertTrue(mic.feed(LOUD * 1500))
        self.assertEqual(len(mic.clip()), voice.MAX_BYTES)


class WakeTests(unittest.TestCase):
    def test_only_a_leading_complete_phrase_and_question_match(self):
        phrase = voice.checked_phrase("wake", " Hey   Aether ")
        self.assertEqual(voice.question("Hey, AETHER! How are you?", phrase), "How are you?")
        self.assertEqual(voice.question("Hey, Aether!", phrase), "")
        self.assertEqual(voice.question("Hey, Aether…", phrase), "")
        self.assertEqual(voice.question("Can you say Hey Aether today?", phrase), "")
        self.assertEqual(voice.question("Hey Aetherium what time is it?", phrase), "")
        self.assertEqual(voice.question("Hey", phrase), "")
        self.assertEqual(voice.question("Is it sunny?", ""), "Is it sunny?")
        self.assertEqual(voice.question("ÉCOUTE, comment vas-tu ?", "Écoute"), "comment vas-tu ?")

    def test_invalid_modes_and_phrases(self):
        for args in (
            ("dictate", "hey"),
            ("chat", "hey"),
            ("wake", ""),
            ("wake", "one two three four five six seven"),
            ("wake", "a" * 49),
            ("wake", "!"),
            ("wake", None),
            ("always", ""),
        ):
            with self.subTest(args=args), self.assertRaises(VoiceError):
                voice.checked_phrase(*args)


@contextmanager
def responder(raw=b'{"text":"Clip ready."}', *, status=200, length=None):
    source = io.BytesIO(raw)
    reply = MagicMock()
    reply.status = status
    reply.__enter__.return_value = reply
    reply.read.side_effect = source.read
    reply.getheader.return_value = length
    with patch.object(voice.http.client, "HTTPConnection") as connect:
        connect.return_value.getresponse.return_value = reply
        yield connect


class RecognitionTests(unittest.TestCase):
    def test_only_expected_loopback_and_multipart_wave(self):
        with responder() as connect:
            self.assertEqual(voice.transcribe(LOUD, lambda: False), "Clip ready.")
        connect.assert_called_once_with("127.0.0.1", 8178, timeout=3)
        client = connect.return_value
        client.close.assert_called_once()
        method, path, body, headers = client.request.call_args.args
        self.assertEqual((method, path), ("POST", "/inference"))
        self.assertEqual(set(headers), {"Content-Type", "Accept", "Connection"})
        self.assertIn(b'name="response_format"\r\n\r\njson\r\n', body)
        self.assertIn(b'name="file"; filename="speech.wav"', body)
        with wave.open(io.BytesIO(body[body.index(b"RIFF") :]), "rb") as wav:
            self.assertEqual(
                (wav.getnchannels(), wav.getframerate(), wav.getsampwidth()), (1, 16000, 2)
            )
            self.assertEqual(wav.readframes(16000), LOUD.ljust(32000, b"\0"))

    def test_redirects_invalid_and_oversize_bodies_are_rejected(self):
        for raw, code, length in (
            (b"private reply", 307, None),
            (b"private reply", 400, None),
            (b"private reply", 200, None),
            (b'{"other":"private reply"}', 200, None),
            (b'{"text":"ok"}', 200, "120"),
            (b'{"text":"ok"}', 200, "66000"),
            (b"x" * 65537, 200, None),
            (json.dumps({"text": "X" * 4001}).encode(), 200, None),
            (b'{"text":"[noise]","error":"private reply"}', 200, None),
        ):
            with (
                self.subTest(code=code, length=length),
                responder(raw, status=code, length=length) as connect,
                self.assertRaises(VoiceError) as result,
            ):
                voice.transcribe(LOUD, lambda: False)
            self.assertNotIn("private reply", str(result.exception))
            connect.return_value.request.assert_called_once()

    def test_noise_or_blank_recognition_never_becomes_a_question(self):
        for noise in ("", "  ", "[BLANK_AUDIO]", "(quiet)", "..."):
            with self.subTest(noise=noise), responder(json.dumps({"text": noise}).encode()):
                self.assertEqual(voice.transcribe(LOUD, lambda: False), "")

    def test_invalid_clip_or_cancelled_request_never_connects(self):
        with responder() as connect:
            for clip in (None, b"", b"1", b"0" * (voice.MAX_BYTES + 2)):
                with self.assertRaises(VoiceError):
                    voice.transcribe(clip, lambda: False)
            with self.assertRaises(VoiceError):
                voice.transcribe(LOUD, lambda: True)
            connect.assert_not_called()

    def test_cancel_after_connect_skips_audio_upload(self):
        with responder() as connect, self.assertRaises(VoiceError):
            voice.transcribe(LOUD, lambda: connect.called)
        connect.return_value.request.assert_not_called()
        connect.return_value.close.assert_called_once()


class LoopbackTests(unittest.TestCase):
    def setUp(self):
        requests = self.requests = []
        held = self.held = threading.Event()
        release = self.release = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                requests.append((self.path, self.headers, body))
                if len(requests) == 2:
                    held.set()
                    release.wait(5)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"text":" Hello,   world.\\n"}')

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(server.shutdown)
        self.addCleanup(self.release.set)
        self.enterContext(patch.object(voice, "PORT", server.server_port))

    def test_json_response_then_cancel_blocked_socket(self):
        stop = threading.Event()
        with patch.dict(os.environ, {"http_proxy": "http://127.0.0.1:1", "no_proxy": ""}):
            self.assertEqual(voice.transcribe(LOUD, stop.is_set), "Hello, world.")
        path, headers, body = self.requests[0]
        self.assertEqual(path, "/inference")
        self.assertNotIn("Authorization", headers)
        self.assertNotIn("Cookie", headers)
        boundary = headers.get_boundary().encode()
        self.assertTrue(body.endswith(b"\r\n--" + boundary + b"--\r\n"))
        self.assertIn(b"Content-Type: audio/wav\r\n\r\nRIFF", body)
        stopped = threading.Event()

        def run():
            try:
                voice.transcribe(LOUD, stop.is_set)
            except VoiceError:
                stopped.set()

        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        self.assertTrue(self.held.wait(2))
        stop.set()
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertTrue(stopped.is_set())
        self.assertEqual(len(self.requests), 2)
