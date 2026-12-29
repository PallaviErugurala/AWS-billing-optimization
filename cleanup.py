"""Act only on IDs a person has approved. Default is a dry run."""
from datetime import datetime, timedelta, timezone
import boto3
from scanner import scan

def cleanup(approved, apply=False, region="ap-south-1", now=None):
    now = now or datetime.now(timezone.utc)
    ec2, log = boto3.client("ec2", region), []
    for f in scan(region, now):                 # re-check: state may have changed since approval
        rid = f["id"]
        if rid not in approved: log.append((rid, "skipped: not approved")); continue
        if not apply:           log.append((rid, "dry run: would act")); continue
        if f["type"] == "server":
            ec2.stop_instances(InstanceIds=[rid])          # reversible, never terminate
            ec2.create_tags(Resources=[rid], Tags=[{"Key": "StoppedBy", "Value": "cleanup"}])
            log.append((rid, "stopped"))
        elif f["type"] == "disk":
            keep = (now + timedelta(days=30)).date().isoformat()
            snap = ec2.create_snapshot(VolumeId=rid, TagSpecifications=[{"ResourceType": "snapshot",
                   "Tags": [{"Key": "DeleteAfter", "Value": keep}, {"Key": "BackupOf", "Value": rid}]}])["SnapshotId"]
            ec2.get_waiter("snapshot_completed").wait(SnapshotIds=[snap])
            ec2.delete_volume(VolumeId=rid)
            log.append((rid, f"backed up to {snap}, deleted"))
        else:
            ec2.delete_snapshot(SnapshotId=rid)
            log.append((rid, "deleted"))
    return log

if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("approved_file", help="one approved resource ID per line")
    p.add_argument("--apply", action="store_true")
    a = p.parse_args()
    for row in cleanup({l.strip() for l in open(a.approved_file) if l.strip()}, a.apply): print(*row)
