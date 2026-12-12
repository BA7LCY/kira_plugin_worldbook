"""Test scaffolding: stub the KiraAI host, then import the plugin folder.

The plugin is shipped as a directory KiraAI loads as ``plugins.<entry>.main``.
Outside the host there is no ``core.plugin`` package, so the handful of host
symbols ``main.py`` imports are stubbed here. Everything else the tests touch is
plain Python from the plugin itself.
"""

from __future__ import annotations

import enum
import itertools
import logging
import shutil
import sys
import types
import urllib.error
from pathlib import Path

import pytest

PLUGIN_DIR = Path(__file__).resolve().parents[1]
WORKSPACE = PLUGIN_DIR.parent

if str(WORKSPACE) not in sys.path:
    sys.path.insert(0, str(WORKSPACE))


def _module(name: str) -> types.ModuleType:
    module = types.ModuleType(name)
    sys.modules[name] = module
    return module


def _install_host_stubs() -> None:
    if "core.plugin" in sys.modules:
        return

    core = _module("core")
    core.__path__ = []  # type: ignore[attr-defined]

    chat = _module("core.chat")
    chat.__path__ = []  # type: ignore[attr-defined]
    message_utils = _module("core.chat.message_utils")

    class KiraMessageBatchEvent:
        """Marker type; the tests pass their own event objects."""

    message_utils.KiraMessageBatchEvent = KiraMessageBatchEvent
    chat.message_utils = message_utils

    prompt_manager = _module("core.prompt_manager")

    class Prompt:
        def __init__(
            self,
            content,
            name=None,
            source=None,
            end="\n",
            persist=True,
            render_template=False,
            **kwargs,
        ):
            self.content = content
            self.name = name
            self.source = source
            self.end = end
            self.persist = persist
            self.render_template = render_template
            self.kwargs = kwargs

        def to_string(self) -> str:
            return str(self.content) + self.end

    prompt_manager.Prompt = Prompt

    provider = _module("core.provider")

    class LLMRequest:
        def __init__(self):
            self.messages = []
            self.user_prompt = []
            self.system_prompt = []
            self.tools = []

    provider.LLMRequest = LLMRequest

    plugin_mod = _module("core.plugin")

    class Priority(enum.IntEnum):
        SYS_LOW = -100
        LOW = -50
        MEDIUM = 0
        HIGH = 50
        SYS_HIGH = 100

    class BasePlugin:
        def __init__(self, ctx, cfg):
            self.ctx = ctx
            self.config = cfg

    class PageMenu:
        def __init__(self, label=None, icon=None, order=None):
            self.label = label
            self.icon = icon
            self.order = order

    class PluginPage:
        def __init__(self, source=None):
            self.source = source

        @classmethod
        def from_folder(cls, folder):
            return cls(folder)

    def _identity_decorator(*_args, **_kwargs):
        def wrap(func):
            return func

        return wrap

    class _On:
        def llm_request(self, *_args, **_kwargs):
            return _identity_decorator()

    class _Register:
        def tool(self, *_args, **_kwargs):
            return _identity_decorator()

        def page(self, *_args, **_kwargs):
            return _identity_decorator()

        def api(self, *_args, **_kwargs):
            return _identity_decorator()

        def static(self, *_args, **_kwargs):
            return _identity_decorator()

        def ws(self, *_args, **_kwargs):
            return _identity_decorator()

        def widget(self, *_args, **_kwargs):
            return _identity_decorator()

    plugin_mod.Priority = Priority
    plugin_mod.BasePlugin = BasePlugin
    plugin_mod.PageMenu = PageMenu
    plugin_mod.PluginPage = PluginPage
    plugin_mod.on = _On()
    plugin_mod.register = _Register()
    plugin_mod.register_tool = plugin_mod.register.tool
    plugin_mod.logger = logging.getLogger("worldbook-tests")

    core.chat = chat
    core.plugin = plugin_mod
    core.prompt_manager = prompt_manager
    core.provider = provider


_install_host_stubs()


class FakeClock:
    """Deterministic replacement for ``time.time``."""

    def __init__(self, start: float = 1_000.0):
        self.now = float(start)

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> float:
        self.now += float(seconds)
        return self.now

    def set(self, value: float) -> float:
        self.now = float(value)
        return self.now


class FakeCtx:
    """Only the one PluginContext method the plugin uses during start-up."""

    def __init__(self, data_dir: Path):
        self._data_dir = Path(data_dir)

    def get_plugin_data_dir(self) -> Path:
        return self._data_dir


class FakeSender:
    def __init__(self, user_id: str = "1001", nickname: str = "Alice"):
        self.user_id = user_id
        self.nickname = nickname
        self.group_nickname = None


class FakeGroup:
    def __init__(self, group_id: str = "2002"):
        self.group_id = group_id


