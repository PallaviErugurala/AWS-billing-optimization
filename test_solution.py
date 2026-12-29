"""End-to-end test on a simulated AWS account (moto). No real AWS, no real data."""
import csv, os
from datetime import datetime, timedelta, timezone
os.environ.update(AWS_ACCESS_KEY_ID="test", AWS_SECRET_ACCESS_KEY="test", AWS_DEFAULT_REGION="ap-south-1",
                  MOTO_EC2_LOAD_DEFAULT_AMIS="false")   # keep the simulated account empty
import boto3
from moto import mock_aws
import prices as P
from scanner import scan
from cleanup import cleanup
from scheduler_lambda import handler, IST
import budget

checks = []
def check(name, ok): checks.append(ok); print("PASS" if ok else "FAIL", "-", name)

with mock_aws():
    ec2, cw = boto3.client("ec2"), boto3.client("cloudwatch")
    now = datetime.now(timezone.utc) + timedelta(days=45)   # age the sample snapshots by 45 days
    az = "ap-south-1a"
    ami = "ami-12c6146b"
    def tg(kind, **t): return [{"ResourceType": kind, "Tags": [{"Key": k, "Value": v} for k, v in t.items()]}]
    res, unused = {}, set()
    def server(name, cpu, net, **t):
        iid = ec2.run_instances(ImageId=ami, InstanceType="t3.large", MinCount=1, MaxCount=1,
                                TagSpecifications=tg("instance", Name=name, **t))["Instances"][0]["InstanceId"]
        for d in range(1, 14):
            for m, v in (("CPUUtilization", cpu), ("NetworkOut", net)):
                cw.put_metric_data(Namespace="AWS/EC2", MetricData=[{"MetricName": m, "Value": v,
                    "Timestamp": now - timedelta(days=d), "Dimensions": [{"Name": "InstanceId", "Value": iid}]}])
        res[name] = iid
    def disk(name, gb, **t):
        res[name] = ec2.create_volume(AvailabilityZone=az, Size=gb, VolumeType="gp3",
                                      TagSpecifications=tg("volume", Name=name, **t))["VolumeId"]
    def snap(name, vol, **t):
        res[name] = ec2.create_snapshot(VolumeId=vol, TagSpecifications=tg("snapshot", Name=name, **t))["SnapshotId"]

    server("prod-web", 55, 9e8, Environment="prod", Customer="CustA", Owner="asha", EndDate="2027-12-31")
    server("prod-api", 40, 6e8, Environment="prod", Customer="CustB", Owner="ravi", EndDate="2027-12-31")
    server("test-active", 35, 2e8, Environment="test", Customer="CustC", Owner="meena", EndDate="2027-06-30")
    server("test-idle-1", 1.5, 2e5)
    server("test-idle-2", 2.2, 3e5)
    disk("disk-data", 200, Customer="CustA", Owner="asha", EndDate="2027-12-31")
    ec2.attach_volume(VolumeId=res["disk-data"], InstanceId=res["prod-web"], Device="/dev/sdf")
    disk("disk-orphan-1", 500); disk("disk-orphan-2", 300)
    for i in (1, 2):
        tmp = ec2.create_volume(AvailabilityZone=az, Size=400, VolumeType="gp3")["VolumeId"]
        snap(f"snap-old-{i}", tmp); ec2.delete_volume(VolumeId=tmp)
    unused = {res[n] for n in ("test-idle-1","test-idle-2","disk-orphan-1","disk-orphan-2","snap-old-1","snap-old-2")}
    assert len(res) == 10

    def monthly():
        """Cost of our ten samples, their root disks and any safety backups."""
        rows = []
        cust = lambda r: {t["Key"]: t["Value"] for t in r.get("Tags", [])}.get("Customer", "")
        owner_of = {}
        for r in ec2.describe_instances()["Reservations"]:
            for i in r["Instances"]:
                owner_of[i["InstanceId"]] = cust(i)
                if i["State"]["Name"] == "running":
                    rows.append((i["InstanceId"], cust(i), P.EC2_HOUR[i["InstanceType"]] * P.HOURS))
        for v in ec2.describe_volumes()["Volumes"]:
            c = cust(v) or (owner_of.get(v["Attachments"][0]["InstanceId"], "") if v["Attachments"] else "")
            rows.append((v["VolumeId"], c, v["Size"] * P.GP3_GB_MONTH))
        for s in ec2.describe_snapshots(OwnerIds=["self"])["Snapshots"]:
            rows.append((s["SnapshotId"], cust(s), s["VolumeSize"] * P.SNAPSHOT_GB_MONTH))
        return rows
    before_rows = monthly(); before = sum(r[2] for r in before_rows)

    found = scan(now=now); ids = {f["id"] for f in found}
    names = {v: k for k, v in res.items()}
    for f in found: print("  found:", names.get(f["id"], f["id"]), "|", f["reason"])
    check(f"unused found {len(ids & unused)}/6", unused <= ids)
    check(f"false positives {len(ids - unused)}", ids == unused)

    def state():
        return (sorted((i["InstanceId"], i["State"]["Name"]) for r in ec2.describe_instances()["Reservations"] for i in r["Instances"]),
                sorted(v["VolumeId"] for v in ec2.describe_volumes()["Volumes"]),
                sorted(s["SnapshotId"] for s in ec2.describe_snapshots(OwnerIds=["self"])["Snapshots"]))
    s0 = state()
    cleanup(set(), apply=True, now=now);  check("no approval: nothing changed", state() == s0)
    cleanup(unused, apply=False, now=now); check("dry run: nothing changed", state() == s0)
    one = res["disk-orphan-1"]
    cleanup({one}, apply=True, now=now)
    check("partial approval: only the approved disk removed", set(s0[1]) - set(state()[1]) == {one} and state()[0] == s0[0])
    for row in cleanup(unused - {one}, apply=True, now=now): print("  action:", names.get(row[0], row[0]), row[1].split(" to ")[0])
    check("nothing flagged after cleanup", scan(now=now) == [])
    check("both deleted disks have a backup", sum(any(t["Key"]=="BackupOf" for t in s.get("Tags",[])) for s in ec2.describe_snapshots(OwnerIds=["self"])["Snapshots"]) == 2)

    after_rows = monthly(); after = sum(r[2] for r in after_rows)
    pct = 100 * (before - after) / before
    print(f"Monthly cost before USD {before:.2f} (INR {before*P.INR:,.0f}); after USD {after:.2f} (INR {after*P.INR:,.0f})")
    print(f"Saving USD {before-after:.2f} (INR {(before-after)*P.INR:,.0f}) = {pct:.1f}%")
    later = sum(s["VolumeSize"]*P.SNAPSHOT_GB_MONTH for s in ec2.describe_snapshots(OwnerIds=["self"])["Snapshots"])
    print(f"Saving after 30-day backups expire: {100*(before-after+later)/before:.1f}%")
    check("saving at least 35%", pct >= 35)
    with open("results/inventory.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n"); w.writerow(["id","customer","monthly_usd"]); w.writerows(after_rows)

    tid = res["test-active"]
    st = lambda i: ec2.describe_instances(InstanceIds=[i])["Reservations"][0]["Instances"][0]["State"]["Name"]
    at = lambda *a: datetime(*a, tzinfo=IST)
    handler({}, None, at(2026,12,23,23)); check("Wed 23:00: test server stopped", st(tid) == "stopped")
    check("night run leaves prod running", st(res["prod-web"]) == st(res["prod-api"]) == "running")
    handler({}, None, at(2026,12,26,11)); check("Saturday: stays stopped", st(tid) == "stopped")
    handler({}, None, at(2026,12,28,9));  check("Mon 09:00: restarted", st(tid) == "running")
    check("idle servers not restarted", st(res["test-idle-1"]) == "stopped")

    n = budget.create("123456789012", 9150, "finance@example.com")
    check("budget alerts at 50/80/100 configured", sorted(x["Threshold"] for x in n) == [50, 80, 100])

print(f"\n{sum(checks)}/{len(checks)} checks passed")
bill = list(csv.DictReader(open("data/sample_bill.csv")))
g = sum(int(r["month4_inr"])-int(r["month1_inr"]) for r in bill)
print("\nSAMPLE bill growth (illustrative):")
for r in sorted(bill, key=lambda r: int(r["month1_inr"])-int(r["month4_inr"])):
    d = int(r["month4_inr"])-int(r["month1_inr"]); print(f"  {r['service']:14} +{d:>7,} {100*d/g:5.1f}%")
