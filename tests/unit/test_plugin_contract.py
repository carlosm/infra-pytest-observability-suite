from __future__ import annotations

import pytest

pytest_plugins = ["pytester"]
pytestmark = pytest.mark.unit


def test_plugin_rejects_unmarked_or_dual_marked_test(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        test_unmarked="""
        def test_oops():
            assert True
        """
    )
    res = pytester.runpytest()
    assert res.ret != 0
    res.stderr.fnmatch_lines(["*must carry @pytest.mark.unit or @pytest.mark.integration*"])

    pytester.makepyfile(
        test_both="""
        import pytest
        @pytest.mark.unit
        @pytest.mark.integration
        def test_dual():
            assert True
        """
    )
    res2 = pytester.runpytest("test_both.py")
    assert res2.ret != 0
    res2.stderr.fnmatch_lines(["*cannot be marked both 'unit' and 'integration'*"])


def test_plugin_require_stack_turns_unreachable_into_fail(pytester: pytest.Pytester) -> None:
    pytester.makeconftest(
        """
        from obs_contract.clients.prometheus import PrometheusClient

        def pytest_sessionstart(session):
            PrometheusClient.ready = lambda self: False
        """
    )
    pytester.makepyfile(
        test_int="""
        import pytest
        @pytest.mark.integration
        def test_prom(prom):
            assert prom
        """
    )
    res = pytester.runpytest("--obs-require-stack")
    assert res.ret != 0
    res.stdout.fnmatch_lines(["*Observability backend 'prometheus' is unreachable.*"])
