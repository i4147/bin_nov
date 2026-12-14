#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations

import importlib.util
import math
import multiprocessing as mp
import os
import pickle
import reprlib
import signal
import sys
import traceback
from functools import wraps
from threading import Event, Semaphore
from typing import cast
from collections.abc import Callable, Generator, Iterable, Iterator, Sequence
import concurrent.futures as cf
import contextlib
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache, partial
import queue
import threading
from threading import Thread
from typing import (
    TYPE_CHECKING,
    Any,
    Generic,
    Literal,
    ParamSpec,
    Protocol,
    TypeAlias,
    TypeVar,
)
from loguru import logger

if TYPE_CHECKING:
    from multiprocessing.pool import Pool as MpPool
logger.disable(__name__)
P = ParamSpec("P")
__all__: list[str] = [
    "Method",
    "MethodUnavailableError",
    "MpfError",
    "Outcome",
    "TaskError",
    "TaskHandle",
    "active_tasks",
    "failures",
    "gather_tasks",
    "join_tasks",
    "mpf",
    "mpf_task",
    "values",
]
T = TypeVar("T")
R = TypeVar("R")
ProgressKind: TypeAlias = Literal["tqdm", "rich"]
StartMethod: TypeAlias = Literal["fork", "forkserver", "spawn"]
ErrorMode: TypeAlias = Literal["collect", "raise"]
Packed: TypeAlias = tuple[int, Any]
Chunk: TypeAlias = list[Packed]


@dataclass(frozen=True, slots=True)
class Outcome(Generic[T, R]):
    index: int
    item: T
    value: R | None = None
    error: str | None = None
    traceback: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


AnyOutcome: TypeAlias = Outcome[Any, Any]


class MpfError(Exception):
    pass


class MethodUnavailableError(MpfError, RuntimeError):
    pass


class TaskError(MpfError):
    def __init__(self, outcome: Outcome[Any, Any]) -> None:

        super().__init__(f"{reprlib.repr(outcome.item)}: {outcome.error}")
        self.outcome = outcome


class Method(StrEnum):
    JOBLIB = "joblib"
    PROCESS = "process"
    THREAD = "thread"
    MAP = "map"
    IMAP = "imap"
    IMAP_UNORDERED = "imap_unordered"
    STARMAP = "starmap"
    APPLY_ASYNC = "apply_async"
    MAP_ASYNC = "map_async"
    STARMAP_ASYNC = "starmap_async"

    @classmethod
    def parse(cls, value: Method | str) -> Method:
        if isinstance(value, cls):
            return value
        key = value.strip().lower().replace("-", "_").replace(" ", "_")
        for prefix in ("concurrent.futures.", "multiprocessing.pool.", "mp.pool.", "cf.", "mp."):
            key = key.removeprefix(prefix)
        for suffix in ("_pool_executor", "poolexecutor", "_executor", "executor", "_pool", "pool"):
            key = key.removesuffix(suffix)
        try:
            return cls(key)
        except ValueError:
            choices = ", ".join(member.value for member in cls)
            msg = f"unknown method {value!r}; choose from: {choices}"
            raise ValueError(msg) from None


STAR_METHODS: frozenset[Method] = frozenset({Method.STARMAP, Method.STARMAP_ASYNC})
EXECUTOR_METHODS: frozenset[Method] = frozenset({Method.PROCESS, Method.THREAD})
UNPICKLED_METHODS: frozenset[Method] = frozenset({Method.THREAD, Method.JOBLIB})


def values(outcomes: Iterable[Outcome[T, R]]) -> list[R]:

    return [cast("R", outcome.value) for outcome in outcomes if outcome.ok]


def failures(outcomes: Iterable[Outcome[T, R]]) -> list[Outcome[T, R]]:
    return [outcome for outcome in outcomes if not outcome.ok]


@dataclass(frozen=True, slots=True)
class _Task:
    func: Callable[..., Any]
    star: bool = False

    def run(self, index: int, item: Any) -> AnyOutcome:
        try:
            value = self.func(*item) if self.star else self.func(item)
        except Exception as exc:
            return Outcome(
                index,
                item,
                error=f"{type(exc).__name__}: {exc}",
                traceback=traceback.format_exc(),
            )
        return Outcome(index, item, value=value)

    def __call__(self, packed: Packed) -> AnyOutcome:
        return self.run(*packed)


