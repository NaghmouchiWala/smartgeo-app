from __future__ import annotations

import asyncio

import app.services._playwright_fetcher as playwright_fetcher


def test_acquire_render_slot_waits_for_available_slot(monkeypatch):
    async def run() -> None:
        semaphore = asyncio.Semaphore(1)
        await semaphore.acquire()
        monkeypatch.setattr(playwright_fetcher, "_semaphore", semaphore)

        async def release_slot() -> None:
            await asyncio.sleep(0.01)
            semaphore.release()

        release_task = asyncio.create_task(release_slot())

        acquired = await playwright_fetcher._acquire_render_slot(250)

        assert acquired is True
        assert playwright_fetcher.get_last_render_skip_reason() is None
        semaphore.release()
        await release_task

    asyncio.run(run())


def test_acquire_render_slot_times_out_when_queue_budget_expires(monkeypatch):
    async def run() -> None:
        semaphore = asyncio.Semaphore(1)
        await semaphore.acquire()
        monkeypatch.setattr(playwright_fetcher, "_semaphore", semaphore)

        acquired = await playwright_fetcher._acquire_render_slot(1)

        assert acquired is False
        semaphore.release()

    asyncio.run(run())


def test_fetch_records_queue_timeout_skip_reason(monkeypatch):
    async def run() -> None:
        semaphore = asyncio.Semaphore(1)
        await semaphore.acquire()
        monkeypatch.setattr(playwright_fetcher, "_semaphore", semaphore)
        monkeypatch.setattr(playwright_fetcher, "_playwright_available", True)
        monkeypatch.setattr(playwright_fetcher, "_chromium_broken", False)
        monkeypatch.setattr(playwright_fetcher, "PW_QUEUE_TIMEOUT_MS", 1)

        status, html = await playwright_fetcher.fetch("https://example.com/")

        assert (status, html) == (0, "")
        assert playwright_fetcher.get_last_render_skip_reason() == playwright_fetcher.RENDER_SKIP_QUEUE_TIMEOUT
        semaphore.release()

    asyncio.run(run())
