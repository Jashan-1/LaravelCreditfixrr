import os
import sys
import django
import json
from dotenv import load_dotenv

# Setup Django environment
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
load_dotenv()
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'insights.settings')
django.setup()

from engine_api.violation_scanner import run_card_advisor_agent

def test_card_advisor():
    mock_cards = [
        {
            "account_id": "111",
            "furnisher_name": "Chase Bank",
            "status": "Open",
            "balance": "500.00",
            "limit": "10000.00",
            "utilization_ratio": 5.0,
            "account_age_months": 60,
            "payment_status": "Current"
        },
        {
            "account_id": "222",
            "furnisher_name": "Capital One",
            "status": "Open",
            "balance": "4800.00",
            "limit": "5000.00",
            "utilization_ratio": 96.0,
            "account_age_months": 12,
            "payment_status": "Current"
        },
        {
            "account_id": "333",
            "furnisher_name": "First Premier Bank",
            "status": "Closed",
            "balance": "200.00",
            "limit": "500.00",
            "utilization_ratio": 40.0,
            "account_age_months": 24,
            "payment_status": "Charge Off"
        }
    ]

    print("Running Card Management Advisor on 3 mock credit cards...")
    print("-" * 50)
    try:
        response, usage = run_card_advisor_agent(mock_cards)
        
        print("\n=== AI RESPONSE ===")
        print(json.dumps(response, indent=2))
        
        print("\n=== TOKEN USAGE ===")
        print(json.dumps(usage, indent=2))
        print("\nTest completed successfully!")
        
    except Exception as e:
        print(f"\nError occurred: {e}")

if __name__ == "__main__":
    test_card_advisor()
