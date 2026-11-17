"""Silent TTS adapter for testing/CI - generates silent WAV with estimated timings."""

from __future__ import annotations

import wave
from pathlib import Path
from typing import Any

from geofactory.timeline.models import WordTiming
from geofactory.timeline.word_timing import estimate_word_timings
from geofactory.tts.base import TTSEngine, TTSResult


class SilentTTSEngine(TTSEngine):
    """Silent TTS engine for testing/CI.
    
    Generates a valid silent WAV file with estimated word timings.
    No network or heavy dependencies required.
    """
    
    @property
    def name(self) -> str:
        return "silent-test"
    
    @property
    def available_voices(self) -> list[str]:
        return ["silent"]
    
    def synthesize(
        self,
        text: str,
        out_wav: Path,
        voice: str | None = None,
        **kwargs: Any,
    ) -> TTSResult:
        """Generate silent WAV with estimated word timings.
        
        Estimates ~2.5 words per second for duration calculation.
        """
        # Estimate word timings (uses ~2.5 words/sec as base rate)
        words = estimate_word_timings(text, 1.0)  # Get word count
        if words:
            # Scale to ~2.5 words per second
            words_per_sec = 2.5
            estimated_duration = len(words) / words_per_sec
            word_timings = estimate_word_timings(text, estimated_duration)
            duration_s = word_timings[-1].end_s if word_timings else 0.0
        else:
            word_timings = []
            duration_s = 0.5  # Minimum duration
        
        # Ensure output directory exists
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        
        # Generate silent WAV file (mono, 22050 Hz, 16-bit)
        sample_rate = 22050
        num_samples = int(duration_s * sample_rate)
        
        with wave.open(str(out_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)  # 16-bit
            wf.setframerate(sample_rate)
            # Write silent frames (zeros)
            wf.writeframes(b"\x00" * (num_samples * 2))
        
        return TTSResult(
            wav_path=out_wav,
            duration_s=duration_s,
            word_timings=word_timings,
            engine=self.name,
            voice=voice,
            licence_note="TEST ONLY - silent audio",
            timings_estimated=True,
        )
    
    def check_available(self) -> bool:
        return True


# Auto-register
from geofactory.tts.base import register_engine
register_engine("silent-test", SilentTTSEngine)
