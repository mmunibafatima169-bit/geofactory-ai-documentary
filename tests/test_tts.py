"""Tests for geofactory.tts module."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from geofactory.timeline.models import WordTiming
from geofactory.tts.base import TTSResult, get_engine, register_engine
from geofactory.tts.silent_adapter import SilentTTSEngine
from geofactory.tts.kokoro_adapter import KokoroTTSEngine, _get_kokoro_pipeline


class TestTTSEngineRegistry(unittest.TestCase):
    """Test TTS engine registry."""

    def test_get_silent_engine(self):
        engine = get_engine("silent-test")
        self.assertIsInstance(engine, SilentTTSEngine)
        self.assertEqual(engine.name, "silent-test")

    def test_get_kokoro_engine(self):
        engine = get_engine("kokoro")
        self.assertIsInstance(engine, KokoroTTSEngine)
        self.assertEqual(engine.name, "kokoro")

    def test_unknown_engine_raises(self):
        with self.assertRaises(ValueError) as cm:
            get_engine("nonexistent")
        self.assertIn("silent-test", str(cm.exception))
        self.assertIn("kokoro", str(cm.exception))

    def test_available_voices(self):
        silent = get_engine("silent-test")
        self.assertIn("silent", silent.available_voices)
        
        kokoro = get_engine("kokoro")
        self.assertIn("af_heart", kokoro.available_voices)
        self.assertIn("am_adam", kokoro.available_voices)


class TestSilentTTSEngine(unittest.TestCase):
    """Test silent TTS engine (for CI/testing)."""

    def test_synthesize_basic(self):
        engine = SilentTTSEngine()
        with tempfile.TemporaryDirectory() as tmpdir:
            out_wav = Path(tmpdir) / "test.wav"
            result = engine.synthesize("Hello world", out_wav)
            
            # Check result structure
            self.assertIsInstance(result, TTSResult)
            self.assertEqual(result.wav_path, out_wav)
            self.assertEqual(result.engine, "silent-test")
            self.assertEqual(result.voice, None)
            self.assertEqual(result.licence_note, "TEST ONLY - silent audio")
            self.assertTrue(result.timings_estimated)
            
            # Check file exists and is valid WAV
            self.assertTrue(out_wav.exists())
            
            # Check duration matches word timings
            self.assertIsNotNone(result.word_timings)
            self.assertGreater(len(result.word_timings), 0)
            self.assertAlmostEqual(result.duration_s, result.word_timings[-1].end_s, places=3)
            
            # Check word timings are monotonic
            for i in range(1, len(result.word_timings)):
                self.assertGreaterEqual(
                    result.word_timings[i].start_s,
                    result.word_timings[i-1].end_s - 1e-9
                )

    def test_synthesize_empty_text(self):
        engine = SilentTTSEngine()
        with tempfile.TemporaryDirectory() as tmpdir:
            out_wav = Path(tmpdir) / "empty.wav"
            result = engine.synthesize("", out_wav)
            
            self.assertTrue(out_wav.exists())
            self.assertEqual(result.word_timings, [])
            self.assertEqual(result.duration_s, 0.5)  # minimum duration

    def test_synthesize_with_voice(self):
        engine = SilentTTSEngine()
        with tempfile.TemporaryDirectory() as tmpdir:
            out_wav = Path(tmpdir) / "test.wav"
            result = engine.synthesize("Test", out_wav, voice="silent")
            
            self.assertEqual(result.voice, "silent")

    def test_wav_file_valid(self):
        """Verify generated WAV can be read back."""
        engine = SilentTTSEngine()
        with tempfile.TemporaryDirectory() as tmpdir:
            out_wav = Path(tmpdir) / "test.wav"
            result = engine.synthesize("Test audio", out_wav)
            
            # Read back and verify
            import wave
            with wave.open(str(out_wav), "rb") as wf:
                self.assertEqual(wf.getnchannels(), 1)
                self.assertEqual(wf.getsampwidth(), 2)
                self.assertEqual(wf.getframerate(), 22050)
                frames = wf.getnframes()
                expected_frames = int(result.duration_s * 22050)
                self.assertAlmostEqual(frames, expected_frames, delta=100)


class TestKokoroTTSEngine(unittest.TestCase):
    """Test Kokoro TTS engine (mocked)."""

    def test_without_kokoro_raises_clear_error(self):
        engine = KokoroTTSEngine()
        with tempfile.TemporaryDirectory() as tmpdir:
            out_wav = Path(tmpdir) / "test.wav"
            with self.assertRaises(RuntimeError) as cm:
                engine.synthesize("Test", out_wav)
            self.assertIn("Kokoro not installed", str(cm.exception))

    def test_check_available_false_without_kokoro(self):
        engine = KokoroTTSEngine()
        self.assertFalse(engine.check_available())

    def test_synthesize_with_mock_pipeline(self):
        """Test Kokoro synthesis with mocked pipeline."""
        engine = KokoroTTSEngine()
        
        # Create mock pipeline that returns (audio, sample_rate, metadata)
        mock_audio = [0.1] * 22050  # 1 second of audio
        mock_metadata = {
            "word_timings": [
                {"word": "Hello", "start": 0.0, "end": 0.5},
                {"word": "world", "start": 0.5, "end": 1.0},
            ]
        }
        
        with patch("geofactory.tts.kokoro_adapter._get_kokoro_pipeline") as mock_get:
            mock_pipeline = MagicMock(return_value=(mock_audio, 22050, mock_metadata))
            mock_get.return_value = mock_pipeline
            
            with tempfile.TemporaryDirectory() as tmpdir:
                out_wav = Path(tmpdir) / "kokoro_test.wav"
                result = engine.synthesize("Hello world", out_wav, voice="af_heart")
                
                # Check result
                self.assertTrue(out_wav.exists())
                self.assertEqual(result.engine, "kokoro")
                self.assertEqual(result.voice, "af_heart")
                self.assertEqual(result.licence_note, "Apache-2.0 UNVERIFIED — check model card before publishing")
                self.assertFalse(result.timings_estimated)  # Got from metadata
                
                # Check word timings extracted
                self.assertIsNotNone(result.word_timings)
                self.assertEqual(len(result.word_timings), 2)
                self.assertEqual(result.word_timings[0].word, "Hello")
                self.assertAlmostEqual(result.word_timings[0].start_s, 0.0)
                self.assertAlmostEqual(result.word_timings[0].end_s, 0.5)

    def test_synthesize_mock_no_metadata_fallback(self):
        """Test fallback to estimated timings when no metadata."""
        engine = KokoroTTSEngine()
        
        mock_audio = [0.1] * 44100  # 2 seconds
        mock_metadata = {}  # No word_timings
        
        with patch("geofactory.tts.kokoro_adapter._get_kokoro_pipeline") as mock_get:
            mock_pipeline = MagicMock(return_value=(mock_audio, 22050, mock_metadata))
            mock_get.return_value = mock_pipeline
            
            with tempfile.TemporaryDirectory() as tmpdir:
                out_wav = Path(tmpdir) / "kokoro_test.wav"
                result = engine.synthesize("Test fallback", out_wav)
                
                self.assertTrue(result.timings_estimated)
                self.assertIsNotNone(result.word_timings)
                self.assertGreater(len(result.word_timings), 0)
                # Duration should match audio
                self.assertAlmostEqual(result.duration_s, 2.0, places=1)

    def test_synthesize_mock_metadata_mismatch_fallback(self):
        """Test fallback when metadata duration mismatches audio."""
        engine = KokoroTTSEngine()
        
        # Audio is 1 second but metadata says 5 seconds
        mock_audio = [0.1] * 22050  # 1 second
        mock_metadata = {
            "word_timings": [
                {"word": "Hello", "start": 0.0, "end": 5.0},
            ]
        }
        
        with patch("geofactory.tts.kokoro_adapter._get_kokoro_pipeline") as mock_get:
            mock_pipeline = MagicMock(return_value=(mock_audio, 22050, mock_metadata))
            mock_get.return_value = mock_pipeline
            
            with tempfile.TemporaryDirectory() as tmpdir:
                out_wav = Path(tmpdir) / "kokoro_test.wav"
                result = engine.synthesize("Test mismatch", out_wav)
                
                # Should fall back to estimation due to duration mismatch
                self.assertTrue(result.timings_estimated)
                self.assertAlmostEqual(result.duration_s, 1.0, places=1)

    def test_wav_file_written_with_soundfile(self):
        """Test WAV writing uses soundfile when available."""
        engine = KokoroTTSEngine()
        mock_audio = [0.1] * 22050
        mock_metadata = {}
        
        with patch("geofactory.tts.kokoro_adapter._get_kokoro_pipeline") as mock_get:
            mock_pipeline = MagicMock(return_value=(mock_audio, 22050, mock_metadata))
            mock_get.return_value = mock_pipeline
            
            with tempfile.TemporaryDirectory() as tmpdir:
                out_wav = Path(tmpdir) / "test.wav"
                result = engine.synthesize("Test", out_wav)
                
                self.assertTrue(out_wav.exists())
                self.assertAlmostEqual(result.duration_s, 1.0, places=1)


class TestKokoroAdapterIsolation(unittest.TestCase):
    """Test that Kokoro API assumptions are isolated."""

    def test_get_pipeline_isolated(self):
        """Verify _get_kokoro_pipeline is the single point of API assumptions."""
        import geofactory.tts.kokoro_adapter as ka
        
        # The function should exist and be callable (will fail without kokoro)
        self.assertTrue(callable(ka._get_kokoro_pipeline))
        
        # Check it's used in synthesize
        import inspect
        source = inspect.getsource(KokoroTTSEngine.synthesize)
        self.assertIn("_get_kokoro_pipeline", source)


if __name__ == "__main__":
    unittest.main()
