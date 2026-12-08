"""Client for the Claudio Agent API with engine identity verification.

Before any benchmark is run against an engine, :meth:`EngineClient.probe`
queries the engine's probe endpoint and verifies that the responding engine
identity matches the engine that was requested. A mismatch (e.g. the endpoint
serving ``claude_code`` actually answers as ``opencode``) or an unreachable
endpoint raises a loud, explicit error instead of silently benchmarking the
wrong engine.

Only the Python standard library is used, so the client and its offline tests
run without third-party HTTP dependencies.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from .config import get_engine


class EngineError(Exception):
    """Base class for engine client failures."""


class EngineUnreachableError(EngineError):
    """The engine's Claudio Agent API endpoint could not be reached."""


class EngineMismatchError(EngineError):
    """The endpoint responded, but identifies as a different engine."""


def _normalize_identity(name: str) -> str:
    return str(name).strip().lower().replace("_", "-")


class EngineClient:
    """Talks to one engine's Claudio Agent API endpoint.

    Parameters
    ----------
    engine:
        The engine this client is *requesting* (e.g. ``"claude_code"``).
    base_url:
        Root URL of the engine's Claudio Agent API (e.g. ``http://127.0.0.1:8012``).
    api_endpoint:
        Path of the agent run endpoint used to execute benchmarks.
    probe_path:
        Path that returns the engine's identity, e.g. ``GET /v1/engine``
        responding with ``{"engine": "<name>", ...}``.
    timeout:
        Socket timeout in seconds for every request.
    """

    def __init__(
        self,
        engine: str,
        base_url: str,
        api_endpoint: str = "/v1/run",
        probe_path: str = "/v1/engine",
        timeout: float = 10.0,
    ) -> None:
        if not engine:
            raise ValueError("engine name must be a non-empty string")
        if not base_url:
            raise ValueError("base_url must be a non-empty string")
        self.engine = engine
        self.base_url = base_url.rstrip("/")
        self.api_endpoint = api_endpoint
        self.probe_path = probe_path
        self.timeout = float(timeout)

    @classmethod
    def from_config(cls, cfg: dict[str, Any], engine: str) -> "EngineClient":
        """Build a client for ``engine`` from a loaded suite config."""
        block = get_engine(cfg, engine)
        return cls(
            engine=block.get("name", engine),
            base_url=block["base_url"],
            api_endpoint=block["api_endpoint"],
            probe_path=block["probe_path"],
            timeout=float(block.get("timeout_seconds", 10.0)),
        )

    # -- URL helpers -------------------------------------------------------

    def url_for(self, path: str) -> str:
        return f"{self.base_url}/{path.lstrip('/')}"

    @property
    def probe_url(self) -> str:
        return self.url_for(self.probe_path)

    @property
    def api_url(self) -> str:
        return self.url_for(self.api_endpoint)

    # -- HTTP plumbing -----------------------------------------------------

    def _request(self, method: str, url: str, payload: dict[str, Any] | None = None) -> Any:
        data = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read()
        except urllib.error.HTTPError as exc:
            raise EngineUnreachableError(
                f"Claudio Agent API endpoint for engine {self.engine!r} returned "
                f"HTTP {exc.code} {exc.reason} at {url}"
            ) from exc
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
            raise EngineUnreachableError(
                f"Claudio Agent API endpoint for engine {self.engine!r} is "
                f"unreachable at {url}: {exc}"
            ) from exc
        try:
            return json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise EngineUnreachableError(
                f"Claudio Agent API endpoint for engine {self.engine!r} returned "
                f"a non-JSON response at {url}"
            ) from exc

    # -- Public API --------------------------------------------------------

    def probe(self) -> str:
        """Verify the endpoint really serves the requested engine.

        Returns the reported engine identity on success. Raises
        :class:`EngineUnreachableError` if the endpoint cannot be reached or
        does not report an identity, and :class:`EngineMismatchError` if it
        reports a *different* engine than requested.
        """
        info = self._request("GET", self.probe_url)
        if not isinstance(info, dict) or "engine" not in info:
            raise EngineUnreachableError(
                f"probe of {self.probe_url} did not report an engine identity; "
                f"expected a JSON object with an 'engine' field, got: {info!r}"
            )
        actual = str(info["engine"])
        if _normalize_identity(actual) != _normalize_identity(self.engine):
            raise EngineMismatchError(
                f"engine identity mismatch: requested engine {self.engine!r} but the "
                f"Claudio Agent API at {self.probe_url} responds as {actual!r}. "
                f"Refusing to run benchmarks against the wrong engine."
            )
        return actual

    def ensure_engine(self) -> str:
        """Alias for :meth:`probe`; call before running any benchmark."""
        return self.probe()

    def run_benchmark(self, benchmark_id: str, payload: dict[str, Any] | None = None) -> Any:
        """Run one benchmark against this engine's API endpoint.

        Always probes the engine identity first so benchmarks can never be
        dispatched to a mislabeled endpoint. The concrete benchmark harness
        wiring is a TODO; this sends the run request and returns the response.
        """
        self.ensure_engine()
        body = {"benchmark": benchmark_id, "engine": self.engine}
        if payload:
            body.update(payload)
        return self._request("POST", self.api_url, body)
