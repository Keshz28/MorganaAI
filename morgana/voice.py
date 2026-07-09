"""Push-to-talk voice interface — a wrapper around the same brain.

Hold the key, speak, release. The transcribed text goes into the exact same
Morgana.run_turn() that a typed message uses; the reply is printed AND spoken.
Nothing about the agent is duplicated here — this file is only ears + mouth
+ a key.

Interruption: pressing the key while Morgana is speaking cuts her off and
starts listening. Push-to-talk also means she never hears herself.
"""

import time

import keyboard
import sounddevice as sd

from .brain import Morgana
from .ears import Ears, VoiceError
from .mouth import Mouth
from .provider import ProviderError

_MIN_RECORD_SECONDS = 0.4  # ignore accidental taps


def run_voice(morgana: Morgana, config: dict, mouth: Mouth | None = None) -> None:
    name = config["assistant"]["name"]
    ptt_key = config["voice"]["ptt_key"]
    sample_rate = config["voice"]["sample_rate"]

    ears = Ears(config)
    mouth = mouth or Mouth(config)

    print(f"\n{name.upper()} voice online.")
    print(f"Hold [{ptt_key.upper()}] and speak; release to send. [ESC] to exit.\n")

    while True:
        # Wait for push-to-talk or exit. Polling keeps this interruptible.
        while not keyboard.is_pressed(ptt_key):
            if keyboard.is_pressed("esc"):
                mouth.stop()
                print(f"[{name.upper()}] Standing down. Goodbye, sir.")
                return
            time.sleep(0.02)

        # New turn begins: if Morgana is mid-sentence, she stops to listen.
        mouth.stop()

        # Capture while the key is held.
        print("● listening...", end="", flush=True)
        started = time.monotonic()
        frames: list[bytes] = []
        with sd.RawInputStream(samplerate=sample_rate, channels=1, dtype="int16") as mic:
            while keyboard.is_pressed(ptt_key):
                data, _overflowed = mic.read(int(sample_rate * 0.1))
                frames.append(bytes(data))
        duration = time.monotonic() - started
        print("\r" + " " * 20 + "\r", end="", flush=True)
        if duration < _MIN_RECORD_SECONDS:
            continue

        # The moment the key is released, show a sign of life.
        print("… thinking", flush=True)

        try:
            transcript = ears.transcribe(b"".join(frames))
        except VoiceError as e:
            print(f"[voice] {e}\n")
            continue
        if not transcript:
            print("(heard nothing — try again)\n")
            continue

        # Always show what was heard, so mishearings are visible.
        print(f"you (heard) > {transcript}")
        print(f"{name.lower()} > ", end="", flush=True)

        def on_text(delta: str) -> None:
            print(delta, end="", flush=True)  # text path stays alive
            mouth.feed(delta)  # speech starts at the first full sentence

        try:
            morgana.run_turn(
                transcript,
                on_text=on_text,
                on_tool=lambda tool, args: print(f"\n  [{tool}] {args}", flush=True),
            )
            mouth.finish()
            print("\n")
        except ProviderError as e:
            mouth.stop()
            print(f"\n[{name.upper()}] {e}\n")