def _run_chunk(task: _Task, chunk: Chunk) -> list[AnyOutcome]:
    return [task.run(index, item) for index, item in chunk]


def _failed(chunk: Chunk, exc: BaseException) -> list[AnyOutcome]:
    message = f"{type(exc).__name__}: {exc}"
    return [Outcome(index, item, error=message) for index, item in chunk]


def _ignore_sigint() -> None:

    with contextlib.suppress(ValueError):
        signal.signal(signal.SIGINT, signal.SIG_IGN)


@lru_cache(maxsize=1)
def _is_termux() -> bool:

    prefix = os.environ.get("PREFIX", "")
    return (
        "TERMUX_VERSION" in os.environ
        or "com.termux" in prefix
        or sys.platform == "android"
        or Path("/data/data/com.termux/files/usr").is_dir()
    )


def _cpu_count() -> int:

    counter = getattr(os, "process_cpu_count", os.cpu_count)
    return max(1, counter() or 1)


def _resolve_mp_context(mp_context: StartMethod | None) -> Any:

    if mp_context is not None:
        return mp.get_context(mp_context)
    if os.name == "posix" and "fork" in mp.get_all_start_methods():
        return mp.get_context("fork")
    return mp.get_context()


def _resolve_workers(method: Method, requested: int | None, total: int) -> int:
    if requested is not None:
        if requested < 1:
            msg = "workers must be >= 1"
            raise ValueError(msg)
        return min(requested, total)
    cpus = _cpu_count()
    if method is Method.THREAD:
        cap = 16 if _is_termux() else 32
        default = min(cap, cpus * 2 + 2)
    else:
        cap = 6 if _is_termux() else 8
        default = min(cap, cpus)
    return max(1, min(default, total))


def _resolve_chunksize(method: Method, requested: int | None, total: int, workers: int) -> int:

    if requested is not None:
        if requested < 1:
            msg = "chunksize must be >= 1"
            raise ValueError(msg)
        return requested
    if method in {Method.THREAD, Method.APPLY_ASYNC}:
        return 1
    max_chunk = 32 if _is_termux() else 64
    return max(1, min(max_chunk, math.ceil(total / max(1, workers * 4))))


def _resolve_max_in_flight(requested: int | None, workers: int, chunksize: int, total: int) -> int:
    if requested is not None:
        if requested < 1:
            msg = "max_in_flight must be >= 1"
            raise ValueError(msg)
        return min(requested, total)
    return min(total, workers * chunksize * 2)


def _iter_chunks(packed: Iterable[Packed], chunksize: int) -> Iterator[Chunk]:
    chunk: Chunk = []
    for entry in packed:
        chunk.append(entry)
        if len(chunk) >= chunksize:
            yield chunk
            chunk = []
    if chunk:
        yield chunk


def _check_available(method: Method) -> None:

    if method is Method.JOBLIB and importlib.util.find_spec("joblib") is None:
        msg = "joblib is not installed (pip install 'joblib>=1.4')"
        raise MethodUnavailableError(msg)


def _check_picklable(task: _Task, method: Method) -> None:

    try:
        pickle.dumps(task)
    except Exception as exc:
        msg = (
            f"{method.value}: {task.func!r} cannot be pickled ({exc}); "
            "use a module-level function, or the 'thread' / 'joblib' method"
        )
        raise TypeError(msg) from exc


def _check_star_items(items: Sequence[Any]) -> None:
    for position, item in enumerate(items):
        if not isinstance(item, tuple | list):
            msg = f"starmap methods need tuple/list items, got {type(item).__name__} at position {position}"
            raise TypeError(msg)


def _run_joblib(
    task: _Task,
    packed: Iterable[Packed],
    workers: int,
    backend: str | None,
) -> Iterator[AnyOutcome]:
    from joblib import Parallel, delayed

    effective_backend = backend or ("threading" if _is_termux() else None)
    with Parallel(n_jobs=workers, backend=effective_backend, return_as="generator_unordered") as parallel:
        yield from parallel(delayed(task)(entry) for entry in packed)


