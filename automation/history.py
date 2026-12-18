"""Export a small, payload-free projection of service-side Temporal event histories."""
from temporalio.api.enums.v1 import EventType
from .store import events,base
from harness.state import encode


async def capture(client,name):
    runs=sorted({(e["workflow_id"],e["run_id"]) for e in events(name) if e["event"]=="activity_start"})
    rows=[]
    for wid,rid in runs:
        handle=client.get_workflow_handle(wid,run_id=rid)
        async for event in handle.fetch_history_events():
            kind=EventType.Name(event.event_type).removeprefix("EVENT_TYPE_")
            row=dict(workflow_id=wid,run_id=rid,event_id=event.event_id,
                     time=event.event_time.ToJsonString(),event=kind)
            if kind=="ACTIVITY_TASK_SCHEDULED":
                a=event.activity_task_scheduled_event_attributes
                row.update(activity=a.activity_type.name,max_attempts=a.retry_policy.maximum_attempts,
                           input_bytes=a.input.ByteSize())
            elif kind=="ACTIVITY_TASK_STARTED":
                a=event.activity_task_started_event_attributes
                row.update(attempt=a.attempt,scheduled_id=a.scheduled_event_id)
            elif kind=="ACTIVITY_TASK_COMPLETED":
                a=event.activity_task_completed_event_attributes
                row.update(result_bytes=a.result.ByteSize(),scheduled_id=a.scheduled_event_id)
            rows.append(row)
    path=base(name)/"history.jsonl"
    path.write_bytes("".join(encode(r)+"\n" for r in rows).encode())
    return len(runs)
