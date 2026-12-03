import importlib.util

import pytest

# Skip the API suite cleanly when the optional "api" extra isn't installed.
if importlib.util.find_spec("fastapi") is None or importlib.util.find_spec("httpx") is None:
    collect_ignore_glob = ["test_*.py"]
else:
    from fastapi.testclient import TestClient

    from refinerylens.api.config import Settings
    from refinerylens.api.main import create_app
    from refinerylens.api.stub_engine import StubEngine

KEY = "test-key"


@pytest.fixture
def engine():
    return StubEngine()


@pytest.fixture
def client(engine):
    settings = Settings(api_keys=frozenset({KEY}), auth_mode="enabled", cors_origins=())
    with TestClient(create_app(engine=engine, settings=settings)) as c:
        c.headers["X-API-Key"] = KEY
        yield c


@pytest.fixture
def anon(engine):
    settings = Settings(api_keys=frozenset({KEY}), auth_mode="enabled", cors_origins=())
    with TestClient(create_app(engine=engine, settings=settings)) as c:
        yield c
