"""The ears — speech-to-text behind a thin seam.

One job: give me audio, get back text. The backend is Deepgram; swapping
transcribers later means rewriting this file and nothing else.
"""

import io
import os
import wave

import requests


class VoiceError(Exception):
    """A voice-pipeline failure. The message is safe to show the user."""


class Ears:
    def __init__(self, config: dict):
        self._key = os.environ.get("DEEPGRAM_API_KEY")
        if not self._key:
            raise VoiceError("DEEPGRAM_API_KEY is not set — add it to the .env file.")
        stt = config["voice"]["stt"]
        self._model = stt["model"]
        self._language = stt["language"]
        self.sample_rate = config["voice"]["sample_rate"]

    def transcribe(self, pcm_audio: bytes) -> str:
        """Raw 16-bit mono PCM in, transcript text out."""
        wav = self._to_wav(pcm_audio)
        try:
            response = requests.post(
                "https://api.deepgram.com/v1/listen",
                params={
                    "model": self._model,
                    "language": self._language,
                    "smart_format": "true",
                },
                headers={
                    "Authorization": f"Token {self._key}",
                    "Content-Type": "audio/wav",
                },
                data=wav,
                timeout=30,
            )
            response.raise_for_status()
        except requests.RequestException as e:
            raise VoiceError(f"Transcription failed: {e}") from e
        try:
            data = response.json()
            return data["results"]["channels"][0]["alternatives"][0]["transcript"].strip()
        except (KeyError, IndexError, ValueError) as e:
            raise VoiceError("Transcription returned an unexpected response.") from e

    def _to_wav(self, pcm_audio: bytes) -> bytes:
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)  # 16-bit
            w.setframerate(self.sample_rate)
            w.writeframes(pcm_audio)
        return buffer.getvalue()
