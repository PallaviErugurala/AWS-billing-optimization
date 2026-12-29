import sys, boto3
def create(account, limit_usd, email):
    b = boto3.client("budgets", "us-east-1")
    b.create_budget(AccountId=account,
        Budget={"BudgetName": "agency-monthly", "BudgetType": "COST", "TimeUnit": "MONTHLY",
                "BudgetLimit": {"Amount": str(limit_usd), "Unit": "USD"}},
        NotificationsWithSubscribers=[{"Notification": {"NotificationType": "ACTUAL",
            "ComparisonOperator": "GREATER_THAN", "Threshold": t, "ThresholdType": "PERCENTAGE"},
            "Subscribers": [{"SubscriptionType": "EMAIL", "Address": email}]} for t in (50, 80, 100)])
    return b.describe_notifications_for_budget(AccountId=account, BudgetName="agency-monthly")["Notifications"]
if __name__ == "__main__":
    create(sys.argv[1], float(sys.argv[2]), sys.argv[3])
