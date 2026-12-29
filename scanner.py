"""Find idle servers, unattached disks and old or orphaned snapshots. Read-only."""
import json, sys
from datetime import datetime, timedelta, timezone
import boto3

CPU_MAX, NET_MAX, DAYS, OLD_DAYS, MIN_POINTS = 5.0, 5_000_000, 14, 90, 7

def tags(r): return {t["Key"]: t["Value"] for t in r.get("Tags", [])}

def pages(client, op, key, **kw):
    for p in client.get_paginator(op).paginate(**kw):
        yield from p[key]

def daily(cw, iid, metric, stat, now):
    d = cw.get_metric_statistics(Namespace="AWS/EC2", MetricName=metric,
        Dimensions=[{"Name": "InstanceId", "Value": iid}], Statistics=[stat],
        StartTime=now - timedelta(days=DAYS), EndTime=now, Period=86400)
    return [p[stat] for p in d["Datapoints"]]

def scan(region="ap-south-1", now=None):
    now = now or datetime.now(timezone.utc)
    ec2, cw = boto3.client("ec2", region), boto3.client("cloudwatch", region)
    found = []
    def add(kind, rid, reason, t):
        if t.get("Keep", "").lower() == "true": return
        found.append({"type": kind, "id": rid, "name": t.get("Name", ""),
                      "owner": t.get("Owner", "UNKNOWN"), "reason": reason})
    for res in pages(ec2, "describe_instances", "Reservations",
                     Filters=[{"Name": "instance-state-name", "Values": ["running"]}]):
        for i in res["Instances"]:
            iid = i["InstanceId"]
            cpu = daily(cw, iid, "CPUUtilization", "Maximum", now)
            net = daily(cw, iid, "NetworkOut", "Sum", now)
            # Too little history means "unknown", never "idle".
            if len(cpu) >= MIN_POINTS and len(net) >= MIN_POINTS and max(cpu) < CPU_MAX and max(net) < NET_MAX:
                add("server", iid, f"peak CPU {max(cpu):.1f}% over {len(cpu)} days", tags(i))
    volumes = list(pages(ec2, "describe_volumes", "Volumes"))
    for v in volumes:
        if v["State"] == "available":
            add("disk", v["VolumeId"], f"not attached, {v['Size']} GB", tags(v))
    live = {v["VolumeId"] for v in volumes}
    in_ami = {m["Ebs"]["SnapshotId"] for im in ec2.describe_images(Owners=["self"])["Images"]
              for m in im.get("BlockDeviceMappings", []) if "SnapshotId" in m.get("Ebs", {})}
    for s in pages(ec2, "describe_snapshots", "Snapshots", OwnerIds=["self"]):
        t, age = tags(s), (now - s["StartTime"]).days
        if s["SnapshotId"] in in_ami: continue
        if "DeleteAfter" in t and now.date().isoformat() <= t["DeleteAfter"]: continue
        orphan = s["VolumeId"] not in live
        if (orphan and age >= 30) or age >= OLD_DAYS:
            add("snapshot", s["SnapshotId"], f"{age} days old" + (", source disk deleted" if orphan else ""), t)
    return found

if __name__ == "__main__":
    json.dump(scan(), sys.stdout, indent=2)
