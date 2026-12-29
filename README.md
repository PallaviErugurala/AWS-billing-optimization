<<<<<<< HEAD
# BC0401 AWS waste cleanup (sample data only)
Setup: pip install boto3 "moto[ec2]"   |   Java 17+
Test (simulated AWS, no account needed): python3 test_solution.py ; javac CostByCustomer.java ; java CostByCustomer results/inventory.csv

Real TEST account use (not yet tried on real AWS):
1. python3 scanner.py > findings.json          (read-only)
2. Owners review; put approved IDs in approved.txt
3. python3 cleanup.py approved.txt             (dry run)   then add --apply
4. python3 tagger.py labels.csv                (header: id,Customer,Owner,EndDate)
5. Deploy scheduler_lambda.py, hourly EventBridge rule; test servers need tag Environment=test.
   Lambda role needs ec2 DescribeInstances, StartInstances, StopInstances, CreateTags, DeleteTags.
6. python3 budget.py ACCOUNT_ID 9150 email
7. Attach policy/require_tags_scp.json as a Service Control Policy to a test OU first (not tested here).
   It does not apply to the management account, and may block tools that launch without tags.
New resources have no CloudWatch history, so idle servers are only reported after 7 daily data points.
Put Keep=true on anything that must never be flagged.
=======
# AWS-billing-optimization
AWS-billing-optimization
>>>>>>> e14a645ab5c9fd95f62b29118f0ce720f33ffb03