class FakeMessage:
    def __init__(
        self,
        *,
        user_id: str = "1001",
        nickname: str = "Alice",
        group_id: str | None = "2002",
        text: str = "hello",
    ):
        self.sender = FakeSender(user_id, nickname)
        self.group = FakeGroup(group_id) if group_id is not None else None
        self.message_id = "m1"
        self.message_str = text


class FakeEvent:
    """Mirror KiraMessageBatchEvent: the batch itself has no rendered text."""

    def __init__(
        self,
        text: str = "hello",
        *,
        session_id: str = "qq:gm:2002",
        message: FakeMessage | None = None,
    ):
        self.message_str = None
        self.sid = session_id
        if message is None:
            self.messages = [FakeMessage(text=text)]
        else:
            message.message_str = text
            self.messages = [message]
        self.extra = {}


class FakeRequest:
    def __init__(self):
        self.messages = []
        self.system_prompt = []
        self.user_prompt = []


TMP_ROOT = Path(__file__).resolve().parent / "_tmp"
_tmp_counter = itertools.count()


@pytest.fixture()
def tmp_path(request) -> Path:
    """Workspace local replacement for pytest's tmp_path.

    The upstream tmp dir lives outside the sandbox-writable workspace, so the
    plugin tests create their scratch directories next to the tests instead.
    """
    TMP_ROOT.mkdir(parents=True, exist_ok=True)
    safe_name = request.node.name.replace("/", "_").replace("\\", "_")[:60]
    path = TMP_ROOT / f"{next(_tmp_counter):03d}-{safe_name}"
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


@pytest.fixture()
def plugin_dir() -> Path:
    return PLUGIN_DIR


@pytest.fixture()
def data_dir(tmp_path: Path) -> Path:
    path = tmp_path / "plugin_data"
    path.mkdir()
    return path


@pytest.fixture()
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture()
def cfg(data_dir: Path):
    from kira_plugin_worldbook.core.config import PluginConfig

    config = PluginConfig({}, data_dir=data_dir, plugin_dir=PLUGIN_DIR)
    config.ensure_dirs()
    return config


@pytest.fixture()
def store(cfg):
    from kira_plugin_worldbook.core.store import EntryStore

    return EntryStore(cfg.entries_path)


@pytest.fixture()
def lorebook(cfg, store, clock):
    from kira_plugin_worldbook.core.lorebook import Lorebook

    book = Lorebook(cfg, store, clock=clock)
    book.initialize()
    return book


@pytest.fixture()
def sessions(cfg):
    from kira_plugin_worldbook.core.session import SessionCache

    return SessionCache(cfg)


@pytest.fixture()
def engine(cfg, lorebook, sessions):
    from kira_plugin_worldbook.core.engine import WorldbookEngine
    from kira_plugin_worldbook.core.wildcard import create_resolver

    return WorldbookEngine(cfg, lorebook, sessions, create_resolver())


def empty_catalogue(data_dir: Path) -> None:
    """Write an empty catalogue so tests never seed the bundled example book."""
    (data_dir / "entries.json").write_text('{"entries": []}', encoding="utf-8")


@pytest.fixture()
def plugin(data_dir):
    """A started plugin instance backed by a temporary data directory."""
    import asyncio

    from kira_plugin_worldbook.main import WorldbookPlugin

    empty_catalogue(data_dir)
    instance = WorldbookPlugin(FakeCtx(data_dir), {})
    asyncio.run(instance.initialize())
    return instance


@pytest.fixture()
def make_plugin(data_dir):
    """Factory for plugins with custom settings (llm write, inject limit, ...)."""
    import asyncio

    from kira_plugin_worldbook.main import WorldbookPlugin

    def factory(**settings):
        empty_catalogue(data_dir)
        instance = WorldbookPlugin(FakeCtx(data_dir), dict(settings))
        asyncio.run(instance.initialize())
        return instance

    return factory


@pytest.fixture()
def calendar_factory():
    """Install a holiday calendar with fixed data, restoring the global after."""
    from kira_plugin_worldbook.core.holidays import HolidayCalendar, set_calendar

    created = []

    def factory(days: dict[str, bool] | None = None, *, today=None):
        calendar = HolidayCalendar(
            Path("unused"),
            fetch=lambda year: {"days": []},
            today=today,
        )
        payload = {"days": []}
        for day, is_off in (days or {}).items():
            payload["days"].append({"date": day, "isOffDay": is_off})
        calendar._cache[2026] = calendar._parse(payload)
        set_calendar(calendar)
        created.append(calendar)
        return calendar

    yield factory


@pytest.fixture(autouse=True)
def _reset_holiday_calendar():
    yield
    from kira_plugin_worldbook.core import holidays

    holidays._default_calendar = None


__all__ = [
    "PLUGIN_DIR",
    "FakeClock",
    "FakeCtx",
    "FakeEvent",
    "FakeGroup",
    "FakeMessage",
    "FakeRequest",
    "FakeSender",
    "urllib",
]
