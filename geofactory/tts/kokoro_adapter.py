"""Kokoro-82M TTS adapter with lazy imports.

UNVERIFIED against real kokoro - CI-only check.
Library API assumptions isolated in _get_kokoro_pipeline() for easy fix.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from geofactory.timeline.models import WordTiming
from geofactory.timeline.word_timing import estimate_word_timings
from geofactory.tts.base import TTSEngine, TTSResult


def _get_kokoro_pipeline():
    """Get Kokoro pipeline instance.
    
    UNVERIFIED: Assumes kokoro.KPipeline API. 
    If API changes, fix this function only.
    
    Returns:
        Pipeline object or raises RuntimeError if kokoro not installed.
    """
    try:
        import kokoro
    except ImportError as e:
        raise RuntimeError(
            "Kokoro not installed. Install with: pip install kokoro soundfile; apt install espeak-ng"
        ) from e
    
    # UNVERIFIED API ASSUMPTIONS - fix here if wrong:
    # Assumes kokoro.KPipeline(lang_code='a', repo_id='hexgrad/Kokoro-82M')
    # Returns object with __call__(text, voice) -> (audio, sample_rate, metadata)
    # metadata may contain word-level timings
    try:
        pipeline = kokoro.KPipeline(lang_code='a', repo_id='hexgrad/Kokoro-82M')
        return pipeline
    except Exception as e:
        raise RuntimeError(f"Failed to create Kokoro pipeline: {e}") from e


class KokoroTTSEngine(TTSEngine):
    """Kokoro-82M TTS engine adapter.
    
    UNVERIFIED against real kokoro - CI-only check.
    Licence: Apache-2.0 UNVERIFIED — check model card before publishing.
    """
    
    @property
    def name(self) -> str:
        return "kokoro"
    
    @property
    def available_voices(self) -> list[str]:
        # UNVERIFIED: common voice names from kokoro docs
        return [
            "af_heart", "af_bella", "af_nicole", "af_sarah",
            "am_adam", "am_michael", "bf_emma", "bf_isabella",
            "bm_george", "bm_lewis",
        ]
    
    def synthesize(
        self,
        text: str,
        out_wav: Path,
        voice: str | None = "af_heart",
        **kwargs: Any,
    ) -> TTSResult:
        """Synthesize text using Kokoro.
        
        Attempts to get word-level timings from pipeline output.
        Falls back to estimated timings if not available.
        """
        # Lazy import - only here, not at module level
        pipeline = _get_kokoro_pipeline()
        
        voice = voice or "af_heart"
        
        # UNVERIFIED: assumes pipeline(text, voice) returns (audio, sr, metadata)
        # metadata may have 'word_timings' or similar
        try:
            result = pipeline(text, voice=voice)
        except Exception as e:
            raise RuntimeError(f"Kokoro synthesis failed: {e}") from e
        
        # UNVERIFIED: parse result
        # Expected formats:
        # - (audio_array, sample_rate)
        # - (audio_array, sample_rate, metadata_dict)
        if isinstance(result, tuple) and len(result) >= 2:
            audio, sample_rate = result[0], result[1]
            metadata = result[2] if len(result) > 2 else {}
        else:
            raise RuntimeError(f"Unexpected Kokoro result format: {type(result)}")
        
        # Ensure output directory exists
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        
        # Write WAV file - try soundfile first, fallback to wave
        duration_s = len(audio) / sample_rate
        audio_written = False
        
        # Try soundfile (preferred)
        try:
            import soundfile as sf
            sf.write(str(out_wav), audio, sample_rate)
            audio_written = True
        except ImportError:
            pass
        
        # Fallback to wave module (no soundfile/numpy required if audio is list)
        if not audio_written:
            try:
                import wave
                # Convert audio to bytes
                if hasattr(audio, 'tolist'):
                    audio_list = audio.tolist()
                else:
                    audio_list = list(audio)
                
                # Convert to 16-bit PCM
                import struct
                frames = b''.join(struct.pack('<h', int(max(-32768, min(32767, x * 32767)))) for x in audio_list)
                
                with wave.open(str(out_wav), "wb") as wf:
                    wf.setnchannels(1 if isinstance(audio_list[0], float) else len(audio_list[0]) if audio_list else 1)
                    wf.setsampwidth(2)
                    wf.setframerate(sample_rate)
                    wf.writeframes(frames)
                audio_written = True
            except Exception:
                pass
        
        if not audio_written:
            raise RuntimeError("Failed to write WAV: neither soundfile nor wave module worked")
        
        # Try to extract word timings from metadata
        word_timings: list[WordTiming] | None = None
        timings_estimated = False
        
        if isinstance(metadata, dict) and "word_timings" in metadata:
            # UNVERIFIED: assumes metadata["word_timings"] is list of {"word", "start", "end"}
            try:
                word_timings = [
                    WordTiming(word=w["word"], start_s=w["start"], end_s=w["end"])
                    for w in metadata["word_timings"]
                ]
                # Validate total duration matches
                if word_timings and abs(word_timings[-1].end_s - duration_s) > 0.5:
                    # Mismatch - fall back to estimation
                    word_timings = None
            except Exception:
                word_timings = None
        
        # Fallback: estimate word timings
        if word_timings is None:
            word_timings = estimate_word_timings(text, duration_s)
            timings_estimated = True
        
        return TTSResult(
            wav_path=out_wav,
            duration_s=duration_s,
            word_timings=word_timings,
            engine=self.name,
            voice=voice,
            licence_note="Apache-2.0 UNVERIFIED — check model card before publishing",
            timings_estimated=timings_estimated,
        )
    
    def check_available(self) -> bool:
        try:
            _get_kokoro_pipeline()
            return True
        except RuntimeError:
            return False


# Auto-register
from geofactory.tts.base import register_engine
register_engine("kokoro", KokoroTTSEngine)