def _make_executor(method: Method, workers: int, mp_ctx: Any, maxtasksperchild: int | None) -> cf.Executor:

    match method:
        case Method.PROCESS:
            kwargs: dict[str, Any] = {
                "max_workers": workers,
                "mp_context": mp_ctx,
                "initializer": _ignore_sigint,
            }
            if maxtasksperchild is not None:
                kwargs["max_tasks_per_child"] = maxtasksperchild
                if mp_ctx.get_start_method() == "fork":
                    alt = "forkserver" if "forkserver" in mp.get_all_start_methods() else "spawn"
                    logger.debug("max_tasks_per_child is incompatible with fork; using {}", alt)
                    kwargs["mp_context"] = mp.get_context(alt)
            return cf.ProcessPoolExecutor(**kwargs)
        case Method.THREAD:
            return cf.ThreadPoolExecutor(max_workers=workers, thread_name_prefix="mpf")
    msg = f"not an executor method: {method}"
    raise AssertionError(msg)


def _abort_executor(executor: cf.Executor) -> None:
    procs = list((getattr(executor, "_processes", None) or {}).values())
    executor.shutdown(wait=False, cancel_futures=True)
    terminate = getattr(executor, "terminate_workers", None)
    if callable(terminate):
        with contextlib.suppress(Exception):
            terminate()
        return
    for proc in procs:
        with contextlib.suppress(Exception):
            proc.terminate()


def _run_executor(
    method: Method,
    task: _Task,
    packed: Iterable[Packed],
    workers: int,
    chunksize: int,
    mp_ctx: Any,
    max_in_flight: int,
    maxtasksperchild: int | None,
) -> Iterator[AnyOutcome]:

    executor = _make_executor(method, workers, mp_ctx, maxtasksperchild)
    max_chunks = max(1, math.ceil(max_in_flight / max(1, chunksize)))
    pending: dict[cf.Future[list[AnyOutcome]], Chunk] = {}
    chunks = _iter_chunks(packed, chunksize)
    try:
        while True:
            while len(pending) < max_chunks:
                chunk = next(chunks, None)
                if chunk is None:
                    break
                try:
                    pending[executor.submit(_run_chunk, task, chunk)] = chunk
                except Exception as exc:
                    yield from _failed(chunk, exc)
            if not pending:
                break
            done, _ = cf.wait(pending, return_when=cf.FIRST_COMPLETED)
            for fut in done:
                chunk = pending.pop(fut)
                try:
                    outcomes = fut.result()
                except Exception as exc:
                    outcomes = _failed(chunk, exc)
                yield from outcomes
    except BaseException:
        _abort_executor(executor)
        raise
    else:
        executor.shutdown(wait=True)


def _on_apply_error(results: queue.SimpleQueue[AnyOutcome], index: int, item: Any, exc: BaseException) -> None:
    results.put(Outcome(index, item, error=f"{type(exc).__name__}: {exc}"))


def _apply_async(
    pool: MpPool,
    task: _Task,
    packed: Iterable[Packed],
    max_in_flight: int,
) -> Iterator[AnyOutcome]:
    results: queue.SimpleQueue[AnyOutcome] = queue.SimpleQueue()
    inflight = 0
    for index, item in packed:
        while inflight >= max_in_flight:
            yield results.get()
            inflight -= 1
        pool.apply_async(
            task.run,
            (index, item),
            callback=results.put,
            error_callback=partial(_on_apply_error, results, index, item),
        )
        inflight += 1
    while inflight > 0:
        yield results.get()
        inflight -= 1


def _dispatch_pool(
    pool: MpPool,
    method: Method,
    task: _Task,
    packed: Iterable[Packed],
    chunksize: int,
    max_in_flight: int,
) -> Iterator[AnyOutcome]:
    match method:
        case Method.MAP:
            yield from pool.map(task, list(packed), chunksize)
        case Method.IMAP:
            yield from pool.imap(task, packed, chunksize)
        case Method.IMAP_UNORDERED:
            yield from pool.imap_unordered(task, packed, chunksize)
        case Method.STARMAP:
            yield from pool.starmap(task.run, list(packed), chunksize)
        case Method.MAP_ASYNC:
            yield from pool.map_async(task, list(packed), chunksize).get()
        case Method.STARMAP_ASYNC:
            yield from pool.starmap_async(task.run, list(packed), chunksize).get()
        case Method.APPLY_ASYNC:
            yield from _apply_async(pool, task, packed, max_in_flight)
        case _:
            msg = f"not a pool method: {method}"
            raise AssertionError(msg)


