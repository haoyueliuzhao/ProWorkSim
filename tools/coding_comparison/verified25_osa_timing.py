"""Per-episode timers and bounded reuse of deterministic plain-text token counts."""

import json
import time
from collections import Counter, OrderedDict
from functools import wraps
from hashlib import sha256


class EpisodeTiming:
    def __init__(self):
        self.seconds = Counter()
        self.calls = Counter()
        self.hits = 0

    def wrap(self, name, fn):
        @wraps(fn)
        def timed(*args, **kwargs):
            start = time.perf_counter()
            try:
                return fn(*args, **kwargs)
            finally:
                self.seconds[name] += time.perf_counter() - start
                self.calls[name] += 1

        return timed

    def actor(self, cls):
        class TimedActor(cls):
            start = self.wrap("actor_start", cls.start)
            test = self.wrap("public_test", cls.test)

        return TimedActor

    def content_loader(self, loader):
        def load(*args, **kwargs):
            count, metadata = loader(*args, **kwargs)
            cache = OrderedDict()
            encode = self.wrap("content_encoding_misses", count)

            def cached(text):
                key = sha256(text.encode("utf-8", "surrogatepass")).digest()
                if key in cache:
                    self.hits += 1
                    cache.move_to_end(key)
                    return cache[key]
                result = encode(text)
                cache[key] = result
                if len(cache) > 4096:
                    cache.popitem(last=False)
                return result

            return self.wrap("content_count", cached), metadata

        return load

    def save(self, path):
        path.write_text(
            json.dumps(
                dict(
                    seconds=self.seconds,
                    calls=self.calls,
                    content_cache_hits=self.hits,
                    note="Timers may nest; encoding misses are included in content_count.",
                )
            )
        )
