import sys

import pytest

from lothyr_ai.agents.manager import AgentAlreadyRunningError, AgentManager
from lothyr_ai.core.agent import AgentDefinition, AgentId, AgentState


def test_discover_python_executable():
    manager = AgentManager((
        AgentDefinition(
            agent_id=AgentId.CODEX,
            display_name="Test Agent",
            executable=sys.executable,
        ),
    ))
    status = manager.discover()[0]
    assert status.state == AgentState.AVAILABLE
    assert status.executable_path is not None


@pytest.mark.asyncio
async def test_start_and_stop_managed_process():
    manager = AgentManager((
        AgentDefinition(
            agent_id=AgentId.CODEX,
            display_name="Test Agent",
            executable=sys.executable,
            launch_args=("-c", "import time; time.sleep(30)"),
            version_args=("-V",),
        ),
    ))
    manager.discover()
    process = await manager.start(AgentId.CODEX)
    assert process.returncode is None
    assert manager.status(AgentId.CODEX).state == AgentState.RUNNING
    with pytest.raises(AgentAlreadyRunningError):
        await manager.start(AgentId.CODEX)
    await manager.stop(AgentId.CODEX)
    assert process.returncode is not None
    assert manager.status(AgentId.CODEX).state == AgentState.AVAILABLE


@pytest.mark.asyncio
async def test_version_command():
    manager = AgentManager((
        AgentDefinition(
            agent_id=AgentId.CODEX,
            display_name="Python",
            executable=sys.executable,
            version_args=("-V",),
        ),
    ))
    manager.discover()
    version = await manager.get_version(AgentId.CODEX)
    assert version and "Python" in version