def _run_pool(
    method: Method,
    task: _Task,
    packed: Iterable[Packed],
    workers: int,
    chunksize: int,
    mp_ctx: Any,
    max_in_flight: int,
    maxtasksperchild: int | None,
) -> Iterator[AnyOutcome]:
    pool = mp_ctx.Pool(
        processes=workers,
        initializer=_ignore_sigint,
        maxtasksperchild=maxtasksperchild,
    )
    try:
        yield from _dispatch_pool(pool, method, task, packed, chunksize, max_in_flight)
    except BaseException:
        pool.terminate()
        raise
    else:
        pool.close()
    finally:
        pool.join()


def _select_runner(
    method: Method,
    task: _Task,
    packed: Iterable[Packed],
    workers: int,
    chunksize: int,
    mp_ctx: Any,
    backend: str | None,
    max_in_flight: int,
    maxtasksperchild: int | None,
) -> Generator[AnyOutcome, None, None]:
    if method is Method.JOBLIB:
        yield from _run_joblib(task, packed, workers, backend)
        return
    if method in EXECUTOR_METHODS:
        yield from _run_executor(method, task, packed, workers, chunksize, mp_ctx, max_in_flight, maxtasksperchild)
        return
    yield from _run_pool(method, task, packed, workers, chunksize, mp_ctx, max_in_flight, maxtasksperchild)


class _Progress(Protocol):
    def advance(self, count: int = 1) -> None: ...
    def close(self) -> None: ...


class _NullProgress:
    def advance(self, count: int = 1) -> None:
        return None

    def close(self) -> None:
        return None


class _TqdmProgress:
    def __init__(self, total: int | None, description: str) -> None:
        from tqdm import tqdm

        self._bar = tqdm(total=total, desc=description, unit="item", dynamic_ncols=True)

    def advance(self, count: int = 1) -> None:
        self._bar.update(count)

    def close(self) -> None:
        self._bar.close()


class _RichProgress:
    def __init__(self, total: int | None, description: str) -> None:
        from rich.console import Console
        from rich.progress import (
            BarColumn,
            MofNCompleteColumn,
            Progress,
            SpinnerColumn,
            TextColumn,
            TimeElapsedColumn,
            TimeRemainingColumn,
        )

        columns = (
            (SpinnerColumn(), TextColumn("[progress.description]{task.description}"), TimeElapsedColumn())
            if total is None
            else (
                TextColumn("[progress.description]{task.description}"),
                BarColumn(),
                MofNCompleteColumn(),
                TimeElapsedColumn(),
                TimeRemainingColumn(),
            )
        )
        self._progress = Progress(*columns, console=Console(stderr=True))
        self._task = self._progress.add_task(description, total=total)
        self._progress.start()

    def advance(self, count: int = 1) -> None:
        self._progress.advance(self._task, count)

    def close(self) -> None:
        self._progress.stop()


def _make_progress(kind: ProgressKind | None, total: int | None, description: str) -> _Progress:
    if kind is None:
        return _NullProgress()
    try:
        if kind == "tqdm":
            return _TqdmProgress(total, description)
        return _RichProgress(total, description)
    except ImportError:
        logger.warning("progress backend {!r} is not installed; continuing without progress", kind)
        return _NullProgress()


def _log_failure(outcome: AnyOutcome) -> None:

    logger.error("{}: {}", reprlib.repr(outcome.item), outcome.error)
    if outcome.traceback:
        logger.debug("traceback for {}:\n{}", reprlib.repr(outcome.item), outcome.traceback)


@contextlib.contextmanager
def _managed_logging(enabled: bool) -> Generator[None]:
    if not enabled:
        yield
        return
    logger.enable(__name__)
    try:
        yield
    finally:
        logger.disable(__name__)


