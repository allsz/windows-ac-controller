"""
thinq_client.py - Cliente assincrono persistente para a LG ThinQ Connect API.

Uma unica thread de rede com event loop proprio e uma unica ClientSession (conexao HTTPS
reaproveitada) atendem todas as chamadas. Isso substitui o modelo anterior de "uma QThread +
event loop + sessao + leitura do cofre DPAPI por clique".

Comandos passam por uma fila unica (um comando por vez, na ordem dos cliques). Enquanto um comando
esta em voo, cliques repetidos na mesma configuracao (ex.: modo Cool -> Heat -> Fan) substituem o
pedido ainda nao enviado, entao o aparelho recebe so o ultimo valor em vez de uma viagem a nuvem por
clique. Consultas de status correm em paralelo e nunca atrasam um comando: um status pedido antes de
um comando mais novo e descartado (ver _command_generation).
Os resultados voltam a thread da interface por sinais Qt (conexao enfileirada automatica).
"""

import asyncio
from collections import OrderedDict
import functools
import itertools
import threading
from typing import Optional

from PySide6 import QtCore

import credentials_backend

REQUEST_TIMEOUT_SECONDS = 15
# Mantem a conexao HTTPS aberta entre aberturas do painel (padrao do aiohttp e 15 s), evitando
# um novo handshake TCP+TLS com a nuvem LG no primeiro clique.
KEEPALIVE_SECONDS = 120


class NotConfiguredError(Exception):
    """Nao ha token PAT / device_id configurados."""


class ValidationError(Exception):
    """Falha ao validar credenciais; a mensagem ja vem pronta para o usuario."""


def _extract_ac_devices(devices: list) -> list:
    """Filtra os ar-condicionados da lista da conta (ou usa o primeiro aparelho, se nao houver)."""
    ac_list = []
    for d in devices:
        info = d.get("deviceInfo", {})
        d_type = str(info.get("deviceType", d.get("deviceType", ""))).upper()
        if "AIR_CONDITIONER" in d_type or "AC" in d_type:
            ac_list.append({
                "deviceId": d.get("deviceId"),
                "alias": info.get("alias", d.get("alias", "Ar Condicionado LG")),
                "model": info.get("modelName", d.get("modelName", "Dual Inverter Voice")),
            })
    if not ac_list and devices:
        first = devices[0]
        info = first.get("deviceInfo", {})
        ac_list.append({
            "deviceId": first.get("deviceId"),
            "alias": info.get("alias", "Dispositivo LG"),
            "model": info.get("modelName", "Modelo ThinQ"),
        })
    return ac_list


def _describe_validation_error(e: BaseException) -> str:
    err_str = str(e)
    low = err_str.lower()
    if "401" in err_str or "unauthorized" in low:
        return "Token de Acesso (PAT) inválido ou expirado. Gere um novo token no portal ThinQ Connect."
    if "403" in err_str or "forbidden" in low:
        return "Acesso negado. Verifique se o código do país (ex: BR) corresponde à região da sua conta."
    if isinstance(e, asyncio.TimeoutError) or "timeout" in low:
        return "Tempo limite esgotado ao contatar os servidores da LG. Verifique sua conexão com a internet."
    if "connection" in low or "cannot connect" in low:
        return "Não foi possível falar com os servidores da LG. Verifique sua conexão com a internet."
    return f"Falha na comunicação com a API LG: {err_str or type(e).__name__}"


