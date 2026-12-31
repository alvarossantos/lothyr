from lothyr_ai.core.agent import AgentDefinition, AgentId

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
    # Hermes launch command intentionally omitted: Hermes runs as a standalone
    # gateway/daemon (hermes-gateway.service, systemctl --user) with its own
    # lifecycle (proxy, gateway, codex-runtime, desktop). It is NOT an ACP
    # subprocess managed by AgentManager. Registering it here as an
    # AgentDefinition would create an artificial lifecycle coupling. If
    # hermes-acp becomes relevant on demand, it should enter as a dedicated
    # bridge/client, not as an AgentManager-managed subprocess.
)