def mpf(
    func: Callable[..., R],
    items: Iterable[T],
    method: Method | str = Method.IMAP_UNORDERED,
    *,
    workers: int | None = None,
    chunksize: int | None = None,
    max_in_flight: int | None = None,
    maxtasksperchild: int | None = None,
    progress: ProgressKind | None = None,
    ordered: bool = True,
    on_error: ErrorMode = "collect",
    mp_context: StartMethod | None = None,
    backend: str | None = None,
    description: str = "Processing",
    logging: bool = False,
) -> list[Outcome[T, R]]:
    chosen = Method.parse(method)
    if progress not in (None, "tqdm", "rich"):
        msg = f"progress must be None, 'tqdm' or 'rich', got {progress!r}"
        raise ValueError(msg)
    if on_error not in ("collect", "raise"):
        msg = f"on_error must be 'collect' or 'raise', got {on_error!r}"
        raise ValueError(msg)
    if maxtasksperchild is not None and maxtasksperchild < 1:
        msg = "maxtasksperchild must be >= 1"
        raise ValueError(msg)
    _check_available(chosen)
    seq: Sequence[T] = items if isinstance(items, Sequence) else list(items)
    total = len(seq)
    if total == 0:
        return []
    if chosen in STAR_METHODS:
        _check_star_items(seq)
    task = _Task(func, chosen in STAR_METHODS)
    if chosen not in UNPICKLED_METHODS:
        _check_picklable(task, chosen)
    with _managed_logging(logging):
        mp_ctx = _resolve_mp_context(mp_context)
        count = _resolve_workers(chosen, workers, total)
        size = _resolve_chunksize(chosen, chunksize, total, count)
        inflight_limit = _resolve_max_in_flight(max_in_flight, count, size, total)
        logger.debug(
            "mpf start: method={} workers={} chunksize={} max_in_flight={} items={} ctx={}",
            chosen.value,
            count,
            size,
            inflight_limit,
            total,
            getattr(mp_ctx, "get_start_method", lambda: "default")(),
        )
        seen: dict[int, AnyOutcome] = {}
        reason: str | None = None
        bar = _make_progress(progress, total, description)
        runner = _select_runner(
            chosen,
            task,
            enumerate(seq),
            count,
            size,
            mp_ctx,
            backend,
            inflight_limit,
            maxtasksperchild,
        )
        try:
            with contextlib.closing(runner):
                for outcome in runner:
                    seen[outcome.index] = outcome
                    bar.advance()
                    if not outcome.ok:
                        _log_failure(outcome)
                        if on_error == "raise":
                            raise TaskError(outcome)
        except TaskError:
            raise
        except KeyboardInterrupt:
            logger.warning("interrupted; workers were shut down")
            raise
        except Exception as exc:
            logger.error("{} aborted: {}: {}", chosen.value, type(exc).__name__, exc)
            if on_error == "raise":
                msg = f"{chosen.value} aborted: {exc}"
                raise MpfError(msg) from exc
            reason = f"not completed: {type(exc).__name__}: {exc}"
        finally:
            bar.close()
        if len(seen) < total:
            reason = reason or "not completed: backend returned no result"
            for idx in range(total):
                if idx not in seen:
                    seen[idx] = Outcome(idx, seq[idx], error=reason)
        if ordered:
            return [seen[i] for i in range(total)]
        return list(seen.values())


_TRACKED_WORKERS: list[Thread] = []
_TRACKED_LOCK = threading.Lock()
_LAUNCH_LOCK = threading.Lock()
_Payload: TypeAlias = tuple[bool, Any, str | None, str | None]


def _track(worker: Thread) -> None:
    with _TRACKED_LOCK:
        _TRACKED_WORKERS.append(worker)


def active_tasks() -> list[Thread]:
    with _TRACKED_LOCK:
        _TRACKED_WORKERS[:] = [w for w in _TRACKED_WORKERS if w.is_alive()]
        return list(_TRACKED_WORKERS)


def join_tasks(timeout: float | None = None) -> None:
    for worker in active_tasks():
        worker.join(timeout=timeout)


def _child_entry(func: Callable[..., Any], args: tuple[Any, ...], kwargs: dict[str, Any], conn: Any) -> None:

    try:
        try:
            payload: _Payload = (True, func(*args, **kwargs), None, None)
        except Exception as exc:
            payload = (False, None, f"{type(exc).__name__}: {exc}", traceback.format_exc())
        try:
            conn.send(payload)
        except Exception as exc:
            conn.send((False, None, f"{type(exc).__name__}: {exc}", None))
    finally:
        conn.close()


def _run_in_child(
    ctx: Any,
    func: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    daemon: bool,
) -> _Payload:
    with _LAUNCH_LOCK:
        parent_conn, child_conn = ctx.Pipe(duplex=False)
        proc = ctx.Process(target=_child_entry, args=(func, args, kwargs, child_conn), daemon=daemon)
        try:
            proc.start()
        except BaseException:
            parent_conn.close()
            raise
        finally:
            child_conn.close()
    try:
        try:
            payload: _Payload | None = parent_conn.recv()
        except EOFError:
            payload = None
        except Exception as exc:
            payload = (False, None, f"{type(exc).__name__}: {exc}", None)
    finally:
        parent_conn.close()
        proc.join()
    if payload is None:
        return (False, None, f"WorkerExited: process ended without a result (exit code {proc.exitcode})", None)
    return payload