class ThinQClient(QtCore.QObject):
    status_updated = QtCore.Signal(dict)
    status_failed = QtCore.Signal()
    status_stale = QtCore.Signal()  # status descartado por ser mais antigo que um comando do usuario
    command_finished = QtCore.Signal(bool, str)
    # (id do pedido, sucesso, lista de aparelhos ou mensagem de erro)
    validation_finished = QtCore.Signal(int, bool, object)

    def __init__(self, env_dir: Optional[str] = None, parent=None):
        super().__init__(parent)
        self._env_dir = env_dir
        self._start_lock = threading.Lock()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._api_lock: Optional[asyncio.Lock] = None
        # Comandos aguardando envio, por chave de topo do payload (so vive no event loop de rede)
        self._pending: "OrderedDict[str, dict]" = OrderedDict()
        self._worker: Optional[asyncio.Task] = None
        self._session = None
        self._api = None
        self._api_key = None
        self._closed = False
        # Incrementa a cada comando enviado; um status pedido antes de um comando mais novo e descartado
        self._command_generation = 0
        self._validation_ids = itertools.count(1)

    # ------------------------------------------------------------------
    # API publica (chamada da thread da interface)
    # ------------------------------------------------------------------
    def get_status(self) -> None:
        callback = functools.partial(self._on_status_done, self._command_generation)
        self._submit(self._fetch_status(), callback)

    def send_command(self, payload: dict) -> None:
        self._command_generation += 1
        loop = self._ensure_loop()
        if loop is None:
            return
        loop.call_soon_threadsafe(self._enqueue_command, payload)

    def validate_credentials(self, pat: str, country: str, client_id: str) -> int:
        """Testa credenciais ainda nao salvas listando os aparelhos da conta.

        Usa uma sessao HTTP propria e temporaria (as credenciais salvas nao sao tocadas).
        Retorna o id do pedido, que volta em validation_finished.
        """
        request_id = next(self._validation_ids)
        callback = functools.partial(self._on_validation_done, request_id)
        self._submit(self._validate(pat, country, client_id), callback)
        return request_id

    def close(self) -> None:
        """Encerra a thread de rede e fecha a sessao HTTP."""
        with self._start_lock:
            self._closed = True
            loop, thread = self._loop, self._thread
        if loop is None:
            return
        loop.call_soon_threadsafe(loop.stop)
        if thread is not None:
            thread.join(timeout=1.0)

    # ------------------------------------------------------------------
    # Infraestrutura do event loop
    # ------------------------------------------------------------------
    def _ensure_loop(self) -> Optional[asyncio.AbstractEventLoop]:
        with self._start_lock:
            if self._closed:
                return None
            if self._loop is not None:
                return self._loop

            loop = asyncio.new_event_loop()
            self._api_lock = asyncio.Lock()

            def runner():
                asyncio.set_event_loop(loop)
                try:
                    loop.run_forever()
                    pending = asyncio.all_tasks(loop)
                    for task in pending:
                        task.cancel()
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                    loop.run_until_complete(self._drop_api())
                finally:
                    loop.close()

            self._loop = loop
            self._thread = threading.Thread(target=runner, name="thinq-client", daemon=True)
            self._thread.start()
            return loop

    def _submit(self, coro, callback) -> None:
        loop = self._ensure_loop()
        if loop is None:
            coro.close()
            return
        fut = asyncio.run_coroutine_threadsafe(coro, loop)
        fut.add_done_callback(callback)

    async def _drop_api(self) -> None:
        session, self._session, self._api, self._api_key = self._session, None, None, None
        if session is not None:
            await session.close()

    async def _get_api(self):
        """Retorna (api, device_id), recriando a sessao apenas quando as credenciais mudam."""
        creds = credentials_backend.resolve_credentials(self._env_dir)
        if not creds:
            raise NotConfiguredError("Credenciais LG ThinQ nao configuradas")

        async with self._api_lock:
            return await self._get_api_locked(creds)

    async def _get_api_locked(self, creds):
        key = (creds["pat"], creds.get("country", "BR"), creds.get("client_id", "windows_ac_tray_app"))
        if self._api is None or key != self._api_key:
            from aiohttp import ClientSession, ClientTimeout, TCPConnector
            from thinqconnect import ThinQApi

            await self._drop_api()
            self._session = ClientSession(
                timeout=ClientTimeout(total=REQUEST_TIMEOUT_SECONDS),
                connector=TCPConnector(keepalive_timeout=KEEPALIVE_SECONDS),
            )
            self._api = ThinQApi(
                session=self._session,
                access_token=key[0],
                country_code=key[1],
                client_id=key[2],
            )
            self._api_key = key
        return self._api, creds["device_id"]

    # ------------------------------------------------------------------
    # Operacoes (executam no event loop de rede)
    # ------------------------------------------------------------------
    async def _fetch_status(self):
        api, device_id = await self._get_api()
        res = await api.async_get_device_status(device_id)
        return res.body if hasattr(res, "body") else res

    def _enqueue_command(self, payload: dict) -> None:
        """Roda no event loop. Um novo valor para a mesma configuracao substitui o que ainda nao saiu."""
        if self._closed:
            return
        key = next(iter(payload), "")
        if self._pending.pop(key, None) is not None:
            print(f"[ThinQ] Comando '{key}' substituido por um mais recente antes do envio.", flush=True)
        self._pending[key] = payload
        if self._worker is None or self._worker.done():
            self._worker = asyncio.get_running_loop().create_task(self._drain_commands())

    async def _drain_commands(self) -> None:
        while self._pending and not self._closed:
            _, payload = self._pending.popitem(last=False)
            try:
                res = await self._post_command(payload)
            except NotConfiguredError as e:
                self._emit_command_result(False, str(e))
            except Exception as e:
                print(f"[ThinQ Command Error]: {e!r}", flush=True)
                self._emit_command_result(False, str(e))
            else:
                self._emit_command_result(True, str(res))

    async def _post_command(self, payload: dict):
        api, device_id = await self._get_api()
        print(f"[ThinQ] >> Enviando comando: {payload}", flush=True)
        res = await api.async_post_device_control(device_id, payload)
        print(f"[ThinQ] << Comando executado com sucesso: {res}", flush=True)
        return res

    async def _validate(self, pat: str, country: str, client_id: str) -> list:
        from aiohttp import ClientSession, ClientTimeout
        from thinqconnect import ThinQApi

        try:
            async with ClientSession(timeout=ClientTimeout(total=REQUEST_TIMEOUT_SECONDS)) as session:
                api = ThinQApi(session=session, access_token=pat, country_code=country, client_id=client_id)
                resp = await api.async_get_device_list()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            raise ValidationError(_describe_validation_error(e)) from e

        devices = resp if isinstance(resp, list) else getattr(resp, "body", None)
        if not isinstance(devices, list):
            raise ValidationError("Não foi possível conectar aos servidores da LG. Verifique se o token PAT é válido.")
        ac_list = _extract_ac_devices(devices)
        if not ac_list:
            raise ValidationError("Nenhum ar-condicionado encontrado na sua conta LG ThinQ.")
        return ac_list

    # ------------------------------------------------------------------
    # Retorno para a thread da interface (emite sinais; Qt enfileira)
    # ------------------------------------------------------------------
    def _on_status_done(self, generation: int, fut) -> None:
        if self._closed or fut.cancelled():
            return
        try:
            data = fut.result()
        except NotConfiguredError:
            self.status_failed.emit()
            return
        except BaseException as e:  # inclui CancelledError no encerramento
            print("[ThinQ Status Error]:", repr(e), flush=True)
            self.status_failed.emit()
            return
        if generation != self._command_generation:
            # O usuario enviou um comando depois deste pedido: aplicar o status faria a UI "voltar atras"
            print("[ThinQ] Status descartado (ha comando mais recente).", flush=True)
            self.status_stale.emit()
        elif data and isinstance(data, dict):
            print("[ThinQ] Status atualizado com sucesso do aparelho.", flush=True)
            self.status_updated.emit(data)
        else:
            self.status_failed.emit()

    def _emit_command_result(self, ok: bool, message: str) -> None:
        if not self._closed:
            self.command_finished.emit(ok, message)

    def _on_validation_done(self, request_id: int, fut) -> None:
        if self._closed or fut.cancelled():
            return
        try:
            devices = fut.result()
        except ValidationError as e:
            self.validation_finished.emit(request_id, False, str(e))
            return
        except BaseException as e:
            print(f"[ThinQ Validation Error]: {e!r}", flush=True)
            self.validation_finished.emit(request_id, False, f"Erro inesperado: {e}")
            return
        self.validation_finished.emit(request_id, True, devices)
