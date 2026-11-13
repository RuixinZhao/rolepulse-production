import asyncio
from types import SimpleNamespace
from app.core.config import Settings
from app.services.emerging_role_radar.prototype_radar import PrototypeDiscoveryTasks


def test_cancel_running_scan_prevents_completion_callback():
    async def scenario():
        started = asyncio.Event()
        interrupted = asyncio.Event()
        results = []
        async def discover(_):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                interrupted.set()
        tasks = PrototypeDiscoveryTasks(Settings(), report_callback=results.append)
        tasks._radar = SimpleNamespace(discover=discover)
        task = tasks.create(None)
        await started.wait()
        assert tasks.cancel(task['task_id'])['status'] == 'cancelled'
        await interrupted.wait()
        await asyncio.sleep(0)
        assert tasks.get(task['task_id'])['status'] == 'cancelled'
        assert tasks.cancel(task['task_id'])['status'] == 'cancelled'
        assert results == []
    asyncio.run(scenario())
