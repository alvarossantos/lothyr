from nexus_ai.core.agent import AgentDefinition, AgentId


DEFAULT_AGENT_DEFINITIONS = (
    AgentDefinition(
        agent_id=AgentId.CODEX,
        display_name="Codex",
        executable="codex",
        launch_args=("app-server", "--stdio"),
    ),
    AgentDefinition(
        agent_id=AgentId.OPENCODE,
        display_name="OpenCode",
        executable="opencode",
        launch_args=("acp",),
    ),
    AgentDefinition(
        agent_id=AgentId.ANTIGRAVITY,
        display_name="Antigravity",
        executable="agy",
        launch_args=("acp",),
    ),
    # Hermes launch command intentionally omitted until its installed entrypoint
    # and gateway lifecycle are inspected and homologated.
)
