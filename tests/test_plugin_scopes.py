import pytest

from meshfu.plugin_host import scopes as S


def test_parse_and_cover():
    g = S.parse(["messages:send@mt1?rate=lora:6/h", "positions:read@all?precision=1500m", "internet:fetch@api.weather.gov,api.open-meteo.com"])
    assert S.find(g, "messages:send@mt1/channel/3").text.startswith("messages:send@mt1")
    assert S.find(g, "messages:send@mc2/channel/0") is None
    assert S.find(g, "internet:fetch@api.open-meteo.com")
    assert S.find(g, "internet:fetch@evil.example") is None
    assert S.find(g, "positions:read@mt1")
    with pytest.raises(S.PermissionDenied):
        S.check(g, "messages:read@mt1")


def test_narrow_grant_never_covers_everything():
    g = S.parse(["nodes:read@mt1"])
    assert S.find(g, "nodes:read") is None
    assert S.find(g, "nodes:read@mt1")


def test_narrowest_grant_wins():
    g = S.parse(["positions:read@all?precision=10km", "positions:read@mt1?precision=100m"])
    assert S.find(g, "positions:read@mt1").params["precision"] == "100m"
    assert S.find(g, "positions:read@mc2").params["precision"] == "10km"


def test_never_and_named_only():
    for bad in ("accounts:read", "settings:write", "positions:request@all", "positions:request", "nodes:fly", "messages:send?colour=red"):
        with pytest.raises(S.ScopeError):
            S.Scope(bad)
    assert S.Scope("positions:request@mt1/!abcd1234")


def test_precision_rounds_up_and_blurs_to_cell_centre():
    assert S.precision_bits("exact") == 32 and S.precision_bits("none") == 0
    assert S.precision_bits("1500m") == 13          # 1458 m is finer than asked, so the next coarser step
    assert S.precision_bits("1458m") == 14
    assert S.precision_bits("3km") == 12
    assert S.precision_bits("100km") == 10
    a = S.blur(44.2601, -72.5754, 14)
    b = S.blur(44.2602, -72.5753, 14)
    assert a == b                                   # the same cell gives the same answer every time
    assert abs(a[0] - 44.2601) < 0.02 and abs(a[1] + 72.5754) < 0.02
    assert S.blur(44.2601, -72.5754, 32) == (44.2601, -72.5754)
    assert S.blur(44.2601, -72.5754, 0) == (None, None)
    s = S.blur(-33.8688, 151.2093, 12)              # southern and eastern hemispheres
    assert abs(s[0] + 33.8688) < 0.06 and abs(s[1] - 151.2093) < 0.06


def test_rates_by_kind_and_defaults():
    g = S.Scope("messages:send@mt1?rate=lora:6/h,ip:60/h")
    assert S.limits_for(g, "lora") == [(6, 3600)]
    assert S.limits_for(g, "hf") == [(3, 3600)]      # not named: the default for its kind
    g2 = S.Scope("messages:send@mt1?rate=1/m")
    assert S.limits_for(g2, "lora") == [(1, 60)]
    assert S.limits_for(None, "other") == [(10, 3600)]


def test_buckets():
    t = [0.0]
    b = S.Buckets(clock=lambda: t[0])
    for _ in range(3):
        b.take("k", [(3, 60)])
    with pytest.raises(S.RateLimited) as e:
        b.take("k", [(3, 60)])
    assert 19 < e.value.retry_after <= 20.1
    t[0] = 20.0
    b.take("k", [(3, 60)])                          # one token back after a third of the period


def test_a_rate_of_zero_refuses_instead_of_failing():
    g = S.Scope("messages:send?rate=lora:0/h")
    with pytest.raises(S.RateLimited):
        S.Buckets().take("k", S.limits_for(g, "lora"))
