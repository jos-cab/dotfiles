#!/usr/bin/env python3
"""Measure the Brave you are using while you do something in it.

Usage: tests/perf/brave.py LABEL [SECONDS]      record (30 s by default)
       tests/perf/brave.py --compare            list every recording

It only reads process counters, nvidia-smi and PipeWire's error counts. It does
not connect to Brave, so it sees no page, address, message or sound.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

RESULTS = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "brave-measurements.jsonl"
TICKS = os.sysconf("SC_CLK_TCK")
KINDS = {"gpu-process": "gpu", "renderer": "pages", "audio": "audio", "network": "network"}


def processes():
    """{pid: (kind, cpu seconds, memory in MB)}. Memory is PSS, so shared pages count once."""
    found = {}
    for directory in Path("/proc").glob("[0-9]*"):
        try:
            command = (directory / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
            if not command.startswith("/opt/brave-bin/brave"):
                continue
            kind = "browser"
            if "--type=" in command:
                kind = command.split("--type=", 1)[1].split()[0]
                if "--utility-sub-type=" in command:
                    kind = command.split("--utility-sub-type=", 1)[1].split(".")[0]
                kind = KINDS.get(kind, "other")
                if "--extension-process" in command:
                    kind = "extensions"
            fields = (directory / "stat").read_text().rsplit(")", 1)[1].split()
            pss = next(line for line in (directory / "smaps_rollup").read_text().splitlines()
                       if line.startswith("Pss:"))
            found[int(directory.name)] = (kind, (int(fields[11]) + int(fields[12])) / TICKS, int(pss.split()[1]) / 1024)
        except (OSError, StopIteration):
            continue
    return found


def gpu():
    if not shutil.which("nvidia-smi"):
        return None
    out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,utilization.decoder,memory.used",
                          "--format=csv,noheader,nounits"], capture_output=True, text=True).stdout.split(",")
    try:
        return [float(value) for value in out]
    except ValueError:
        return None


def audio_errors():
    """Total audio dropouts (xruns) since PipeWire started, or None."""
    if not shutil.which("pw-top"):
        return None
    out = subprocess.run(["pw-top", "-b", "-n", "2"], capture_output=True, text=True).stdout
    last = out[out.rfind("S   ID"):].splitlines()[1:]
    return sum(int(row[8]) for row in map(str.split, last) if len(row) > 8 and row[8].isdigit())


def busy():
    values = [int(value) for value in Path("/proc/stat").read_text().split("\n", 1)[0].split()[1:9]]
    return sum(values) - values[3] - values[4], sum(values)


def record(label, seconds):
    before = processes()
    if not before:
        sys.exit("Brave is not running")
    errors, system, start = audio_errors(), busy(), time.monotonic()
    peak, samples, previous, last = 0.0, [], before, start
    print(f"recording {seconds} s, use Brave now")
    while time.monotonic() - start < seconds:
        time.sleep(1)
        now, current = time.monotonic(), processes()
        used = sum(value[1] - previous[pid][1] for pid, value in current.items() if pid in previous)
        peak, previous, last = max(peak, 100 * used / (now - last)), current, now
        samples.append(gpu())
    elapsed, after, system_after = time.monotonic() - start, processes(), busy()
    cpu, memory = {}, {}
    for pid, (kind, used, size) in after.items():
        cpu[kind] = cpu.get(kind, 0) + 100 * (used - before.get(pid, (kind, 0, 0))[1]) / elapsed
        memory[kind] = memory.get(kind, 0) + size
    graphics = [sample for sample in samples if sample]
    errors_after = audio_errors()
    result = {
        "label": label, "when": time.strftime("%Y-%m-%d %H:%M"), "seconds": round(elapsed),
        "cpu": round(sum(cpu.values())), "cpu_peak": round(peak),
        "system_cpu": round(100 * (system_after[0] - system[0]) / max(1, system_after[1] - system[1])),
        "memory_mb": round(sum(memory.values())),
        "gpu": [round(sum(column) / len(graphics)) for column in zip(*graphics)] if graphics else None,
        "audio_dropouts": None if None in (errors, errors_after) else max(0, errors_after - errors),
        "cpu_by_kind": {kind: round(value) for kind, value in sorted(cpu.items()) if value >= 1},
        "memory_by_kind": {kind: round(value) for kind, value in sorted(memory.items())},
    }
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    with RESULTS.open("a") as file:
        file.write(json.dumps(result) + "\n")
    show([result])
    print("CPU by kind:   ", result["cpu_by_kind"], "\nmemory by kind:", result["memory_by_kind"])


def show(results):
    print(f"{'label':24}{'when':18}{'CPU %':>7}{'peak':>6}{'system':>8}{'MB':>7}{'GPU %':>7}{'decoder':>9}{'dropouts':>10}")
    for item in results:
        card = item["gpu"] or ["-", "-", "-"]
        dropouts = "-" if item["audio_dropouts"] is None else item["audio_dropouts"]
        print(f"{item['label'][:23]:24}{item['when']:18}{item['cpu']:>7}{item['cpu_peak']:>6}{item['system_cpu']:>8}"
              f"{item['memory_mb']:>7}{card[0]:>7}{card[1]:>9}{dropouts:>10}")
    print("CPU: 100 is one full core. system: 100 is the whole processor.")


if __name__ == "__main__":
    if sys.argv[1:] == ["--compare"]:
        show([json.loads(line) for line in RESULTS.read_text().splitlines()] if RESULTS.exists() else [])
    elif len(sys.argv) in (2, 3) and not sys.argv[1].startswith("-") and (sys.argv[2:] or ["30"])[0].isdigit():
        record(sys.argv[1], int((sys.argv[2:] or ["30"])[0]))
    else:
        sys.exit(__doc__)
