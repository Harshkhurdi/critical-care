"""Start a local service in its own session and write its PID for stop.command."""

from pathlib import Path
import subprocess
import sys

pid_file, log_file, *command = sys.argv[1:]
writer_script = Path(__file__).resolve().parents[1] / "backend" / "critical_app" / "service_logs.py"
writer = subprocess.Popen(
    [sys.executable, str(writer_script), log_file], stdin=subprocess.PIPE,
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
)
try:
    process = subprocess.Popen(
        command, stdin=subprocess.DEVNULL, stdout=writer.stdin, stderr=writer.stdin, start_new_session=True
    )
finally:
    writer.stdin.close()
Path(pid_file).write_text(f"{process.pid}\n")
