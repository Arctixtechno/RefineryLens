import importlib.util
import itertools

import pytest

from refinerylens.api import engine as eng
from refinerylens.api.stub_engine import StubEngine


def test_stub_satisfies_protocol():
    assert isinstance(StubEngine(), eng.EngineBackend)


def test_get_engine_forced_stub(monkeypatch):
    monkeypatch.setenv("REFINERYLENS_ENGINE", "stub")
    eng.get_engine.cache_clear()
    try:
        assert eng.get_engine().name == "stub"
    finally:
        eng.get_engine.cache_clear()


def test_stub_balances_close():
    e = StubEngine()
    prices = e.default_prices()
    for crude, ref in itertools.product(e.list_crudes(), e.list_refineries()):
        out = e.run(crude, ref, prices)
        if out.feasible:
            total = sum(out.yields_vol.values())
            assert 0.95 < total < 1.06, (crude.id, ref.id, total)
            assert all(v >= 0 for v in out.yields_vol.values())


def _core_present() -> bool:
    try:
        return importlib.util.find_spec("refinerylens.model.run") is not None
    except ModuleNotFoundError:
        return False


CORE_PRESENT = _core_present()


@pytest.mark.skipif(not CORE_PRESENT, reason="core engine not merged yet")
def test_core_adapter_contract():
    from refinerylens.api.core_adapter import CoreAdapter

    core = CoreAdapter()
    assert isinstance(core, eng.EngineBackend)
    crudes, refs = core.list_crudes(), core.list_refineries()
    assert crudes and refs
    out = core.run(crudes[0], refs[0], core.default_prices())
    assert out.crude_id == crudes[0].id
