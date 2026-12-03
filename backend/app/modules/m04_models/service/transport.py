"""带「多 IP 故障转移」的 HTTP 传输层。

为什么需要它
------------
真实事故（Day 6）：`api.a6api.vip` 的 DNS 返回两个 A 记录，其中 `182.16.62.234`
在完成 TCP 握手后**直接断开 TLS**（`SSL: UNEXPECTED_EOF_WHILE_READING`），另一个
`172.80.127.126` 正常。httpx/httpcore 只会按 `getaddrinfo` 的顺序尝试地址，
TCP 层是「连上了」的，所以它认为链路可用，TLS 失败后直接抛错 —— 重试多少次都
落在同一个坏节点上。上游并没有挂，只是解析里有一个坏记录。

做法
----
`httpcore` 允许替换 `network_backend`：把「TCP 连到哪个 IP」和「TLS 的 SNI 用哪个
hostname」解耦。于是我们按解析结果逐个 IP 尝试，SNI 与 `Host` 头始终是原始域名，
证书校验因此仍然有效。

限制
----
- 只支持 HTTP/1.1（OpenAI 兼容接口不需要 h2）。
- 每次请求新建一个单连接池，没有连接复用：模型调用是秒级操作，这点开销可忽略，
  换来的是「一个节点坏掉不影响整条链路」。
- 只在链路级异常时切换 IP：`ConnectError`、`ConnectTimeout`、`RemoteProtocolError`
  （TLS 握手后对端直接断开，正是坏节点的表现）、`ReadError`、`WriteError`。
  4xx/5xx 是业务错误，不重试。
"""

from __future__ import annotations

import socket
import ssl
from collections.abc import AsyncIterator
from typing import Any

import anyio
import httpcore
import httpx


class _PinnedBackend(httpcore.AsyncNetworkBackend):
    """把 TCP 连接固定到某个 IP；TLS 仍用调用方给的 `server_hostname`。"""

    def __init__(self, address: str) -> None:
        self._address = address
        self._inner = httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> httpcore.AsyncNetworkStream:
        return await self._inner.connect_tcp(
            self._address,
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


class AddressFailoverTransport(httpx.AsyncBaseTransport):
    """按解析结果逐个 IP 尝试，直到某个 IP 上的 TLS + HTTP 完整成功。"""

    def __init__(
        self,
        *,
        ssl_context: ssl.SSLContext | None = None,
        resolve_ttl_seconds: float = 60.0,
        override_addresses: list[str] | None = None,
    ) -> None:
        self._ssl_context = ssl_context or ssl.create_default_context()
        self._cache: dict[tuple[str, int], list[str]] = {}
        #: 供应商配置里的「固定地址」：给了它就完全跳过 DNS（等价于 hosts 记录）。
        #: 用于第三方网关把域名解析到不可达节点、而可用节点 IP 稳定的情况。
        self._override = list(override_addresses or [])

    async def _addresses(self, host: str, port: int) -> list[str]:
        if self._override:
            return list(self._override)
        key = (host, port)
        cached = self._cache.get(key)
        if cached:
            return cached
        try:
            infos = await anyio.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError:
            return [host]
        seen: list[str] = []
        for info in infos:
            address = str(info[4][0])
            if address not in seen:
                seen.append(address)
        if not seen:
            return [host]
        self._cache[key] = seen
        return seen

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        port = request.url.port or 443
        addresses = await self._addresses(host, port)

        last_error: Exception | None = None
        for address in addresses:
            try:
                return await self._send(request, address=address, host=host, port=port)
            except (
                httpcore.NetworkError,
                httpcore.ProtocolError,
                httpcore.TimeoutException,
            ) as exc:
                last_error = exc
                continue
        raise httpx.ConnectError(
            f"所有地址均无法完成请求（已尝试 {', '.join(addresses)}）：{last_error}",
            request=request,
        ) from last_error

    async def _send(
        self, request: httpx.Request, *, address: str, host: str, port: int
    ) -> httpx.Response:
        pool = httpcore.AsyncConnectionPool(
            ssl_context=self._ssl_context,
            network_backend=_PinnedBackend(address),
            max_connections=1,
            http2=False,
        )
        headers = list(request.headers.raw)
        if not any(name.lower() == b"host" for name, _ in headers):
            headers.append((b"host", host.encode("ascii")))
        target = request.url.raw_path.decode("ascii")
        core_request = httpcore.Request(
            method=request.method,
            url=httpcore.URL(
                scheme=request.url.scheme, host=host, port=port, target=target
            ),
            headers=headers,
            content=request.content or b"",
        )
        try:
            core_response = await pool.handle_async_request(core_request)
            body = b"".join([chunk async for chunk in core_response.aiter_stream()])
        finally:
            await pool.aclose()
        return httpx.Response(
            status_code=core_response.status,
            headers=core_response.headers,
            content=body,
            request=request,
        )

    async def aclose(self) -> None:
        self._cache.clear()


async def _stream_body(response: httpcore.Response) -> AsyncIterator[bytes]:
    async for chunk in response.aiter_stream():
        yield chunk
