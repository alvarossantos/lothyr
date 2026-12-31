"""Rich TUI interface for LOTHYR inspired by the Figma terminal layout."""

from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID

from rich.markup import escape
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Input, Static

from lothyr_ai.core.errors import AgentError

if TYPE_CHECKING:
    from lothyr_ai.agents.contracts import AgentAdapter
    from lothyr_ai.context.runtime import KnowledgeRuntime
    from lothyr_ai.orchestration.context_service import ContextOrchestrator


@dataclass(frozen=True, slots=True)
class ThemePalette:
    """Color tokens for the LOTHYR TUI."""

    name: str
    bg: str
    panel_bg: str
    border: str
    fg: str
    muted: str
    accent: str
    success: str
    warning: str
    info: str
    error: str


THEMES: dict[str, ThemePalette] = {
    "shell": ThemePalette(
        name="shell",
        bg="transparent",
        panel_bg="transparent",
        border="ansi_bright_black",
        fg="ansi_default",
        muted="ansi_bright_black",
        accent="ansi_magenta",
        success="ansi_green",
        warning="ansi_yellow",
        info="ansi_blue",
        error="ansi_red",
    ),
    "figma-dark": ThemePalette(
        name="figma-dark",
        bg="#16151f",
        panel_bg="#1a1924",
        border="#3b384d",
        fg="#dcd9eb",
        muted="#78738e",
        accent="#b4a7f5",
        success="#8ad8a3",
        warning="#e5c07b",
        info="#7aa2f7",
        error="#e06c75",
    ),
    "tokyo-night": ThemePalette(
        name="tokyo-night",
        bg="#1a1b26",
        panel_bg="#1f2335",
        border="#3b4261",
        fg="#c0caf5",
        muted="#565f89",
        accent="#bb9af7",
        success="#9ece6a",
        warning="#e0af68",
        info="#7aa2f7",
        error="#f7768e",
    ),
    "catppuccin-mocha": ThemePalette(
        name="catppuccin-mocha",
        bg="#1e1e2e",
        panel_bg="#181825",
        border="#45475a",
        fg="#cdd6f4",
        muted="#6c7086",
        accent="#cba6f7",
        success="#a6e3a1",
        warning="#f9e2af",
        info="#89b4fa",
        error="#f38ba8",
    ),
    "nord": ThemePalette(
        name="nord",
        bg="#2e3440",
        panel_bg="#3b4252",
        border="#4c566a",
        fg="#eceff4",
        muted="#81a1c1",
        accent="#b48ead",
        success="#a3be8c",
        warning="#ebcb8b",
        info="#88c0d0",
        error="#bf616a",
    ),
}

THEME_ORDER = tuple(THEMES.keys())


def _ui_config_path() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "lothyr" / "ui.json"


def load_saved_theme(default: str = "shell") -> str:
    path = _ui_config_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        theme = data.get("theme")
        if isinstance(theme, str) and theme in THEMES:
            return theme
    except (OSError, ValueError, TypeError):
        pass
    return default if default in THEMES else "shell"


def save_theme(theme_name: str) -> None:
    if theme_name not in THEMES:
        return
    path = _ui_config_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        data: dict[str, object] = {}
        if path.exists():
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        data["theme"] = theme_name
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, TypeError):
        pass


def _render_context_bar(pct: int, width: int = 8, accent: str = "ansi_magenta") -> str:
    clamped = max(0, min(100, pct))
    filled = round((clamped / 100) * width)
    empty = width - filled
    return f"[{accent}]{'█' * filled}[/]{'·' * empty}"


