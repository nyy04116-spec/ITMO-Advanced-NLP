"""Temporal histories contain identifiers, clocks and counts only."""
from datetime import timedelta
from temporalio import workflow
from temporalio.common import RetryPolicy


async def step(name, payload):
    return await workflow.execute_activity(name,payload,
        start_to_close_timeout=timedelta(minutes=9),
        schedule_to_close_timeout=timedelta(minutes=30),
        heartbeat_timeout=timedelta(seconds=15),
        retry_policy=RetryPolicy(initial_interval=timedelta(seconds=2),
            maximum_interval=timedelta(seconds=5),maximum_attempts=3))


@workflow.defn
class FileArrival:
    @workflow.run
    async def run(self,event:dict)->dict:
        return await step("index_arrival",event)


@workflow.defn
class TopicPeriod:
    @workflow.run
    async def run(self,config:dict)->dict:
        info=workflow.info()
        data=dict(config,period=info.workflow_id,started=info.start_time.isoformat())
        frozen=await step("freeze_scope",data)
        await step("analyze_scope",frozen)
        return await step("publish_report",frozen)
