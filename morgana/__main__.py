"""Entry point — text REPL by default, push-to-talk voice with --voice.

Run with:  python -m morgana          (typed — the forever fallback/debug path)
           python -m morgana --voice  (hold-to-talk, spoken replies)

Both are thin adapters around the exact same brain.
"""

import sys

from .brain import Morgana
from .config import load_config
from .provider import ModelProvider, ProviderError


def main() -> None:
    # Windows consoles sometimes default to a legacy codepage; be explicit.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    config = load_config()
    name = config["assistant"]["name"].upper()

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
        heartbeat = Heartbeat(
            config,
            on_interrupt=lambda msg: print(f"\n[{name} noticed] {msg}\n", flush=True),
        )
        heartbeat.start()

    if "--voice" in sys.argv:
        from .ears import VoiceError
        from .voice import run_voice

        try:
            run_voice(morgana, config)
        except VoiceError as e:
            print(f"[{name}] {e}")
            sys.exit(1)
        finally:
            provider.close()
        return

    # Speak typed-mode replies too, when a TTS key is available. The text
    # path stays fully functional without one — speech is an add-on, never
    # a dependency.
    import os

    mouth = None
    if os.environ.get("ELEVENLABS_API_KEY") and config["voice"].get("speak_text_replies"):
        from .ears import VoiceError
        from .mouth import Mouth

        try:
            mouth = Mouth(config)
        except VoiceError as e:
            print(f"[{name}] (voice off: {e})")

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

        def on_text(delta: str) -> None:
            print(delta, end="", flush=True)
            if mouth:
                mouth.feed(delta)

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


if __name__ == "__main__":
    main()
