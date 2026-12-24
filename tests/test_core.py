import json
import sys
from pathlib import Path

import jsonschema
import pytest

from kirabridge_app_adapters import Adapter, HostError, NotDispatched, Param, invoke, permission
from kirabridge_app_adapters.registry import (
    EXCLUDED,
    catalog,
    default_adapters,
    module_descriptor,
)

SCHEMA = json.loads(
    (Path(__file__).parent / "fixtures/module-descriptor.v1.schema.json").read_text()
)


def make(effect, handler, params=None, platforms=(sys.platform,)):
    adapter = Adapter()
    adapter.id, adapter.interface, adapter.platforms = "test.fake", "fake", platforms
    adapter.add("op", effect, handler, params)
    return adapter


def call(adapter, params=None):
    return invoke(adapter, "op", params, grants={permission(adapter, adapter.operations["op"])})


def raising(exc):
    def handler(params, timeout):
        raise exc

    return handler


def test_nothing_runs_without_grant():
    calls = []
    adapter = make("write", lambda p, t: calls.append(p))
    result = invoke(adapter, "op", {}, grants={"app-adapters:test.fake:read"})
    assert (result.status, result.error, calls) == ("rejected", "permission_not_granted", [])


@pytest.mark.parametrize(
    "params",
    [{}, {"n": "1"}, {"n": True}, {"n": 1, "extra": 1}, {"n": 1, "p": "relative"},
     {"n": 1, "p": "/a\x00b"}],
)
def test_invalid_parameters_are_rejected_before_dispatch(params):
    calls = []
    adapter = make("write", lambda p, t: calls.append(p),
                   {"n": Param("integer"), "p": Param("path", required=False)})
    assert call(adapter, params).status == "rejected"
    assert calls == []


@pytest.mark.parametrize(
    ("effect", "exc", "status", "alternative"),
    [
        ("write", NotDispatched("endpoint_unavailable"), "unavailable", True),
        ("write", NotDispatched("target_not_unique"), "rejected", False),
        ("write", HostError("timeout"), "unknown", False),
        ("execute", RuntimeError("boom"), "unknown", False),
        ("read", HostError("timeout"), "failed", False),
    ],
)
def test_outcome_classification(effect, exc, status, alternative):
    result = call(make(effect, raising(exc)))
    assert (result.status, result.may_try_alternative) == (status, alternative)


def test_foreign_platform_is_unavailable():
    other = "linux" if sys.platform != "linux" else "win32"
    assert call(make("read", lambda p, t: 1, platforms=(other,))).status == "unavailable"


def test_every_descriptor_matches_kirabridge_schema():
    validator = jsonschema.Draft202012Validator(
        SCHEMA, format_checker=jsonschema.FormatChecker()
    )
    for adapter in default_adapters():
        validator.validate(module_descriptor(adapter, probe=False))


def test_probe_descriptor_and_catalog_are_serialisable():
    adapters = default_adapters()
    assert len({a.id for a in adapters}) == len(adapters)
    json.dumps(catalog(adapters))
    for adapter in adapters:
        jsonschema.validate(module_descriptor(adapter), SCHEMA)


def test_excluded_adapters_are_not_shipped():
    assert not {a.id for a in default_adapters()} & set(EXCLUDED)
    package = Path(__file__).parents[1] / "src/kirabridge_app_adapters"
    for source in package.rglob("*.py"):
        assert "import bpy" not in source.read_text(encoding="utf-8"), source


def test_grants_that_could_reach_any_app_or_run_code_stay_separate():
    found = {a.id: a for a in default_adapters()}
    assert set(found["macos.osa"].operations) == {"probe", "app_info"}
    run = found["macos.shortcuts"].operations["run"]
    assert permission(found["macos.shortcuts"], run).endswith(":code")


def test_distribution_carries_its_licence():
    root = Path(__file__).parents[1]
    title = "Netzwerkpunkt Personal Use License 1.0"
    assert (root / "LICENSE").read_text(encoding="utf-8").startswith(title)
    assert title in (root / "README.md").read_text(encoding="utf-8")
    project = (root / "pyproject.toml").read_text(encoding="utf-8")
    assert 'license = "LicenseRef-Netzwerkpunkt-Personal-Use-1.0"' in project
