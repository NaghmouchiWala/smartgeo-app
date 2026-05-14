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
