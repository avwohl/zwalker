#!/usr/bin/env python3
"""Lockstep differ: run the OFFICIAL binary and the zorkie build side by side
through a verified route, comparing ROOM (status-line object, variable 16 = the
first global) and SCORE (variable 17 = second global) after every command.
Investigate the first divergence for a revision, route or compiler difference.

Usage:
    python3 scripts/lockstep.py <official.z3> <zorkie.z3> <walkthrough.txt> [seed]

Prints a PASS line per N commands, and on divergence: the command index, the
command, both room/score states, and both interpreters' last outputs.
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from zwalker.replay import boot, command, load_commands, normalize  # noqa: E402


def state(vm):
    """Room name and score where the VM can identify both values."""
    return vm.get_current_room_name(), vm.get_score()


def step(w, cmd):
    """Run one command; return (output, fault)."""
    try:
        return command(w, normalize(cmd)), None
    except Exception as e:  # noqa: BLE001
        return "", f"{type(e).__name__}: {e}"


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    official, zorkie_build, wt = args[0], args[1], args[2]
    seed = int(args[3]) if len(args) > 3 else 1
    cmds = load_commands(wt)
    if not cmds:
        print("Empty walkthrough")
        return 1
    wa, ra_out = boot(Path(official).read_bytes(), seed)
    wb, rb_out = boot(Path(zorkie_build).read_bytes(), seed)
    for i, cmd in enumerate(cmds):
        pa_out, pb_out = ra_out, rb_out
        ra_out, fa = step(wa, cmd)
        rb_out, fb = step(wb, cmd)
        (room_a, sc_a) = state(wa)
        (room_b, sc_b) = state(wb)
        if fa or fb or room_a != room_b or sc_a != sc_b:
            print(f"DIVERGE at cmd[{i}] {cmd!r}")
            print(f"  official: room={room_a!r} score={sc_a}" + (f" FAULT={fa}" if fa else ""))
            print(f"  zorkie:   room={room_b!r} score={sc_b}" + (f" FAULT={fb}" if fb else ""))
            print(f"--- official output for cmd[{i-1}..{i}] ---")
            print(pa_out, "\n", ra_out)
            print(f"--- zorkie output for cmd[{i-1}..{i}] ---")
            print(pb_out, "\n", rb_out)
            return 1
        if i % 25 == 0:
            print(f"  ok cmd[{i:3}] {cmd!r:28} room={room_a!r} score={sc_a}")
    print(f"LOCKSTEP CLEAN: {len(cmds)} commands, final room={room_a!r} score={sc_a}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