def _resolve_decorated(module: str, qualname: str) -> Callable[..., Any]:

    obj: Any = importlib.import_module(module)
    for part in qualname.split("."):
        obj = getattr(obj, part)
    return cast("Callable[..., Any]", getattr(obj, "_func", obj))


class _RunnerFunc:
    def __init__(self, func: Callable[..., Any], module: str, qualname: str) -> None:

        self._func = func
        self._module = module
        self._qualname = qualname
        wraps(func)(self)

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        return self._func(*args, **kwargs)

    def __reduce__(self) -> tuple[Any, ...]:
        return (_resolve_decorated, (self._module, self._qualname))


class TaskHandle(Generic[R]):
    def __init__(self, index: int, item: Any, worker: Thread | None = None) -> None:

        self.index = index
        self.item = item
        self._worker = worker
        self._done = Event()
        self._outcome: Outcome[Any, R] | None = None

    def set_outcome(self, outcome: Outcome[Any, R]) -> None:
        self._outcome = outcome
        self._done.set()

    def done(self) -> bool:
        return self._done.is_set()

    @property
    def outcome(self) -> Outcome[Any, R]:
        self._done.wait()
        assert self._outcome is not None
        return self._outcome

    def result(self, timeout: float | None = None) -> R:

        if not self._done.wait(timeout):
            msg = f"Task timed out after {timeout}s"
            raise TimeoutError(msg)
        assert self._outcome is not None
        if not self._outcome.ok:
            raise TaskError(self._outcome)
        return cast("R", self._outcome.value)


