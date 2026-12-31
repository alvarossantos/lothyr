from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Self


@dataclass(slots=True)
class TransportReadResult:
    """Resultado de uma leitura no transporte."""

    data: bytes | None
    """Dados lidos, ou ``None`` quando o transporte foi fechado sem dados."""
    eof: bool = False
    """``True`` quando o processo encerrou o stdout (EOF inesperado ou normal)."""
    closed: bool = False
    """``True`` quando o transporte foi encerrado (close() foi chamado)."""


class Transport:
    """Objeto de transporte gerenciado pelo ``AgentManager``.

    Encapsula um ``asyncio.subprocess.Process`` e oferece operações
    controladas de leitura, escrita, consulta de estado e notificação
    de encerramento.

    O ``AgentManager`` permanece como único proprietário do subprocesso.
    Adapters recebem apenas uma referência a este objeto, nunca acesso
    direto ao ``Process`` nem a descritores de arquivo brutos.

    Notificações de saída inesperada são entregues por callbacks
    registrados via :meth:`on_exit`, sem depender de polling.
    """

    def __init__(
        self,
        process: asyncio.subprocess.Process,
        executable_path: str,
        started_at: float,
    ) -> None:
        self._process = process
        self._executable_path = executable_path
        self._started_at = started_at
        self._closed = False
        self._exit_notified = False
        self._closed_event = asyncio.Event()
        self._exit_observers: set[Callable[[int], Coroutine[None, None, None]]] = set()
        self._exit_task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()

    @property
    def pid(self) -> int | None:
        """PID do subprocesso, ou ``None`` se ainda não foi atribuído."""
        return self._process.pid

    @property
    def executable_path(self) -> str:
        """Caminho do executável que iniciou o subprocesso."""
        return self._executable_path

    @property
    def started_at(self) -> float:
        """Momento (loop time) em que o subprocesso foi iniciado."""
        return self._started_at

    @property
    def returncode(self) -> int | None:
        """Código de retorno do subprocesso, ou ``None`` se ainda está em execução."""
        return self._process.returncode

    def is_running(self) -> bool:
        """Retorna ``True`` se o subprocesso ainda está em execução."""
        return self._process.returncode is None and not self._closed

    async def read(self) -> TransportReadResult:
        """Lê uma linha de dados do stdout do subprocesso.

        Diferencia três situações:

        - Dados disponíveis: retorna ``TransportReadResult(data=bytes)``.
        - EOF (processo encerrou stdout): retorna ``TransportReadResult(eof=True)``.
        - Transporte fechado via :meth:`close`: retorna ``TransportReadResult(closed=True)``.

        Não faz polling: aguarda assincronamente por dados ou encerramento.
        Uma leitura pendente é liberada quando :meth:`close_channels` ou
        :meth:`close` é chamado.
        """
        async with self._lock:
            if self._closed:
                return TransportReadResult(data=None, closed=True)

            assert self._process.stdout is not None

        # Cria tarefas para a leitura e para o evento de fechamento,
        # permitindo cancelamento quando close_channels()/close() é chamado.
        read_task = asyncio.create_task(self._process.stdout.readline())
        close_task = asyncio.create_task(self._closed_event_task())

        try:
            await asyncio.wait(
                {read_task, close_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
        except asyncio.CancelledError:
            read_task.cancel()
            close_task.cancel()
            raise

        if read_task.done() and not read_task.cancelled():
            line = read_task.result()
            if line == b"":
                # EOF: stdout foi fechado pelo processo
                await self._process.wait()
                self._closed = True
                self._closed_event.set()
                await self._notify_exit(self._process.returncode)
                return TransportReadResult(data=None, eof=True)
            return TransportReadResult(data=line)

        # O transporte foi fechado enquanto a leitura estava pendente
        read_task.cancel()
        close_task.cancel()
        try:
            await read_task
        except asyncio.CancelledError:
            pass
        try:
            await close_task
        except asyncio.CancelledError:
            pass
        return TransportReadResult(data=None, closed=True)

    async def _closed_event_task(self) -> None:
        """Tarefa que aguarda o evento de fechamento do transporte."""
        await self._closed_event.wait()

    async def write(self, data: bytes) -> None:
        """Escreve dados no stdin do subprocesso.

        Trata ``drain()`` para evitar buffer overflow e erros de
        broken pipe quando o processo encerrou o stdin.
        """
        async with self._lock:
            if self._closed:
                raise ConnectionError("Transport is closed")
            assert self._process.stdin is not None
            self._process.stdin.write(data)
            try:
                await self._process.stdin.drain()
            except (ConnectionError, BrokenPipeError) as exc:
                # Processo encerrou o stdin; marca como fechado
                self._closed = True
                self._closed_event.set()
                await self._notify_exit(self._process.returncode)
                raise ConnectionError(
                    f"Transport write failed: broken pipe to {self._executable_path}"
                ) from exc

    def on_exit(
        self, callback: Callable[[int], Coroutine[None, None, None]]
    ) -> None:
        """Registra um observador para notificação de encerramento do processo.

        Múltiplos observadores podem ser registrados; todos são notificados
        quando o processo encerra (normalmente ou inesperadamente). Não há
        consumo exclusivo: cada observador recebe a notificação independentemente.
        """
        self._exit_observers.add(callback)
        self._ensure_exit_task()

    def remove_on_exit(
        self, callback: Callable[[int], Coroutine[None, None, None]]
    ) -> None:
        """Remove um observador previamente registrado via :meth:`on_exit`."""
        self._exit_observers.discard(callback)

    def _ensure_exit_task(self) -> None:
        """Inicia a tarefa de monitoramento de saída, se ainda não estiver ativa."""
        if self._exit_task is not None and not self._exit_task.done():
            return
        self._exit_task = asyncio.create_task(self._monitor_exit())

    async def _monitor_exit(self) -> None:
        """Aguarda o encerramento do processo e notifica todos os observadores."""
        try:
            returncode = await self._process.wait()
        except asyncio.CancelledError:
            return
        await self._notify_exit(returncode)

    async def _notify_exit(self, returncode: int | None) -> None:
        """Notifica todos os observadores registrados sobre o encerramento."""
        if self._exit_notified:
            return
        self._exit_notified = True
        observers = list(self._exit_observers)
        if not observers:
            return
        results = await asyncio.gather(
            *(cb(returncode) for cb in observers), return_exceptions=True
        )
        for result in results:
            if isinstance(result, Exception):
                # Falha em um observador não deve impedir os demais
                pass

    async def close_channels(self) -> None:
        """Encerra os canais de comunicação sem encerrar o subprocesso.

        Fecha stdin e stdout do subprocesso, sinalizando desconexão para
        qualquer leitura ou escrita pendente. Não envia SIGTERM nem SIGKILL:
        o encerramento do processo permanece sob responsabilidade exclusiva
        do ``AgentManager.stop()``.

        Pode ser chamado múltiplas vezes com segurança.
        """
        async with self._lock:
            if self._closed:
                return
            self._closed = True
            self._closed_event.set()

        # Fecha stdin para sinalizar EOF ao processo
        stdin = self._process.stdin
        if stdin is not None and not stdin.is_closing():
            try:
                stdin.close()
                await stdin.wait_closed()
            except (ConnectionError, BrokenPipeError, OSError):
                pass

        # Não é possível fechar stdout (StreamReader não tem close()).
        # Leituras pendentes de readline() serão resolvidas quando o
        # processo encerrar ou quando dados chegarem. O estado _closed
        # garante que novas chamadas de read() retornem imediatamente.

        # Aguarda o encerramento natural do processo (não o mata)
        if self._process.returncode is None:
            try:
                await asyncio.wait_for(self._process.wait(), timeout=5.0)
            except (TimeoutError, asyncio.CancelledError):
                pass

        # Notifica observadores sobre o encerramento
        returncode = self._process.returncode
        if returncode is not None:
            await self._notify_exit(returncode)

    async def close(self) -> None:
        """Encerra o transporte como context manager.

        Fecha apenas os canais de comunicação (``close_channels``). Não
        encerra o subprocesso: essa autoridade pertence exclusivamente ao
        ``AgentManager``.

        Pode ser chamado múltiplas vezes com segurança.
        """
        await self.close_channels()

    async def _terminate_process(self) -> None:
        """Encerra o subprocesso imediatamente (SIGKILL).

        Autoridade restrita ao ``AgentManager``. Não deve ser chamado
        diretamente por adapters.
        """
        if self._process.returncode is None:
            try:
                self._process.kill()
            except ProcessLookupError:
                pass
            try:
                await self._process.wait()
            except (ProcessLookupError, asyncio.CancelledError):
                pass

        # Notifica observadores (caso ainda não tenham sido notificados)
        returncode = self._process.returncode
        if returncode is not None and not self._exit_notified:
            await self._notify_exit(returncode)

    async def wait_closed(self) -> None:
        """Aguarda o transporte ser fechado (por close() ou encerramento do processo)."""
        await self._closed_event.wait()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close()
