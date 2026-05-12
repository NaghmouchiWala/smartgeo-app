from __future__ import annotations

from app.services.crawl_worker import _should_hard_fail_on_consecutive_fail


def test_consecutive_fail_guard_allows_late_low_ratio_url_cluster():
    assert (
        _should_hard_fail_on_consecutive_fail(
            consecutive_fail=21,
            fail_total=37,
            fetched_total=211,
            concurrency=4,
        )
        is False
    )


def test_consecutive_fail_guard_fails_early_cluster_before_enough_successes():
    assert (
        _should_hard_fail_on_consecutive_fail(
            consecutive_fail=21,
            fail_total=21,
            fetched_total=4,
            concurrency=4,
        )
        is True
    )


def test_consecutive_fail_guard_fails_late_high_ratio_cluster():
    assert (
        _should_hard_fail_on_consecutive_fail(
            consecutive_fail=21,
            fail_total=95,
            fetched_total=50,
            concurrency=4,
        )
        is True
    )
