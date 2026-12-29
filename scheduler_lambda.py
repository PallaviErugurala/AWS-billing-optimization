"""Run hourly by EventBridge. Test servers run Mon-Fri 09:00-20:00 IST only."""
from datetime import datetime, timedelta, timezone
import boto3
IST = timezone(timedelta(hours=5, minutes=30))

def handler(event, context, now=None):
    now = (now or datetime.now(timezone.utc)).astimezone(IST)
    working = now.weekday() < 5 and 9 <= now.hour < 20
    ec2 = boto3.client("ec2")
    ids = {"start": [], "stop": []}
    for p in ec2.get_paginator("describe_instances").paginate(Filters=[{"Name": "tag:Environment", "Values": ["test"]}]):
        for r in p["Reservations"]:
            for i in r["Instances"]:
                t = {x["Key"]: x["Value"] for x in i.get("Tags", [])}
                state = i["State"]["Name"]
                expired = t.get("EndDate", "9999") < now.date().isoformat()
                if state == "running" and (expired or not working):
                    ids["stop"].append(i["InstanceId"])
                elif state == "stopped" and working and not expired and t.get("StoppedBy") == "scheduler":
                    ids["start"].append(i["InstanceId"])   # only restart what the scheduler stopped
    if ids["stop"]:
        ec2.stop_instances(InstanceIds=ids["stop"])
        ec2.create_tags(Resources=ids["stop"], Tags=[{"Key": "StoppedBy", "Value": "scheduler"}])
    if ids["start"]:
        ec2.start_instances(InstanceIds=ids["start"])
        ec2.delete_tags(Resources=ids["start"], Tags=[{"Key": "StoppedBy"}])
    return ids
