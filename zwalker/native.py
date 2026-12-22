"""Use Jericho for optional, isolated search. Never use a built-in walkthrough."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import warnings

from .zmachine import ZMachine


class NativeEngine:
    """Expose the dynamic memory of a native snapshot to the same object reader."""

    def __init__(self, file, seed):
        from jericho import FrotzEnv, UnsupportedGameWarning

        self.vm = ZMachine(file.read_bytes())
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UnsupportedGameWarning)
            self.native = FrotzEnv(str(file), seed)
            self.opening, _ = self.native.reset()
        self._sync()

    def _sync(self):
        self.state = self.native.get_state()
        self._mirror(self.state)

    def _mirror(self, state):
        ram = state[0].tobytes()
        if len(ram) != self.vm.header.static_memory:
            raise ValueError("Native and Python interpreters disagree on the memory size")
        self.vm.memory[:len(ram)] = ram

    def save(self):
        return self.state

    def needs_key(self):
        # Jericho saves the suspended opcode. 0xf6 is VAR:22 (read_char).
        return self.state[6] == 0xf6

    def prompt(self):
        return self.state[2], self.needs_key()

    def restore(self, state):
        self.native.set_state(state)
        self.state = state
        self._mirror(state)

    def step(self, action):
        output = self.native.step(action)[0]
        self._sync()
        return output


def propose(data, seed, options):
    """Keep native faults and game file I/O outside the main process."""
    if not data or data[0] not in (1, 2, 3, 4, 5, 8):
        raise ValueError("Expected a raw V1–V5 or V8 Z-machine story")
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(Path(__file__).resolve().parents[1]),
                                         env.get("PYTHONPATH", "")])
    with TemporaryDirectory() as directory:
        game = Path(directory) / f"story.z{data[0]}"
        game.write_bytes(data)
        try:
            child = subprocess.run([sys.executable, "-m", "zwalker.native", str(game)],
                                   cwd=directory, input=json.dumps([seed, options]).encode(),
                                   env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                   timeout=90)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Native search exceeded 90 seconds") from exc
        if child.returncode:
            error = child.stderr.decode(errors="replace").strip().splitlines()
            reason = error[-1][:240] if error else f"exit {child.returncode}"
            raise ValueError(f"Native search failed ({reason})")
        return json.loads((Path(directory) / "candidate.json").read_text())


def main():
    from .novelty import plan
    if sys.platform != "win32":
        import resource
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    seed, options = json.load(sys.stdin)
    try:
        engine = NativeEngine(Path(sys.argv[1]), seed)
    except (ImportError, OSError) as exc:
        sys.exit(f"Install the optional jericho package for the fast strategy ({exc})")
    try:
        outcome = plan(engine, **options)
        Path("candidate.json").write_text(json.dumps(outcome))
    finally:
        engine.native.close()


if __name__ == "__main__":
    main()
