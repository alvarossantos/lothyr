from __future__ import annotations

import asyncio
import os
import shutil
import signal
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from lothyr_ai.agents.transport import Transport
from lothyr_ai.core.agent import AgentDefinition, AgentId, AgentState, AgentStatus


class AgentManagerError(RuntimeError):
    pass


class AgentNotRegisteredError(AgentManagerError):
    pass


class AgentUnavailableError(AgentManagerError):
    pass


class AgentAlreadyRunningError(AgentManagerError):
    pass


@dataclass(slots=True)
class ManagedProcess:
    process: asyncio.subprocess.Process
    executable_path: str
    started_at: float


class AgentManager:
    """Discovers configured agents and manages their child-process lifecycle."""

    def __init__(self, definitions: tuple[AgentDefinition, ...] = ()) -> None:
        self._definitions: dict[AgentId, AgentDefinition] = {}
        self._paths: dict[AgentId, str | None] = {}
        self._processes: dict[AgentId, ManagedProcess] = {}
        self._errors: dict[AgentId, str] = {}
        for definition in definitions:
            self.register(definition)

    def register(self, definition: AgentDefinition) -> None:
        if definition.agent_id in self._definitions:
            raise AgentManagerError(f"Agent already registered: {definition.agent_id.value}")
        self._definitions[definition.agent_id] = definition
        self._paths[definition.agent_id] = None

    @property
    def registered_agents(self) -> tuple[AgentId, ...]:
        return tuple(self._definitions)

    def discover(self, agent_id: AgentId | None = None) -> tuple[AgentStatus, ...]:
        ids = (agent_id,) if agent_id is not None else tuple(self._definitions)
        statuses = []
        for current_id in ids:
            definition = self._require_definition(current_id)
            path = shutil.which(definition.executable)
            self._paths[current_id] = path
            running = (
                current_id in self._processes
                and self._processes[current_id].process.returncode is None
            )
            state = AgentState.RUNNING if running else (
                AgentState.AVAILABLE if path else AgentState.UNAVAILABLE
            )
            statuses.append(self._status(current_id, state, path))
        return tuple(statuses)

    async def get_version(self, agent_id: AgentId, timeout: float = 5.0) -> str | None:
        definition = self._require_definition(agent_id)
        executable = self._paths.get(agent_id) or shutil.which(definition.executable)
        if executable is None:
            raise AgentUnavailableError(f"Executable not found: {definition.executable}")
        process = await asyncio.create_subprocess_exec(
            executable,
            *definition.version_args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env={**os.environ, **definition.environment},
        )
        try:
            output, _ = await asyncio.wait_for(process.communicate(), timeout=timeout)
        except TimeoutError:
            process.kill()
            await process.wait()
            raise AgentManagerError(f"Version command timed out for {agent_id.value}") from None
        text = output.decode("utf-8", errors="replace").strip()
        if process.returncode != 0:
            raise AgentManagerError(
                f"Version command failed for {agent_id.value} "
                f"(exit={process.returncode}): {text[:300]}"
            )
        return text.splitlines()[0] if text else None

    async def start(
        self,
        agent_id: AgentId,
        *,
        extra_args: tuple[str, ...] = (),
        environment: Mapping[str, str] | None = None,
        cwd: str | Path | None = None,
    ) -> Transport:
        definition = self._require_definition(agent_id)
        existing = self._processes.get(agent_id)
        if existing and existing.process.returncode is None:
            raise AgentAlreadyRunningError(f"{agent_id.value} is already running")
        executable = self._paths.get(agent_id) or shutil.which(definition.executable)
        if executable is None:
            self._errors[agent_id] = f"Executable not found: {definition.executable}"
            raise AgentUnavailableError(self._errors[agent_id])
        env = {**os.environ, **definition.environment, **(environment or {})}
        try:
            process = await asyncio.create_subprocess_exec(
                executable,
                *definition.launch_args,
                *extra_args,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(cwd) if cwd is not None else None,
                env=env,
                start_new_session=(os.name == "posix"),
            )
        except OSError as exc:
            self._errors[agent_id] = str(exc)
            raise AgentManagerError(f"Could not start {agent_id.value}: {exc}") from exc
        loop = asyncio.get_running_loop()
        self._processes[agent_id] = ManagedProcess(process, executable, loop.time())
        self._errors.pop(agent_id, None)
        return Transport(process, executable, loop.time())

    async def stop(self, agent_id: AgentId, timeout: float = 5.0) -> None:
        self._require_definition(agent_id)
        managed = self._processes.get(agent_id)
        if managed is None or managed.process.returncode is not None:
            return
        process = managed.process
        try:
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGTERM)
            else:
                process.terminate()
            await asyncio.wait_for(process.wait(), timeout=timeout)
        except TimeoutError:
            if os.name == "posix":
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                process.kill()
            await process.wait()
        finally:
            self._processes.pop(agent_id, None)

    async def stop_all(self, timeout: float = 5.0) -> None:
        for agent_id in tuple(self._processes):
            await self.stop(agent_id, timeout=timeout)

    def status(self, agent_id: AgentId) -> AgentStatus:
        self._require_definition(agent_id)
        managed = self._processes.get(agent_id)
        if managed and managed.process.returncode is None:
            return self._status(agent_id, AgentState.RUNNING, managed.executable_path)
        if agent_id in self._errors:
            return self._status(agent_id, AgentState.FAILED, error=self._errors[agent_id])
        path = self._paths.get(agent_id)
        return self._status(
            agent_id,
            AgentState.AVAILABLE if path else AgentState.UNAVAILABLE,
            path,
        )

    def statuses(self) -> tuple[AgentStatus, ...]:
        return tuple(self.status(agent_id) for agent_id in self._definitions)

    def _require_definition(self, agent_id: AgentId) -> AgentDefinition:
        try:
            return self._definitions[agent_id]
        except KeyError:
            raise AgentNotRegisteredError(f"Agent not registered: {agent_id.value}") from None

    def _status(
        self,
        agent_id: AgentId,
        state: AgentState,
        executable_path: str | None = None,
        error: str | None = None,
    ) -> AgentStatus:
        definition = self._definitions[agent_id]
        managed = self._processes.get(agent_id)
        process = managed.process if managed else None
        return AgentStatus(
            agent_id=agent_id,
            display_name=definition.display_name,
            state=state,
            executable_path=executable_path or (managed.executable_path if managed else None),
            pid=process.pid if process and process.returncode is None else None,
            error=error or self._errors.get(agent_id),
        )
