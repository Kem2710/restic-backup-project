"""Danh sách thao tác cố định. Không shell, không nhận executable/path từ HTTP."""

import asyncio
import json
import os
import pwd
import signal
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter, ValidationError

from ..management_schemas import PolicyView, SchedulePreview, ScopeInfo
from ..schemas import AuditEvent, ScheduleInfo, Snapshot, StatusInfo
from ..settings import Settings
from .snapshot_files import SnapshotLimit


class Operation(StrEnum):
    POLICY = "policy"
    SCHEDULE_SCOPE = "schedule_scope"
    SCHEDULE_PREVIEW = "schedule_preview"
    FILES = "files"
    STATUS = "status"
    SNAPSHOTS = "snapshots"
    AUDIT = "audit"
    SCHEDULE = "schedule"


@dataclass(frozen=True)
class CliResult:
    operation: Operation
    stdout: str
    stderr: str
    exit_code: int | None
    data: Any = None
    error: str | None = None


class OutputTooLarge(Exception):
    pass


class CliAdapter:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._slots = asyncio.Semaphore(settings.cli_concurrency)

    def command(self, operation: Operation) -> list[str]:
        # No user-defined flags or alternate operations are accepted, even if a
        # Python caller passes a string rather than the enum annotation.
        commands = {
            Operation.POLICY: ["policy", "show", "--json"],
            Operation.SCHEDULE_SCOPE: ["schedule", "inspect", "--json"],
            Operation.STATUS: ["status", "--json"],
            Operation.SNAPSHOTS: ["snapshots", "--json"],
            Operation.AUDIT: ["logs", "--json", "--lines", str(self.settings.audit_window)],
            Operation.SCHEDULE: ["schedule", "status", "--json"],
        }
        if not isinstance(operation, Operation) or operation not in commands:
            raise ValueError("Operation must be an allowlisted enum")
        return [
            str(self.settings.bash_path),
            "--noprofile",
            "--norc",
            str(self.settings.cli_path),
            "--config",
            str(self.settings.backup_config),
            *commands[operation],
        ]

    def environment(self) -> dict[str, str]:
        # No BASH_ENV, PYTHONPATH, RESTIC_PASSWORD*, LD_PRELOAD or ambient secrets.
        home = self.settings.account_home
        result = {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "HOME": str(home),
            "USER": pwd.getpwuid(os.getuid()).pw_name,
            "LOGNAME": pwd.getpwuid(os.getuid()).pw_name,
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_STATE_HOME": str(self.settings.backup_state.parent),
            "XDG_CACHE_HOME": str(home / ".cache"),
            "BACKUPCTL_RESTIC": str(self.settings.restic_path),
            "BACKUPCTL_MANAGED_CLI_PATH": str(self.settings.cli_path),
        }
        # Same account's bus only; ignore arbitrary ambient DBUS addresses.
        runtime = Path(f"/run/user/{os.getuid()}")
        if runtime.is_dir() and runtime.stat().st_uid == os.getuid():
            result["XDG_RUNTIME_DIR"] = str(runtime)
            result["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={runtime}/bus"
        return result

    async def schedule_preview(self, hour, minute):
        if (
            type(hour) is not int
            or type(minute) is not int
            or not 0 <= hour <= 23
            or not 0 <= minute <= 59
        ):
            raise ValueError("Giờ/phút không hợp lệ.")
        command = self.command(Operation.SCHEDULE_SCOPE)[:-2] + [
            "preview",
            "--calendar",
            f"*-*-* {hour:02}:{minute:02}:00",
            "--json",
        ]
        try:
            await asyncio.wait_for(self._slots.acquire(), timeout=5)
        except TimeoutError:
            return CliResult(Operation.SCHEDULE_PREVIEW, "", "", None, error="busy")
        try:
            return await self._execute(Operation.SCHEDULE_PREVIEW, command)
        finally:
            self._slots.release()

    async def files(self, reference: str) -> CliResult:
        from .snapshot_files import REFERENCE

        if not REFERENCE.fullmatch(reference):
            raise ValueError("Định danh snapshot không hợp lệ.")
        command = [
            str(self.settings.bash_path),
            "--noprofile",
            "--norc",
            str(self.settings.cli_path),
            "--config",
            str(self.settings.backup_config),
            "ls",
            "--snapshot",
            reference,
            "--json",
        ]
        try:
            await asyncio.wait_for(self._slots.acquire(), timeout=5)
        except TimeoutError:
            return CliResult(Operation.FILES, "", "", None, error="busy")
        try:
            return await self._execute(Operation.FILES, command)
        finally:
            self._slots.release()

    async def run(self, operation: Operation) -> CliResult:
        command = self.command(operation)
        try:
            await asyncio.wait_for(self._slots.acquire(), timeout=5)
        except TimeoutError:
            return CliResult(operation, "", "", None, error="busy")
        try:
            return await self._execute(operation, command)
        finally:
            self._slots.release()

    async def _execute(self, operation: Operation, command: list[str]) -> CliResult:
        settings = self.settings
        if (
            not settings.bash_path.is_file()
            or not os.access(settings.bash_path, os.X_OK)
            or not settings.cli_path.is_file()
            or not os.access(settings.cli_path, os.R_OK)
        ):
            return CliResult(operation, "", "", None, error="executable_missing")
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                start_new_session=True,
                shell=False,
                cwd=str(settings.cli_path.parent),
                env=self.environment(),
                limit=65536,
            )
        except (OSError, ValueError):
            return CliResult(operation, "", "", None, error="spawn_failed")
        buffers = {"stdout": bytearray(), "stderr": bytearray()}
        total = 0

        async def collect(name, reader):
            nonlocal total
            while chunk := await reader.read(16384):
                total += len(chunk)
                if total > settings.cli_output_limit_bytes:
                    raise OutputTooLarge()
                buffers[name].extend(chunk)

        tasks = [
            asyncio.create_task(collect("stdout", process.stdout)),
            asyncio.create_task(collect("stderr", process.stderr)),
            asyncio.create_task(process.wait()),
        ]

        async def stop_group():
            # Only this subprocess's dedicated session/group, never a global
            # pkill or Restic unlock. Also kills grandchildren retaining pipes.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await process.wait()

        error = None
        try:
            await asyncio.wait_for(asyncio.gather(*tasks), settings.cli_timeout_seconds)
        except TimeoutError:
            error = "timeout"
            await stop_group()
        except OutputTooLarge:
            error = "output_limit"
            await stop_group()
        except asyncio.CancelledError:
            await asyncio.shield(stop_group())
            raise
        except Exception:
            await stop_group()
            raise
        else:
            # A child could detach its pipes and outlive the CLI. Finish this
            # owned process group too; no task should survive a read request.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        stdout = buffers["stdout"].decode("utf-8", errors="replace")
        stderr = buffers["stderr"].decode("utf-8", errors="replace")
        code = process.returncode
        if error:
            return CliResult(operation, stdout, stderr, code, error=error)
        # Only status code 70 is the documented partial-report exception.
        if code != 0 and not (operation is Operation.STATUS and code == 70):
            return CliResult(operation, stdout, stderr, code, error="cli_failed")
        try:
            if operation in {
                Operation.POLICY,
                Operation.SCHEDULE_SCOPE,
                Operation.SCHEDULE_PREVIEW,
            }:
                model = {
                    Operation.POLICY: PolicyView,
                    Operation.SCHEDULE_SCOPE: ScopeInfo,
                    Operation.SCHEDULE_PREVIEW: SchedulePreview,
                }[operation]
                data = model.model_validate_json(stdout)
            elif operation is Operation.FILES:
                from .snapshot_files import parse_listing

                data = parse_listing(stdout, settings.snapshot_max_nodes)
            elif operation is Operation.AUDIT:
                raw = [json.loads(line) for line in stdout.splitlines() if line.strip()]
                data = TypeAdapter(list[AuditEvent]).validate_python(raw)
            elif operation is Operation.SNAPSHOTS:
                data = TypeAdapter(list[Snapshot]).validate_json(stdout)
            elif operation is Operation.STATUS:
                data = StatusInfo.model_validate_json(stdout)
                if data.query_exit_code != code:
                    raise ValueError("Exit code and report disagree")
            else:
                data = ScheduleInfo.model_validate_json(stdout)
                if data.query_exit_code != code:
                    raise ValueError("Exit code and report disagree")
        except SnapshotLimit:
            return CliResult(operation, stdout, stderr, code, error="output_limit")
        except (ValueError, ValidationError, RecursionError, KeyError, AttributeError, TypeError):
            return CliResult(operation, stdout, stderr, code, error="invalid_output")
        return CliResult(operation, stdout, stderr, code, data=data)
