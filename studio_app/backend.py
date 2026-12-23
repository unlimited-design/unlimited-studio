"""Service selection and cloud response cache. Local inference runs in Motion."""
import hashlib
from pathlib import Path
import time

from . import api
from motion import backend as local, runtime
from unlimited_motion.io import atomic, digest, svg_tree


def trace(square, backend, fresh=False, api_config=None):
    if backend == "mlx-q8":
        return local.trace(square, backend, fresh=fresh)
    if backend != "qianfan":
        raise ValueError("Unsupported SVG tracing engine")
    config = api_config or api.Config.for_qianfan()
    home = runtime.cache_home() / config.backend
    home.mkdir(parents=True, exist_ok=True)
    identity = config.public_identity()
    key = digest(
        Path(square).read_bytes(),
        identity["base_url"].encode("utf-8"),
        identity["model"].encode("utf-8"),
        b"api-svg-v1",
    )
    cached = home / "traces" / (key + ".svg")
    if cached.is_file() and not fresh:
        data = cached.read_bytes()
        svg_tree(data)
        return data, dict(identity, cache_hit=True, svg_sha256=hashlib.sha256(data).hexdigest())
    started = time.perf_counter()
    data = api.trace(square, config)
    atomic(cached, data)
    return data, dict(
        identity,
        cache_hit=False,
        svg_sha256=hashlib.sha256(data).hexdigest(),
        inference_seconds=round(time.perf_counter() - started, 3),
    )
