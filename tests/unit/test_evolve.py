"""自进化单测：样本门槛、按命中率重排、跨执行持久化、坏缓存自愈。"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from screen_fixtures import HOME_XML  # noqa: E402

from vigil.locator import EvolveCache, Locator, SourceStat
from vigil.perception import Screen

MISS_RID = "com.vendor.app:id/not_here"


def _locator(cache: EvolveCache) -> Locator:
    """L1 必然落空、L2 必然命中的链：用来制造稳定的命中率差异。"""
    return Locator().or_xml(rid=MISS_RID).or_text("登录").with_evolve(cache)


def test_chain_key_is_order_independent() -> None:
    assert EvolveCache.chain_key(["a", "b"]) == EvolveCache.chain_key(["b", "a"])


def test_hit_rate_calculation() -> None:
    stat = SourceStat(hits=3, samples=4)

    assert stat.hit_rate == 0.75
    assert SourceStat().hit_rate == 0.0
    assert stat.to_dict() == {"hits": 3, "samples": 4}


def test_no_reorder_without_stats() -> None:
    cache = EvolveCache()

    ordered, applied = cache.order("k", ["a", "b"])

    assert ordered == ["a", "b"]
    assert applied is False


def test_disabled_cache_never_reorders() -> None:
    cache = EvolveCache(enabled=False)
    cache.record("k", "b", hit=True)
    cache.record("k", "b", hit=True)
    cache.record("k", "b", hit=True)

    ordered, applied = cache.order("k", ["a", "b"])

    assert ordered == ["a", "b"]
    assert applied is False


def test_single_source_chain_never_reorders() -> None:
    cache = EvolveCache()
    for _ in range(5):
        cache.record("k", "a", hit=False)

    ordered, applied = cache.order("k", ["a"])

    assert ordered == ["a"]
    assert applied is False


def test_miss_records_a_sample_for_every_tried_alias(
    make_screen: Callable[..., Screen],
) -> None:
    """试过但没命中的源必须被记样本，否则永远不会被降权。"""
    cache = EvolveCache()
    screen = make_screen()

    Locator().or_xml(rid=MISS_RID).or_text("也不存在").with_evolve(cache).resolve(screen)

    chain_key = EvolveCache.chain_key([f"L1:xml:rid={MISS_RID}", "L2:ocr:也不存在"])
    assert cache.stat(chain_key, f"L1:xml:rid={MISS_RID}").samples == 1
    assert cache.stat(chain_key, "L2:ocr:也不存在").samples == 1
    assert cache.stat(chain_key, "L2:ocr:也不存在").hits == 0


def test_reorder_after_enough_samples(make_screen: Callable[..., Screen]) -> None:
    """L1 连续落空、L2 连续命中各 3 次后，顺序应被重排成 L2 优先。"""
    cache = EvolveCache(min_samples=3)
    screen = make_screen()
    locator = _locator(cache)

    for _ in range(3):
        locator.resolve(screen)

    result = locator.resolve(screen)

    assert result.evolved is True
    assert result.level == "L2"
    assert result.matched_index == 0
    assert len(result.tried) == 1  # 第一个源就命中，第二个源不必再试


def test_reorder_happens_at_exactly_three_samples(make_screen: Callable[..., Screen]) -> None:
    cache = EvolveCache(min_samples=3)
    screen = make_screen()
    locator = _locator(cache)

    for _ in range(2):
        locator.resolve(screen)
    before = locator.resolve(screen)  # 第 3 次：统计发生在解析之前，仍是旧顺序
    after = locator.resolve(screen)

    assert before.evolved is False
    assert before.matched_index == 1
    assert after.evolved is True
    assert after.matched_index == 0


def test_persistence_round_trip(make_screen: Callable[..., Screen], tmp_path: Path) -> None:
    path = tmp_path / "hits.json"
    cache = EvolveCache(path=path, min_samples=3)
    screen = make_screen()

    for _ in range(3):
        _locator(cache).resolve(screen)
    cache.save()

    reloaded = EvolveCache(path=path, min_samples=3).load()
    result = _locator(reloaded).resolve(screen)

    assert path.is_file()
    assert result.evolved is True
    assert result.matched_index == 0
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["version"] == 1
    assert payload["min_samples"] == 3
    assert len(payload["chains"]) == 1


def test_broken_cache_file_is_discarded(tmp_path: Path) -> None:
    path = tmp_path / "hits.json"
    path.write_text("{ 这不是 JSON", encoding="utf-8")

    cache = EvolveCache(path=path).load()

    assert cache.chains == {}


def test_unknown_format_version_is_discarded(tmp_path: Path) -> None:
    path = tmp_path / "hits.json"
    path.write_text(json.dumps({"version": 999, "chains": {"k": {}}}), encoding="utf-8")

    cache = EvolveCache(path=path).load()

    assert cache.chains == {}


def test_save_without_path_is_noop(make_screen: Callable[..., Screen]) -> None:
    cache = EvolveCache(path=None)

    cache.save()  # 不应抛异常

    assert cache.path is None


def test_load_without_path_is_noop() -> None:
    assert EvolveCache(path=None).load().chains == {}


def test_cache_drops_invalid_alias_entries(tmp_path: Path) -> None:
    path = tmp_path / "hits.json"
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "chains": {"k": {"ok": {"hits": 1, "samples": 2}, "bad": "不是对象"}},
            }
        ),
        encoding="utf-8",
    )

    cache = EvolveCache(path=path).load()

    assert set(cache.chains["k"]) == {"ok"}


def test_missing_cache_file_is_fine(tmp_path: Path) -> None:
    assert EvolveCache(path=tmp_path / "nope.json").load().chains == {}


def test_empty_screen_xml_still_resolves_by_ocr(make_screen: Callable[..., Screen]) -> None:
    """没有 UI 树时 L1 全落空，L2 仍要能兜住（这正是分层证据源的意义）。"""
    screen = make_screen(xml=None)

    result = Locator().or_xml(rid=MISS_RID).or_text("登录").resolve(screen)

    assert result.level == "L2"
    assert result.element is not None


def test_home_xml_constant_is_parseable() -> None:
    assert "resource-id" in HOME_XML
