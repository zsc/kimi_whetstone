from __future__ import annotations

import os
import re
import shlex
import select
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import KimiUnderTestConfig
from .utils import strip_control_and_ansi


@dataclass
class EndDetection:
    mode: str
    matched: bool = False


@dataclass
class TurnResult:
    answer: str
    raw_stdout: str
    latency_ms: int
    end_detection: EndDetection


class KimiSession:
    def __init__(self, config: KimiUnderTestConfig):
        self.config = config
        self.session_id = f"sess_{uuid.uuid4().hex[:8]}"
        self.restart_count = 0
        self.process: subprocess.Popen[bytes] | None = None
        self.master_fd: int | None = None
        self._prompt_re = re.compile(self.config.prompt_regex, re.MULTILINE)
        self._cmd = shlex.split(config.cmd) if isinstance(config.cmd, str) else list(config.cmd)
        self._prompt_arg_flags = {"-p", "--prompt", "-c", "--command"}
        self._oneshot = False
        self._prompt_arg_index: int | None = None
        for idx, tok in enumerate(self._cmd):
            if "{prompt}" in tok:
                self._oneshot = True
            if tok in self._prompt_arg_flags:
                self._prompt_arg_index = idx
        if self._prompt_arg_index is not None:
            self._oneshot = True

    def _start_pipe_process(self) -> subprocess.Popen[bytes]:
        return subprocess.Popen(
            self._cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0,
        )

    def _start_pty_process(self) -> tuple[subprocess.Popen[bytes], int]:
        try:
            import pty
        except Exception as exc:  # pragma: no cover
            raise RuntimeError("pty not available") from exc
        master_fd, slave_fd = pty.openpty()
        proc = subprocess.Popen(
            self._cmd,
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            bufsize=0,
            close_fds=True,
        )
        os.close(slave_fd)
        return proc, master_fd

    def start(self) -> None:
        if self.process and self.process.poll() is None:
            return
        if self.config.use_pty:
            try:
                self.process, self.master_fd = self._start_pty_process()
            except Exception:
                self.process = self._start_pipe_process()
                self.master_fd = None
        else:
            self.process = self._start_pipe_process()
            self.master_fd = None

    def close(self) -> None:
        if self.process:
            try:
                self.process.terminate()
            except Exception:
                pass
            try:
                self.process.wait(timeout=1)
            except Exception:
                pass
        if self.master_fd is not None:
            try:
                os.close(self.master_fd)
            except Exception:
                pass
            self.master_fd = None
        self.process = None

    def _fileno(self) -> int:
        if self.master_fd is not None:
            return self.master_fd
        if not self.process or not self.process.stdout:
            raise RuntimeError("process stdout not available")
        return self.process.stdout.fileno()

    def _read_chunk(self, timeout: float) -> bytes:
        fd = self._fileno()
        readable, _, _ = select.select([fd], [], [], timeout)
        if not readable:
            return b""
        data = os.read(fd, 4096)
        return data or b""

    def _drain_output(self) -> None:
        start = time.perf_counter()
        while time.perf_counter() - start < 0.1:
            if self.process and self.process.poll() is not None:
                return
            if self._read_chunk(0.02):
                continue
            break

    def _write_line(self, line: str) -> None:
        data = line.encode("utf-8")
        if self.master_fd is not None:
            os.write(self.master_fd, data)
            return
        if not self.process or not self.process.stdin:
            raise RuntimeError("session not started")
        self.process.stdin.write(data)
        self.process.stdin.flush()

    def _maybe_restart(self) -> None:
        self.restart_count += 1
        self.close()
        self.start()

    def ask(self, prompt: str, end_mode_hint: str | None = None) -> TurnResult:
        if self._oneshot:
            return self._ask_oneshot(prompt)
        attempts = 0
        max_attempts = max(1, self.config.max_restarts + 1)
        start_ts = time.perf_counter()
        while attempts < max_attempts:
            try:
                self.start()
                self._drain_output()
                self._write_line(prompt + "\n")
                return self._read_until_turn_end(start_ts)
            except (TimeoutError, BrokenPipeError, OSError):
                attempts += 1
                if attempts >= max_attempts:
                    raise
                self._maybe_restart()
                start_ts = time.perf_counter()
                continue

        raise RuntimeError("unable to complete turn")

    def _build_oneshot_cmd(self, prompt: str) -> list[str]:
        argv = list(self._cmd)
        if any("{prompt}" in tok for tok in argv):
            return [tok.replace("{prompt}", prompt) for tok in argv]
        idx = self._prompt_arg_index
        if idx is None:
            return argv
        if idx >= len(argv) - 1:
            argv.append(prompt)
            return argv
        if argv[idx + 1].startswith("-"):
            argv.insert(idx + 1, prompt)
        else:
            argv[idx + 1] = prompt
        return argv

    def _ask_oneshot(self, prompt: str) -> TurnResult:
        attempts = 0
        max_attempts = max(1, self.config.max_restarts + 1)
        while attempts < max_attempts:
            argv = self._build_oneshot_cmd(prompt)
            start_ts = time.perf_counter()
            try:
                proc = subprocess.Popen(
                    argv,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    bufsize=0,
                )
                try:
                    out, _ = proc.communicate(timeout=self.config.hard_timeout_s)
                except subprocess.TimeoutExpired:
                    try:
                        proc.kill()
                    except Exception:
                        pass
                    try:
                        proc.communicate(timeout=1)
                    except Exception:
                        pass
                    raise TimeoutError("hard timeout reached")

                raw_text = out.decode("utf-8", errors="replace") if out else ""
                cleaned = strip_control_and_ansi(raw_text)
                latency_ms = max(1, int((time.perf_counter() - start_ts) * 1000))
                return TurnResult(
                    answer=cleaned.strip(),
                    raw_stdout=cleaned,
                    latency_ms=latency_ms,
                    end_detection=EndDetection(mode="process_exit", matched=True),
                )
            except (TimeoutError, OSError, BrokenPipeError):
                attempts += 1
                if attempts >= max_attempts:
                    raise
                self.restart_count += 1
                continue

        raise RuntimeError("unable to complete turn")

    def _read_until_turn_end(self, start_ts: float) -> TurnResult:
        if not self.process:
            raise RuntimeError("session not running")

        hard_deadline = time.perf_counter() + self.config.hard_timeout_s
        silence_timeout = max(0.05, self.config.silence_ms / 1000)
        last_data = time.perf_counter()
        matched_prompt = False
        raw_parts: list[str] = []
        mode = "silence_timeout"
        prompt_match_idx: int | None = None

        while True:
            if time.perf_counter() > hard_deadline:
                raise TimeoutError("hard timeout reached")
            timeout = min(0.1, hard_deadline - time.perf_counter())
            if timeout <= 0:
                raise TimeoutError("hard timeout reached")

            chunk = self._read_chunk(timeout=timeout)
            now = time.perf_counter()

            if chunk:
                last_data = now
                text = chunk.decode("utf-8", errors="replace")
                raw_parts.append(text)
                full = "".join(raw_parts)
                m = None
                for match in self._prompt_re.finditer(full):
                    m = match
                if m and full[:m.start()].strip():
                    matched_prompt = True
                    prompt_match_idx = m.start()
                    mode = "prompt_regex"
                    break
            elif now - last_data > silence_timeout:
                mode = "silence_timeout"
                break
            if self.process and self.process.poll() is not None:
                if raw_parts:
                    break
                raise TimeoutError("process exited before response")

        raw_text = "".join(raw_parts)
        answer = raw_text
        if matched_prompt and prompt_match_idx is not None:
            answer = raw_text[:prompt_match_idx]
        answer = strip_control_and_ansi(answer).strip()
        latency_ms = max(1, int((time.perf_counter() - start_ts) * 1000))

        return TurnResult(
            answer=answer,
            raw_stdout=strip_control_and_ansi(raw_text),
            latency_ms=latency_ms,
            end_detection=EndDetection(mode=mode, matched=matched_prompt),
        )
