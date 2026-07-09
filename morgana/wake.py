"""Wake-word standby — say "Morgana" and she's listening.

An open-mic loop around the same brain as every other interface. Two ways in:

  One-shot (the natural way):
      "Morgana, what's on my list?"  ->  she answers that directly.
      The name anywhere in a sentence marks the WHOLE sentence as a command;
      a rolling audio buffer means she already heard it — no repeat needed.

  Two-step (still works):
      "Wake up, Morgana."  ->  "Yes, sir?"  ->  you speak your command.

Two ears, by design:
  - Vosk (local, always-on, offline) only ever watches for her name. Nothing
    leaves the machine while standing by.
  - Deepgram (the Tier 3 ears) transcribes the actual command audio once
    she's addressed — higher quality, invoked only after the name is heard.

While Morgana speaks, detection is suspended so she can't wake herself.
Exit with the hotkey in config (default ctrl+alt+m — NOT plain ESC, so that
pressing ESC in other apps never kills a background Morgana).

Note on matching: Vosk's small model tends to hear "Morgana" as "more gonna",
so config wake.name_tokens matches those fragments. If she misses your voice,
watch the console's heard-lines and add what YOUR voice produces — no code.
"""

import array
import json
import time
from collections import deque

import keyboard
import sounddevice as sd

from . import face
from .brain import Morgana
from .config import PROJECT_ROOT
from .ears import Ears, VoiceError
from .mouth import Mouth
from .provider import ProviderError

_RATE = 16000
_BLOCK = 4000  # 0.25s chunks — responsive detection
_BLOCK_SECONDS = _BLOCK / _RATE

# Words that don't count toward "was there an actual command in that sentence"
_FILLER = {"wake", "up", "hey", "okay", "ok", "please", "na", "a", "the"}


def _rms(frame: bytes) -> float:
    samples = array.array("h", frame)
    if not samples:
        return 0.0
    return (sum(s * s for s in samples) / len(samples)) ** 0.5


def _command_words(text: str, name_tokens: list[str]) -> list[str]:
    """Words left over once the name and filler are stripped — if enough
    remain, the utterance already contains the command (one-shot)."""
    low = f" {text.lower()} "
    for token in sorted(name_tokens, key=len, reverse=True):
        low = low.replace(token, " ")
    return [w for w in low.split() if w not in _FILLER]


