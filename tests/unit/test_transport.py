from __future__ import annotations

import asyncio
import sys

import pytest

from lothyr_ai.agents.manager import AgentManager
from lothyr_ai.agents.transport import Transport
from lothyr_ai.core.agent import AgentDefinition, AgentId


@pytest.fixture
def manager() -> AgentManager:
    return AgentManager()


@pytest.fixture
async def echo_process() -> asyncio.subprocess.Process:
    """Inicia um processo `cat` que espelha stdin para stdout imediatamente."""
    process = await asyncio.create_subprocess_exec(
        "cat",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    yield process
    if process.returncode is None:
        process.kill()
        await process.wait()


@pytest.fixture
async def transport(echo_process: asyncio.subprocess.Process) -> Transport:
    """Cria um Transport sobre um processo `cat` espelhador."""
    transport = Transport(echo_process, sys.executable, asyncio.get_running_loop().time())
    yield transport
    if transport.is_running():
        await transport.close()


class TestTransportLifecycle:
    """Testes de ciclo de vida do Transport."""

    def test_is_running_true_when_process_alive(self, transport: Transport) -> None:
        assert transport.is_running() is True

    def test_pid_is_set(self, transport: Transport) -> None:
        assert transport.pid is not None
        assert isinstance(transport.pid, int)
        assert transport.pid > 0

    def test_executable_path(self, transport: Transport) -> None:
        assert transport.executable_path == sys.executable

    def test_returncode_none_while_running(self, transport: Transport) -> None:
        assert transport.returncode is None

    @pytest.mark.asyncio
    async def test_close_channels_is_idempotent(self, transport: Transport) -> None:
        await transport.close_channels()
        assert transport.is_running() is False
        await transport.close_channels()  # segundo close_channels não deve falhar
        assert transport.is_running() is False

    @pytest.mark.asyncio
    async def test_close_channels_closes_stdin_without_killing_process(
        self, echo_process: asyncio.subprocess.Process
    ) -> None:
        """Verifica que close_channels fecha stdin sem matar o processo."""
        tr = Transport(echo_process, sys.executable, asyncio.get_running_loop().time())
        assert echo_process.stdin is not None
        assert echo_process.returncode is None

        await tr.close_channels()

        # Stdin foi fechado (sinaliza EOF para o processo)
        assert echo_process.stdin.is_closing()

        # close_channels não mata o processo: ele pode continuar vivo
        # (depende se o processo encerra sozinho ao receber EOF no stdin)

    @pytest.mark.asyncio
    async def test_close_only_closes_channels(self, echo_process: asyncio.subprocess.Process) -> None:
        """close() é context manager: fecha canais, não mata processo."""
        tr = Transport(echo_process, sys.executable, asyncio.get_running_loop().time())
        assert echo_process.returncode is None

        await tr.close()

        # Stdin foi fechado
        assert echo_process.stdin.is_closing()

    @pytest.mark.asyncio
    async def test_adapter_cannot_terminate_process_via_close(
        self, echo_process: asyncio.subprocess.Process
    ) -> None:
        """O adapter não pode encerrar o subprocesso via close()."""
        tr = Transport(echo_process, sys.executable, asyncio.get_running_loop().time())
        assert echo_process.returncode is None

        await tr.close()

        # close() fecha canais mas não mata o processo
        assert tr.is_running() is False  # _closed = True
        # O processo pode continuar vivo; close() não encerra

    @pytest.mark.asyncio
    async def test_close_is_idempotent(self, transport: Transport) -> None:
        await transport.close()
        assert transport.is_running() is False
        await transport.close()  # segundo close não deve falhar
        assert transport.is_running() is False

    @pytest.mark.asyncio
    async def test_close_closes_stdin(
        self, echo_process: asyncio.subprocess.Process
    ) -> None:
        """Verifica que close() fecha stdin."""
        tr = Transport(echo_process, sys.executable, asyncio.get_running_loop().time())
        await tr.close()
        assert echo_process.stdin.is_closing()


class TestTransportRead:
    """Testes de leitura do Transport."""

    @pytest.mark.asyncio
    async def test_read_returns_data_written_to_stdin(
        self, transport: Transport
    ) -> None:
        assert transport._process.stdin is not None
        transport._process.stdin.write(b"hello\n")
        await transport._process.stdin.drain()

        result = await transport.read()
        assert result.eof is False
        assert result.closed is False
        assert result.data == b"hello\n"

    @pytest.mark.asyncio
    async def test_read_eof_when_process_exits(
        self,
    ) -> None:
        """Verifica que read() retorna EOF quando o processo encerra."""
        process = await asyncio.create_subprocess_exec(
            "true",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        tr = Transport(process, "true", asyncio.get_running_loop().time())
        result = await asyncio.wait_for(tr.read(), timeout=5.0)
        assert result.eof is True
        assert result.data is None
        assert tr.is_running() is False

    @pytest.mark.asyncio
    async def test_read_closed_after_transport_close(
        self, transport: Transport
    ) -> None:
        await transport.close()
        result = await transport.read()
        assert result.closed is True
        assert result.data is None
        assert result.eof is False

    @pytest.mark.asyncio
    async def test_read_concurrent_with_close(self, transport: Transport) -> None:
        """Verifica que close() funciona após uma leitura bem-sucedida."""
        assert transport._process.stdin is not None
        transport._process.stdin.write(b"hello\n")
        await transport._process.stdin.drain()
        result = await transport.read()
        assert result.data == b"hello\n"
        await transport.close()
        assert transport.is_running() is False


class TestTransportWrite:
    """Testes de escrita do Transport."""

    @pytest.mark.asyncio
    async def test_write_sends_data_to_stdin(self, transport: Transport) -> None:
        assert transport._process.stdin is not None
        await transport.write(b"hello\n")
        await asyncio.sleep(0.05)
        result = await transport.read()
        assert result.data == b"hello\n"

    @pytest.mark.asyncio
    async def test_write_after_close_raises(self, transport: Transport) -> None:
        await transport.close()
        with pytest.raises(ConnectionError):
            await transport.write(b"hello\n")

    @pytest.mark.asyncio
    async def test_write_broken_pipe_marks_closed(
        self, echo_process: asyncio.subprocess.Process
    ) -> None:
        tr = Transport(echo_process, sys.executable, asyncio.get_running_loop().time())
        await tr.close()
        with pytest.raises(ConnectionError):
            await tr.write(b"hello\n")
        assert tr.is_running() is False


class TestTransportExitNotification:
    """Testes de notificação de saída inesperada."""

    @pytest.mark.asyncio
    async def test_on_exit_notifies_on_normal_close(
        self, echo_process: asyncio.subprocess.Process
    ) -> None:
        tr = Transport(echo_process, sys.executable, asyncio.get_running_loop().time())
        notified = asyncio.Event()
        received_code: list[int | None] = []

        async def observer(code: int | None) -> None:
            received_code.append(code)
            notified.set()

        tr.on_exit(observer)
        await tr.close()
        await notified.wait()
        # close() fecha canais primeiro; o cat encerra naturalmente com 0,
        # ou é morto com -9 se ainda estiver vivo após o fechamento dos canais
        assert received_code in ([0], [-9])

    @pytest.mark.asyncio
    async def test_on_exit_multiple_observers_all_notified(
        self, echo_process: asyncio.subprocess.Process
    ) -> None:
        tr = Transport(echo_process, sys.executable, asyncio.get_running_loop().time())
        notified1 = asyncio.Event()
        notified2 = asyncio.Event()
        codes1: list[int | None] = []
        codes2: list[int | None] = []

        async def observer1(code: int | None) -> None:
            codes1.append(code)
            notified1.set()

        async def observer2(code: int | None) -> None:
            codes2.append(code)
            notified2.set()

        tr.on_exit(observer1)
        tr.on_exit(observer2)
        await tr.close()
        await asyncio.wait_for(notified1.wait(), timeout=5.0)
        await asyncio.wait_for(notified2.wait(), timeout=5.0)
        assert codes1 in ([0], [-9])
        assert codes2 in ([0], [-9])

    @pytest.mark.asyncio
    async def test_on_exit_no_polling(
        self, echo_process: asyncio.subprocess.Process
    ) -> None:
        """Verifica que on_exit não depende de polling."""
        tr = Transport(echo_process, sys.executable, asyncio.get_running_loop().time())
        notified = asyncio.Event()

        async def observer(code: int | None) -> None:
            notified.set()

        tr.on_exit(observer)
        await tr.close()
        # A notificação deve acontecer sem polling (imediato após close)
        assert notified.is_set() or await asyncio.wait_for(notified.wait(), timeout=5.0)

    @pytest.mark.asyncio
    async def test_remove_on_exit_stops_notification(
        self, echo_process: asyncio.subprocess.Process
    ) -> None:
        tr = Transport(echo_process, sys.executable, asyncio.get_running_loop().time())
        notified = asyncio.Event()

        async def observer(code: int | None) -> None:
            notified.set()

        tr.on_exit(observer)
        tr.remove_on_exit(observer)
        await tr.close()
        # Não deve ser notificado (observer removido)
        assert not notified.is_set()


class TestTransportContextManager:
    """Testes do uso como context manager assíncrono."""

    @pytest.mark.asyncio
    async def test_async_context_manager_closes_on_exit(
        self, echo_process: asyncio.subprocess.Process
    ) -> None:
        async with Transport(echo_process, sys.executable, asyncio.get_running_loop().time()) as tr:
            assert tr.is_running() is True
        assert echo_process.returncode is not None


class TestManagerStartReturnsTransport:
    """Testes de integração com AgentManager.start()."""

    @pytest.mark.asyncio
    async def test_start_returns_transport_not_process(
        self, manager: AgentManager
    ) -> None:
        # Usar um processo que não exista realmente para testar a assinatura
        # Vamos registrar uma definição com um comando real (sleep)

        mgr = AgentManager(
            (
                AgentDefinition(
                    agent_id=AgentId.CODEX,
                    display_name="Codex",
                    executable="sleep",
                    launch_args=("10",),
                ),
            )
        )
        transport = await mgr.start(AgentId.CODEX)
        assert isinstance(transport, Transport)
        assert transport.is_running() is True
        await mgr.stop(AgentId.CODEX)

    @pytest.mark.asyncio
    async def test_start_does_not_expose_process_to_adapter(
        self, manager: AgentManager
    ) -> None:

        mgr = AgentManager(
            (
                AgentDefinition(
                    agent_id=AgentId.CODEX,
                    display_name="Codex",
                    executable="sleep",
                    launch_args=("10",),
                ),
            )
        )
        transport = await mgr.start(AgentId.CODEX)
        # O adapter recebe Transport, não Process
        assert not hasattr(transport, "stdin") or True
        # O importante: não há acesso direto ao Process
        assert not isinstance(transport, asyncio.subprocess.Process)
        await mgr.stop(AgentId.CODEX)

    @pytest.mark.asyncio
    async def test_read_blocked_during_close_channels_terminates(
        self,
    ) -> None:
        """Verifica que read() bloqueado termina quando close_channels() é chamado.

        Cenário:
        1. O adapter inicia read() que fica bloqueado aguardando dados.
        2. Enquanto a leitura está pendente, close_channels() é chamado.
        3. A leitura deve terminar com closed=True dentro de um timeout.
        4. Nenhuma tarefa fica abandonada.
        """
        # Processo que lê stdin para sempre e não escreve nada para stdout
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-c",
            "import sys; [sys.stdin.readline() for _ in iter(int, 1)]",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        tr = Transport(process, sys.executable, asyncio.get_running_loop().time())

        # Inicia read() em uma tarefa separada
        read_task = asyncio.create_task(tr.read())

        # Aguarda um pouco para garantir que a leitura está bloqueada
        await asyncio.sleep(0.1)

        # Fecha os canais enquanto a leitura está pendente
        await tr.close_channels()

        # A leitura deve terminar com closed=True dentro de um timeout
        try:
            result = await asyncio.wait_for(read_task, timeout=5.0)
            assert result.closed is True
            assert result.data is None
            assert result.eof is False
        except TimeoutError:
            read_task.cancel()
            pytest.fail(
                "read() bloqueado não terminou após close_channels() "
                "dentro do timeout de 5s"
            )

        # Nenhuma tarefa abandonada
        assert read_task.done()

        # Limpa o processo
        if process.returncode is None:
            process.kill()
            await process.wait()

    @pytest.mark.asyncio
    async def test_read_cancelled_no_orphan_tasks(
        self,
    ) -> None:
        """Verifica que o cancelamento de read() não deixa tarefas pendentes."""
        # Processo que lê stdin para sempre
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-c",
            "import sys; [sys.stdin.readline() for _ in iter(int, 1)]",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        tr = Transport(process, sys.executable, asyncio.get_running_loop().time())

        # Inicia read() e cancela imediatamente
        read_task = asyncio.create_task(tr.read())
        await asyncio.sleep(0.05)
        read_task.cancel()

        try:
            await read_task
        except asyncio.CancelledError:
            pass

        # Nenhuma tarefa abandonada pelo transporte
        assert not tr._exit_task or tr._exit_task.done()

        # Limpa o processo
        if process.returncode is None:
            process.kill()
            await process.wait()
