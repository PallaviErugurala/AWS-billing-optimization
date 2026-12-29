"""Apply Customer, Owner, EndDate labels from a CSV filled in by people: id,Customer,Owner,EndDate"""
import csv, sys, boto3
def apply_tags(path, region="ap-south-1"):
    ec2, n = boto3.client("ec2", region), 0
    for row in csv.DictReader(open(path)):
        rid = row.pop("id")
        ec2.create_tags(Resources=[rid], Tags=[{"Key": k, "Value": v} for k, v in row.items() if v]); n += 1
    return n
if __name__ == "__main__":
    print(apply_tags(sys.argv[1]), "resources tagged")
