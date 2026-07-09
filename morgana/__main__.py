"""Entry point — text REPL by default, voice modes by flag.

Run with:  python -m morgana          (typed — the forever fallback/debug path)
           python -m morgana --voice  (hold SPACE to talk, spoken replies)
           python -m morgana --wake   (open mic: say "Wake up, Morgana")

All are thin adapters around the exact same brain.
"""

import socket
import sys

from .brain import Morgana
from .config import load_config
from .provider import ModelProvider, ProviderError

# Held for the life of the process — binding this loopback port is our
# single-instance lock. A second Morgana (e.g. auto-start + a manual launch)
# fails to bind and exits, instead of two instances fighting over the mic and
# the face port and serving each other's stale replies.
_LOCK_PORT = 7769
_instance_lock: socket.socket | None = None


def _acquire_single_instance() -> bool:
    global _instance_lock
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", _LOCK_PORT))
        s.listen(1)
    except OSError:
        s.close()
        return False
    _instance_lock = s  # keep it open for the whole run
    return True


def main() -> None:
    # Windows consoles sometimes default to a legacy codepage; be explicit.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    config = load_config()
    name = config["assistant"]["name"].upper()

    if not _acquire_single_instance():
        print(
            f"[{name}] Another Morgana is already running — nothing to do. "
            f"(Close it first if you meant to restart her.)"
        )
        return

    from . import audit, memory
    from .config import build_system_prompt
    from .gate import Gate
    from .tools import build_registry

    print(f"{name} core initializing...")
    registry = build_registry(config)
    gate = Gate(config, registry)
    try:
        provider = ModelProvider(
            model=config["model"]["name"],
            system_prompt=build_system_prompt(config, facts=memory.load(config)),
            registry=registry,
            gate=gate,
            config=config,
        )
    except ProviderError as e:
        print(f"[{name}] {e}")
        sys.exit(1)
    audit.log(config, "session", "started")

    morgana = Morgana(provider, config)

    # Catch-up-on-return: anything noticed while the interface was closed.
    from . import notices as notices_store
    from .heartbeat import Heartbeat

    held = notices_store.pending(config)
    if held:
        print(f"\n[{name}] While you were away:")
        for n in held:
            print(f"  #{n['id']} {n['time']} ({n['check']}): {n['message']}")
        print('  (say "dismiss notice N" to clear one)\n')

    heartbeat = None
    if config["heartbeat"].get("enabled", True):

        def surface(msg: str) -> None:
            print(f"\n[{name} noticed] {msg}\n", flush=True)
            from . import face as _face

            _face.emit({"type": "notice", "text": msg})

        heartbeat = Heartbeat(config, on_interrupt=surface)
        heartbeat.start()

    # One shared mouth for every interface, when a TTS key is available.
    # Speech is an add-on, never a dependency.
    import os

    mouth = None
    if os.environ.get("ELEVENLABS_API_KEY") and config["voice"].get("speak_text_replies"):
        from .ears import VoiceError
        from .mouth import Mouth

        try:
            mouth = Mouth(config)
        except VoiceError as e:
            print(f"[{name}] (voice off: {e})")

    # The face — the user's own MORGANA HUD design, mirroring every interface.
    from . import face

    def chat_turn(text: str) -> str:
        """Typed input from the face UI -> the same brain, spoken aloud too."""
        print(f"\n[face] you > {text}")
        reply_parts: list[str] = []

        def on_text(delta: str) -> None:
            reply_parts.append(delta)
            if mouth:
                mouth.feed(delta)

        try:
            morgana.run_turn(
                text,
                on_text=on_text,
                on_tool=lambda tool, args: print(f"  [face] [{tool}] {args}", flush=True),
            )
            if mouth:
                mouth.finish()
        except ProviderError as e:
            if mouth:
                mouth.stop()
            return f"Apologies, sir — {e}"
        reply = "".join(reply_parts)
        print(f"[face] {name.lower()} > {reply}\n")
        return reply

    face.set_chat_handler(chat_turn)

    from . import metrics

    face.set_metrics_handler(lambda: metrics.collect(provider, config))
    face_url = face.start(config)
    if face_url:
        print(f"[{name}] Face online at {face_url}")

    if "--voice" in sys.argv or "--wake" in sys.argv:
        from .ears import VoiceError

        try:
            if "--wake" in sys.argv:
                from .wake import run_wake

                run_wake(morgana, config, mouth=mouth)
            else:
                from .voice import run_voice

                run_voice(morgana, config, mouth=mouth)
        except VoiceError as e:
            print(f"[{name}] {e}")
            sys.exit(1)
        finally:
            provider.close()
        return

    print(f"{name} core online. Type your message, or /quit to exit.\n")

    while True:
        try:
            user_text = input("you > ").strip()
        except (KeyboardInterrupt, EOFError):
            print(f"\n[{name}] Standing down. Goodbye, sir.")
            break

        if not user_text:
            continue
        if user_text.lower() in ("/quit", "/exit", "quit", "exit"):
            print(f"[{name}] Standing down. Goodbye, sir.")
            audit.log(config, "session", "ended")
            provider.close()
            break
        # The kill switch: pause all proactive behavior; conversation continues.
        if user_text.lower() == "/pause":
            if heartbeat:
                heartbeat.pause()
                audit.log(config, "killswitch", "heartbeat paused")
            print(f"[{name}] Proactive behavior paused. /resume to restart it.\n")
            continue
        if user_text.lower() == "/resume":
            if heartbeat:
                heartbeat.resume()
                audit.log(config, "killswitch", "heartbeat resumed")
            print(f"[{name}] Proactive behavior resumed.\n")
            continue

        if mouth:
            mouth.stop()  # a new command cuts off any reply still playing

        face.emit({"type": "user", "text": user_text})
        face.emit({"type": "state", "value": "thinking"})
        spoke = False

        def on_text(delta: str) -> None:
            nonlocal spoke
            if not spoke:
                face.emit({"type": "state", "value": "speaking"})
                spoke = True
            print(delta, end="", flush=True)
            if mouth:
                mouth.feed(delta)
            face.emit({"type": "delta", "text": delta})

        print(f"{config['assistant']['name'].lower()} > ", end="", flush=True)
        try:
            morgana.run_turn(
                user_text,
                on_text=on_text,
                on_tool=lambda tool, args: print(f"\n  [{tool}] {args}", flush=True),
            )
            if mouth:
                mouth.finish()
            print("\n")
        except ProviderError as e:
            # A clean message and a clean next prompt — never a stack trace.
            if mouth:
                mouth.stop()
            print(f"\n[{name}] {e}\n")
        face.emit({"type": "reply_done"})
        face.emit({"type": "state", "value": "standby"})


if __name__ == "__main__":
    main()