class LothyrTUI(App[None]):
    """Three-column TUI layout matching the LOTHYR Figma design."""

    CSS = """
    Screen {
        layout: vertical;
        padding: 0 1;
    }

    Static {
        background: transparent;
    }

    #top-bar {
        height: 1;
        width: 100%;
        padding: 0 1;
        background: transparent;
    }

    #main-grid {
        height: 1fr;
        width: 100%;
    }

    .panel {
        border: solid #3b384d;
        padding: 0 1;
    }

    #left-col {
        width: 22%;
        min-width: 22;
        height: 100%;
    }

    #center-col {
        width: 1fr;
        height: 100%;
    }

    #right-col {
        width: 22%;
        min-width: 22;
        height: 100%;
    }

    #chat-header {
        height: 1;
        margin-bottom: 1;
    }

    #chat-scroll {
        height: 1fr;
        background: transparent;
        scrollbar-size-vertical: 1;
        scrollbar-background: transparent;
        scrollbar-color: #3b384d;
        scrollbar-color-hover: #78738e;
        scrollbar-color-active: #b4a7f5;
    }

    #chat-log {
        width: 100%;
    }

    #input-wrap {
        height: 3;
        width: 100%;
        border: solid #3b384d;
        margin-top: 0;
        padding: 0 1;
    }

    #prompt-input {
        border: none;
        background: transparent;
        width: 100%;
        padding: 0;
    }

    #footer-bar {
        height: 1;
        width: 100%;
        padding: 0 1;
    }
    """

    BINDINGS = (
        Binding("escape", "cancel_turn", "parar", show=False),
        Binding("f2", "show_memory", "memória", show=False),
        Binding("f3", "cycle_theme", "tema", show=False),
        Binding("ctrl+c", "quit", "sair", show=False),
    )

    def __init__(
        self,
        runtime: KnowledgeRuntime | None = None,
        orchestrator: ContextOrchestrator | None = None,
        *,
        adapter: AgentAdapter | None = None,
        session_id: UUID | None = None,
        agent_label: str = "local-preview",
        session_title: str = "Sessão Principal",
        theme_name: str | None = None,
    ) -> None:
        super().__init__()
        self._runtime = runtime
        self._orchestrator = orchestrator
        self._adapter = adapter
        self._session_id = session_id
        self._agent_label = agent_label
        self._session_title = session_title
        chosen = theme_name if theme_name in THEMES else load_saved_theme()
        self._theme_name = chosen
        self._active_task: asyncio.Task[None] | None = None
        self._context_pct = 0
        self._last_sources: list[str] = []
        self._transcript: list[str] = []

    @property
    def palette(self) -> ThemePalette:
        return THEMES[self._theme_name]

    def compose(self) -> ComposeResult:
        yield Static("", id="top-bar")
        with Horizontal(id="main-grid"):
            with Vertical(id="left-col", classes="panel"):
                yield Static("", id="sessions-box")
                yield Static("", id="providers-box")
            with Vertical(id="center-col", classes="panel"):
                yield Static("", id="chat-header")
                with VerticalScroll(id="chat-scroll"):
                    yield Static("", id="chat-log")
            with Vertical(id="right-col", classes="panel"):
                yield Static("", id="agents-box")
                yield Static("", id="files-box")
        with Horizontal(id="input-wrap"):
            yield Input(
                placeholder="› Peça algo... @agente  /comando",
                id="prompt-input",
            )
        yield Static("", id="footer-bar")

    def on_mount(self) -> None:
        self._apply_theme_colors()
        self._refresh_chrome()
        self._append_system("LOTHYR TUI iniciada. Digite /help para comandos ou F3 para trocar o tema.")
        self.query_one("#prompt-input", Input).focus()

    def _apply_theme_colors(self) -> None:
        p = self.palette
        self.screen.styles.background = p.bg
        self.screen.styles.color = p.fg
        for panel in self.query(".panel"):
            panel.styles.background = p.panel_bg
            panel.styles.border = ("solid", p.border)
        input_wrap = self.query_one("#input-wrap")
        input_wrap.styles.background = p.panel_bg
        input_wrap.styles.border = ("solid", p.border)
        chat_scroll = self.query_one("#chat-scroll")
        chat_scroll.styles.scrollbar_color = p.border
        chat_scroll.styles.scrollbar_color_hover = p.muted
        chat_scroll.styles.scrollbar_color_active = p.accent

    def _refresh_chrome(self) -> None:
        p = self.palette
        cwd = str(Path.cwd()).replace(str(Path.home()), "~")
        bar = _render_context_bar(self._context_pct, accent=p.accent)

        top = (
            f"[bold {p.accent}]lothyr[/] · [{p.muted}]{cwd}[/] · "
            f"{self._agent_label} · ctx {bar} {self._context_pct}% · "
            f"[{p.muted}]{self._theme_name}[/]"
        )
        self.query_one("#top-bar", Static).update(top)

        sessions = (
            f"[{p.muted}]SESSÕES[/]\n"
            f"[{p.success}]▸ {self._session_title}[/]\n"
            f"[{p.muted}]  Pesquisa de libs[/]\n"
            f"[{p.warning}]  Revisar PR  ![/]\n"
        )
        self.query_one("#sessions-box", Static).update(sessions)

        agent_status = p.success if self._adapter is not None else p.warning
        providers = (
            f"\n[{p.muted}]PROVIDERS[/]\n"
            f"[{agent_status}]●[/] {self._agent_label}\n"
            f"[{p.success}]●[/] Vault XDG\n"
            f"[{p.muted}]●[/] Ollama\n"
        )
        self.query_one("#providers-box", Static).update(providers)

        self.query_one("#chat-header", Static).update(
            f"[{p.muted}]CHAT  ·  {self._session_title}[/]"
        )

        agents_tree = (
            f"[{p.muted}]AGENTES[/]\n"
            f"[{p.accent}]Principal[/]\n"
            f"[{p.muted}]├─[/] [{p.success}]✓[/] Contexto\n"
            f"[{p.muted}]├─[/] [{p.info}]●[/] {self._agent_label}\n"
            f"[{p.muted}]└─[/] [{p.muted}]○[/] Revisor\n"
        )
        self.query_one("#agents-box", Static).update(agents_tree)

        if self._last_sources:
            src_lines = "\n".join(f"[{p.fg}]{src}[/]" for src in self._last_sources)
        else:
            src_lines = f"[{p.muted}](nenhuma nota usada)[/]"
        self.query_one("#files-box", Static).update(f"\n[{p.muted}]ARQUIVOS[/]\n{src_lines}\n")

        footer = (
            f"[{p.muted}]Enter enviar · Esc parar · ^D diff · ^K buscar · "
            f"^T term · F2 mem · F3 tema · ^C sair[/]"
        )
        self.query_one("#footer-bar", Static).update(footer)

    def _render_log(self) -> None:
        self.query_one("#chat-log", Static).update("\n".join(self._transcript))
        self.query_one("#chat-scroll", VerticalScroll).scroll_end(animate=False)

    def _append_system(self, text: str) -> None:
        p = self.palette
        self._transcript.append(f"[{p.muted}]{text}[/]")
        self._render_log()

    def _append_user(self, text: str) -> None:
        p = self.palette
        self._transcript.append(f"\n[bold]você[/] [{p.muted}]›[/] {escape(text)}")
        self._render_log()

    def action_cycle_theme(self) -> None:
        idx = THEME_ORDER.index(self._theme_name)
        self._theme_name = THEME_ORDER[(idx + 1) % len(THEME_ORDER)]
        save_theme(self._theme_name)
        self._apply_theme_colors()
        self._refresh_chrome()
        self._append_system(f"Tema alterado para: {self._theme_name}")

    def action_show_memory(self) -> None:
        if self._runtime is None:
            self._append_system("Vault não inicializado nesta sessão.")
            return
        notes = self._runtime.store.list_notes()
        if not notes:
            self._append_system("Vault vazio.")
            return
        names = ", ".join(note.path for note in notes)
        self._append_system(f"Notas no vault ({len(notes)}): {names}")

    def action_cancel_turn(self) -> None:
        if self._active_task is not None and not self._active_task.done():
            self._active_task.cancel()
        else:
            self._append_system("Nenhum turno ativo para cancelar.")

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        raw = event.value.strip()
        event.input.value = ""
        if not raw:
            return

        if raw.startswith("/"):
            await self._handle_command(raw)
            return

        if self._active_task is not None and not self._active_task.done():
            self._append_system("Aguarde o turno atual terminar ou pressione Esc para cancelar.")
            return

        self._append_user(raw)
        self._active_task = asyncio.create_task(self._run_turn(raw))

    async def _handle_command(self, cmd: str) -> None:
        parts = cmd.split(maxsplit=1)
        name = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""

        if name in ("/quit", "/exit", "/sair"):
            self.exit()
        elif name == "/help":
            self._append_system(
                "Comandos: /theme [nome]  /notes  /clear  /quit\n"
                f"Temas disponíveis: {', '.join(THEME_ORDER)}"
            )
        elif name == "/theme":
            if not arg:
                self.action_cycle_theme()
            elif arg in THEMES:
                self._theme_name = arg
                save_theme(self._theme_name)
                self._apply_theme_colors()
                self._refresh_chrome()
                self._append_system(f"Tema alterado para: {self._theme_name}")
            else:
                self._append_system(
                    f"Tema '{arg}' não encontrado. Opções: {', '.join(THEME_ORDER)}"
                )
        elif name == "/notes":
            self.action_show_memory()
        elif name == "/clear":
            self._transcript.clear()
            self._render_log()
        else:
            self._append_system(f"Comando desconhecido: {name}. Use /help.")

    async def _run_turn(self, query: str) -> None:
        p = self.palette
        if self._orchestrator is None or self._adapter is None or self._session_id is None:
            self._transcript.append(
                f"[{p.accent}]{self._agent_label}[/] [{p.muted}]›[/] "
                f"[{p.warning}](preview sem agente conectado — digite /help ou F3)[/]"
            )
            self._render_log()
            return

        enriched = self._orchestrator.build_context(query)
        self._last_sources = [src.path for src in enriched.sources]
        self._context_pct = min(99, max(4, round(len(enriched.prompt) / 160)))
        self._refresh_chrome()

        prefix = f"[{p.accent}]{self._agent_label}[/] [{p.muted}]›[/] "
        self._transcript.append(f"{prefix}[{p.muted}]● pensando...[/]")
        msg_idx = len(self._transcript) - 1
        self._render_log()

        chunks: list[str] = []
        done = asyncio.Event()
        stream_fn = getattr(self._adapter, "stream_events", None)

        async def _consume() -> None:
            if not callable(stream_fn):
                return
            async for ev in stream_fn(self._session_id):
                ev_type = getattr(ev, "native_event_type", "")
                payload = getattr(ev, "native_payload", None) or {}
                if ev_type == "item/agentMessage/delta":
                    delta = payload.get("delta")
                    if isinstance(delta, str) and delta:
                        chunks.append(delta)
                        self._transcript[msg_idx] = f"{prefix}{escape(''.join(chunks))}"
                        self._render_log()
                elif ev_type == "turn/completed":
                    done.set()
                    break

        stream_task = asyncio.create_task(_consume()) if callable(stream_fn) else None
        try:
            response, _ = await self._orchestrator.send_with_context(
                self._adapter, query, self._session_id
            )
            content = getattr(response, "content", "")
            if content:
                self._transcript[msg_idx] = f"{prefix}{escape(content)}"
                self._render_log()
                return

            if stream_task is not None:
                try:
                    await asyncio.wait_for(done.wait(), timeout=60.0)
                except TimeoutError:
                    pass
            if not chunks:
                self._transcript[msg_idx] = f"{prefix}[{p.muted}](sem resposta do agente)[/]"
                self._render_log()
        except asyncio.CancelledError:
            cancel_fn = getattr(self._adapter, "cancel", None)
            if callable(cancel_fn):
                try:
                    await cancel_fn(self._session_id)
                except (AgentError, OSError, RuntimeError) as exc:
                    self._append_system(f"[aviso: falha ao cancelar turno: {exc}]")
            self._transcript[msg_idx] = (
                rf"{prefix}{escape(''.join(chunks))} [{p.warning}]\[turno cancelado][/]"
            )
            self._render_log()
        finally:
            if stream_task is not None and not stream_task.done():
                stream_task.cancel()
                try:
                    await stream_task
                except asyncio.CancelledError:
                    pass


def run_tui_preview(theme_name: str | None = None) -> None:
    """Launch the TUI directly in preview mode with the local vault attached."""
    from lothyr_ai.context.runtime import open_knowledge_runtime
    from lothyr_ai.orchestration.context_service import ContextOrchestrator

    with open_knowledge_runtime() as runtime:
        orch = ContextOrchestrator(runtime.store)
        app = LothyrTUI(runtime, orch, theme_name=theme_name)
        app.run()