class _TaskRunner(Generic[P, R]):
    def __init__(
        self,
        func: Callable[P, R],
        *,
        method: Method | str | None = None,
        workers: int | None = None,
        chunksize: int | None = None,
        max_in_flight: int | None = None,
        maxtasksperchild: int | None = None,
        progress: ProgressKind | None = None,
        ordered: bool = True,
        on_error: ErrorMode = "collect",
        mp_context: StartMethod | None = None,
        backend: str | None = None,
        description: str | None = None,
        logging: bool = False,
        daemon: bool = False,
    ) -> None:

        wraps(func)(self)
        for name, value in (("workers", workers), ("max_in_flight", max_in_flight)):
            if value is not None and value < 1:
                msg = f"{name} must be >= 1"
                raise ValueError(msg)
        self._func = func
        self._method = Method.parse(method) if method is not None else None
        self._workers = workers
        self._chunksize = chunksize
        self._max_in_flight = max_in_flight
        self._maxtasksperchild = maxtasksperchild
        self._progress = progress
        self._ordered = ordered
        self._on_error = on_error
        self._mp_context = mp_context
        self._backend = backend
        self._description = description or getattr(func, "__name__", "Processing")
        self._logging = logging
        self._daemon = daemon
        self._call_method = self._method or Method.THREAD
        self._in_process = self._call_method not in UNPICKLED_METHODS
        self._ctx = _resolve_mp_context(mp_context) if self._in_process else None
        limit = max_in_flight or workers or _resolve_workers(self._call_method, None, 64)
        self._semaphore = Semaphore(limit)

    def _target(self) -> Callable[..., Any]:

        module = getattr(self._func, "__module__", None)
        name = getattr(self._func, "__qualname__", "")
        mod = sys.modules.get(module) if module else None
        if mod is not None and "." not in name and getattr(mod, name, None) is self:
            return _RunnerFunc(self._func, cast("str", module), name)
        return self._func

    def _supervise(self, handle: TaskHandle[R], args: tuple[Any, ...], kwargs: dict[str, Any]) -> None:

        outcome: Outcome[Any, R] | None = None
        try:
            with self._semaphore:
                if self._in_process:
                    ok, value, error, tb = _run_in_child(self._ctx, self._target(), args, kwargs, self._daemon)
                else:
                    try:
                        ok, value, error, tb = True, self._func(*args, **kwargs), None, None
                    except Exception as exc:
                        ok, value, error, tb = False, None, f"{type(exc).__name__}: {exc}", traceback.format_exc()
            outcome = Outcome(
                handle.index,
                handle.item,
                value=value if ok else None,
                error=None if ok else (error or "unknown error"),
                traceback=tb,
            )
        except Exception as exc:
            outcome = Outcome(
                handle.index,
                handle.item,
                error=f"{type(exc).__name__}: {exc}",
                traceback=traceback.format_exc(),
            )
        finally:
            if outcome is None:
                outcome = Outcome(handle.index, handle.item, error="WorkerExited: task ended without an outcome")
            handle.set_outcome(outcome)

    def __call__(self, *args: P.args, **kwargs: P.kwargs) -> TaskHandle[R]:
        item_repr = (args, kwargs) if kwargs else (args[0] if len(args) == 1 else args)
        handle: TaskHandle[R] = TaskHandle(0, item_repr)
        worker = Thread(
            target=self._supervise,
            args=(handle, args, kwargs),
            name=f"mpf-{getattr(self._func, '__name__', 'task')}",
            daemon=self._daemon,
        )
        handle._worker = worker
        worker.start()
        _track(worker)
        return handle

    def map(
        self,
        items: Iterable[Any],
        *,
        method: Method | str | None = None,
        workers: int | None = None,
        chunksize: int | None = None,
        max_in_flight: int | None = None,
        maxtasksperchild: int | None = None,
        progress: ProgressKind | None = None,
        ordered: bool | None = None,
        on_error: ErrorMode | None = None,
        mp_context: StartMethod | None = None,
        backend: str | None = None,
        description: str | None = None,
        logging: bool | None = None,
    ) -> list[Outcome[Any, R]]:
        if method is not None:
            effective_method = Method.parse(method)
        else:
            effective_method = self._method or Method.IMAP_UNORDERED
        return mpf(
            self._target(),
            items,
            method=effective_method,
            workers=workers if workers is not None else self._workers,
            chunksize=chunksize if chunksize is not None else self._chunksize,
            max_in_flight=max_in_flight if max_in_flight is not None else self._max_in_flight,
            maxtasksperchild=maxtasksperchild if maxtasksperchild is not None else self._maxtasksperchild,
            progress=progress if progress is not None else self._progress,
            ordered=ordered if ordered is not None else self._ordered,
            on_error=on_error if on_error is not None else self._on_error,
            mp_context=mp_context if mp_context is not None else self._mp_context,
            backend=backend if backend is not None else self._backend,
            description=description if description is not None else self._description,
            logging=logging if logging is not None else self._logging,
        )


def mpf_task(
    func: Callable[P, R] | None = None,
    *,
    method: Method | str | None = None,
    workers: int | None = None,
    chunksize: int | None = None,
    max_in_flight: int | None = None,
    maxtasksperchild: int | None = None,
    progress: ProgressKind | None = None,
    ordered: bool = True,
    on_error: ErrorMode = "collect",
    mp_context: StartMethod | None = None,
    backend: str | None = None,
    description: str | None = None,
    logging: bool = False,
    daemon: bool = False,
) -> _TaskRunner[P, R] | Callable[[Callable[P, R]], _TaskRunner[P, R]]:
    def _decorate(fn: Callable[P, R]) -> _TaskRunner[P, R]:
        return _TaskRunner(
            fn,
            method=method,
            workers=workers,
            chunksize=chunksize,
            max_in_flight=max_in_flight,
            maxtasksperchild=maxtasksperchild,
            progress=progress,
            ordered=ordered,
            on_error=on_error,
            mp_context=mp_context,
            backend=backend,
            description=description,
            logging=logging,
            daemon=daemon,
        )

    if func is not None:
        return _decorate(func)
    return _decorate


def gather_tasks(
    handles: Iterable[TaskHandle[R]],
    *,
    timeout: float | None = None,
    on_error: ErrorMode = "collect",
) -> tuple[list[R], list[TaskError]]:
    if on_error not in ("collect", "raise"):
        msg = f"on_error must be 'collect' or 'raise', got {on_error!r}"
        raise ValueError(msg)
    results: list[R] = []
    errors: list[TaskError] = []
    for handle in handles:
        try:
            results.append(handle.result(timeout=timeout))
        except TaskError as exc:
            if on_error == "raise":
                raise
            errors.append(exc)
    return results, errors
