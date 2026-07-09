"""The mouth — text-to-speech behind a thin seam.

One job: give me text, play it aloud. The backend is ElevenLabs, streaming
PCM so playback starts before synthesis finishes. Because the brain streams
too, feed() can start speaking the first sentence while the rest of the reply
is still being written — that's what makes Morgana feel responsive.

Interruptible: stop() aborts playback immediately (used when the user starts
a new turn mid-reply).
"""

import os
import queue
import re
import threading

import requests
import sounddevice as sd

from .ears import VoiceError

_PCM_RATE = 22050  # matches output_format=pcm_22050
_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+|\n+")


class Mouth:
    def __init__(self, config: dict):
        self._key = os.environ.get("ELEVENLABS_API_KEY")
        if not self._key:
            raise VoiceError("ELEVENLABS_API_KEY is not set — add it to the .env file.")
        tts = config["voice"]["tts"]
        self._model = tts["model"]
        self._voice_id = tts.get("voice_id") or self._find_voice(tts["voice_name"])

        self._buffer = ""  # text awaiting a sentence boundary
        self._sentences: queue.Queue[str | None] = queue.Queue()
        self._stop = threading.Event()
        self._idle = threading.Event()
        self._idle.set()
        threading.Thread(target=self._worker, daemon=True).start()

    # ---- the seam: feed text in, hear it aloud ----

    def feed(self, delta: str) -> None:
        """Add streamed text; complete sentences start speaking immediately."""
        self._buffer += delta
        parts = _SENTENCE_END.split(self._buffer)
        for sentence in parts[:-1]:
            if sentence.strip():
                self._idle.clear()
                self._sentences.put(sentence.strip())
        self._buffer = parts[-1]

    def finish(self) -> None:
        """Speak whatever remains, then wait until playback is done."""
        if self._buffer.strip():
            self._idle.clear()
            self._sentences.put(self._buffer.strip())
        self._buffer = ""
        self._idle.wait()

    @property
    def speaking(self) -> bool:
        """True while sentences are queued or playing (wake mode uses this to
        avoid hearing itself)."""
        return not self._idle.is_set()

    def say_cached(self, text: str) -> None:
        """Speak a short fixed phrase, synthesized once and cached to disk —
        instant playback and zero quota after the first use. Used for the
        wake acknowledgment ('Yes, sir?')."""
        import hashlib

        from .config import PROJECT_ROOT

        cache = PROJECT_ROOT / "data" / "voice-samples" / (
            "ack-" + hashlib.sha1(f"{self._voice_id}:{text}".encode()).hexdigest()[:12] + ".pcm"
        )
        if not cache.exists():
            response = requests.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{self._voice_id}",
                params={"output_format": "pcm_22050"},
                headers={"xi-api-key": self._key, "Content-Type": "application/json"},
                json={"text": text, "model_id": self._model},
                timeout=30,
            )
            response.raise_for_status()
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_bytes(response.content)
        data = cache.read_bytes()
        with sd.RawOutputStream(samplerate=_PCM_RATE, channels=1, dtype="int16") as out:
            out.write(data[: len(data) - (len(data) % 2)])

    def stop(self) -> None:
        """Cut playback now — the user is interrupting."""
        self._stop.set()
        self._buffer = ""
        try:
            while True:
                self._sentences.get_nowait()
                self._sentences.task_done()
        except queue.Empty:
            pass
        self._idle.set()
        self._stop.clear()

    # ---- internals ----

    def _worker(self) -> None:
        while True:
            sentence = self._sentences.get()
            try:
                if sentence and not self._stop.is_set():
                    self._play(sentence)
            except VoiceError as e:
                print(f"\n[voice] {e}")
            finally:
                self._sentences.task_done()
                if self._sentences.empty():
                    self._idle.set()

    def _play(self, text: str) -> None:
        try:
            response = requests.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{self._voice_id}/stream",
                params={"output_format": "pcm_22050"},
                headers={"xi-api-key": self._key, "Content-Type": "application/json"},
                json={"text": text, "model_id": self._model},
                stream=True,
                timeout=30,
            )
            response.raise_for_status()
        except requests.RequestException as e:
            raise VoiceError(f"Speech synthesis failed: {e}") from e

        leftover = b""
        with sd.RawOutputStream(samplerate=_PCM_RATE, channels=1, dtype="int16") as out:
            for chunk in response.iter_content(chunk_size=4096):
                if self._stop.is_set():
                    response.close()
                    break
                data = leftover + chunk
                usable = len(data) - (len(data) % 2)  # int16 alignment
                out.write(data[:usable])
                leftover = data[usable:]

    def _find_voice(self, name: str) -> str:
        """Resolve a voice ID from its name via the user's ElevenLabs voice list."""
        try:
            response = requests.get(
                "https://api.elevenlabs.io/v2/voices",
                params={"search": name, "page_size": 10},
                headers={"xi-api-key": self._key},
                timeout=15,
            )
            response.raise_for_status()
            voices = response.json().get("voices", [])
        except requests.RequestException as e:
            raise VoiceError(f"Couldn't list ElevenLabs voices: {e}") from e
        for voice in voices:
            if name.lower() in voice.get("name", "").lower():
                return voice["voice_id"]
        raise VoiceError(
            f"No voice named '{name}' in your ElevenLabs account. Add it to My Voices "
            "in the ElevenLabs voice library, or set voice.tts.voice_id in config.yaml."
        )