def run_wake(morgana: Morgana, config: dict, mouth: Mouth | None = None) -> None:
    from vosk import KaldiRecognizer, Model, SetLogLevel

    name = config["assistant"]["name"]
    wake_cfg = config["wake"]

    model_path = PROJECT_ROOT / wake_cfg["model_path"]
    if not model_path.exists():
        raise VoiceError(
            f"Vosk model folder not found: {model_path}. It should have been "
            "downloaded during setup — re-run the model download if it's missing."
        )

    SetLogLevel(-1)  # silence Vosk's internal logging
    vosk_model = Model(str(model_path))

    name_tokens = [t.lower() for t in wake_cfg["name_tokens"]]
    ack = wake_cfg.get("ack", "Yes, sir?")
    silence_after = float(wake_cfg.get("silence_seconds", 1.2))
    max_command = float(wake_cfg.get("max_command_seconds", 15))
    speech_threshold = float(wake_cfg.get("speech_threshold", 500))
    show_heard = bool(wake_cfg.get("debug_heard", True))
    exit_hotkey = wake_cfg.get("exit_hotkey", "ctrl+alt+m")

    ears = Ears(config)
    mouth = mouth or Mouth(config)

    def heard_name(text: str) -> bool:
        low = text.lower()
        return bool(low) and any(t in low for t in name_tokens)

    print(f'\n{name.upper()} standing by. Say "{name}, <your command>" — or just')
    print(f'"Wake up, {name}" and wait for her. Exit: [{exit_hotkey.upper()}].\n')
    face.emit({"type": "state", "value": "standby"})

    def run_command(audio: bytes) -> None:
        """Transcribe command audio and run it through the one shared brain."""
        print("… thinking", flush=True)
        face.emit({"type": "state", "value": "thinking"})
        try:
            transcript = ears.transcribe(audio)
        except VoiceError as e:
            print(f"[voice] {e}\n")
            face.emit({"type": "state", "value": "standby"})
            return
        if not transcript:
            print("(heard nothing — standing by)\n")
            face.emit({"type": "state", "value": "standby"})
            return
        if show_heard:
            print(f"you (heard) > {transcript}")
        face.emit({"type": "user", "text": transcript})
        print(f"{name.lower()} > ", end="", flush=True)

        spoke = False

        def on_text(delta: str) -> None:
            nonlocal spoke
            if not spoke:
                face.emit({"type": "state", "value": "speaking"})
                spoke = True
            print(delta, end="", flush=True)
            mouth.feed(delta)
            face.emit({"type": "delta", "text": delta})

        try:
            morgana.run_turn(
                transcript,
                on_text=on_text,
                on_tool=lambda tool, args: print(f"\n  [{tool}] {args}", flush=True),
            )
            mouth.finish()
            print("\n(standing by)\n")
        except ProviderError as e:
            mouth.stop()
            print(f"\n[{name.upper()}] {e}\n")
        face.emit({"type": "reply_done"})
        face.emit({"type": "state", "value": "standby"})

    def record_followup(mic) -> bytes | None:
        """After a bare wake phrase: capture speech until trailing silence."""
        frames: list[bytes] = []
        speech_started = False
        quiet_for = 0.0
        started = time.monotonic()
        while time.monotonic() - started < max_command:
            chunk, _ = mic.read(_BLOCK)
            chunk = bytes(chunk)
            frames.append(chunk)
            if _rms(chunk) >= speech_threshold:
                speech_started = True
                quiet_for = 0.0
            elif speech_started:
                quiet_for += _BLOCK_SECONDS
                if quiet_for >= silence_after:
                    break
            elif time.monotonic() - started > 5:
                break  # woke her but said nothing — back to standby
        return b"".join(frames) if speech_started else None

    with sd.RawInputStream(
        samplerate=_RATE, channels=1, dtype="int16", blocksize=_BLOCK
    ) as mic:
        recognizer = KaldiRecognizer(vosk_model, _RATE)
        # Rolling audio of the current utterance (bounded to ~20s).
        utterance: deque[bytes] = deque(maxlen=int(20 / _BLOCK_SECONDS))
        was_speaking = False

        while True:
            if keyboard.is_pressed(exit_hotkey):
                mouth.stop()
                print(f"[{name.upper()}] Standing down. Goodbye, sir.")
                return

            block, _ = mic.read(_BLOCK)
            block = bytes(block)

            # While she talks, drain the mic but don't process — and start
            # fresh once she finishes so her own words can't wake her.
            if mouth.speaking:
                was_speaking = True
                continue
            if was_speaking:
                recognizer = KaldiRecognizer(vosk_model, _RATE)
                utterance.clear()
                was_speaking = False

            utterance.append(block)
            if not recognizer.AcceptWaveform(block):
                continue  # utterance still in progress

            # A full utterance just ended — did it address her?
            text = json.loads(recognizer.Result()).get("text", "")
            audio = b"".join(utterance)
            utterance.clear()
            if not heard_name(text):
                continue

            if _command_words(text, name_tokens):
                # One-shot: the command was in the same breath as her name.
                run_command(audio)
            else:
                # Bare wake phrase: acknowledge, then listen for the command.
                print("● awake — listening...", flush=True)
                face.emit({"type": "state", "value": "listening"})
                try:
                    mouth.say_cached(ack)
                except Exception:
                    pass  # a missing chime never blocks the conversation
                followup = record_followup(mic)
                if followup is None:
                    print("(heard nothing — standing by)\n")
                    face.emit({"type": "state", "value": "standby"})
                else:
                    run_command(followup)

            # Whatever happened, resume standby with clean state.
            recognizer = KaldiRecognizer(vosk_model, _RATE)
            utterance.clear()
