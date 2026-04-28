# importers/schemas.py

# Schema for the main "Personal Information" section

PERSONAL_INFO_SCHEMA = {
    "type": "object",
    "properties": {
        "names": {"type": "array", "items": {"type": "string"}},
        "dob": {"type": ["string", "null"], "format": "date"},
        "ssn": {"type": ["string", "null"]},
        "current_addresses": {"type": "array", "items": {"type": "string"}},
        "previous_addresses": {"type": "array", "items": {"type": "string"}},
        "phone_numbers": {"type": "array", "items": {"type": "string"}},
        "employers": {"type": "array", "items": {"type": "string"}}
    }
}

# Schema for "Public Records"
PUBLIC_RECORDS_SCHEMA = {
    "type": "object",
    "properties": {
        "records": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "record_type": {"type": "string"},
                    "status": {"type": "string"},
                    "date_filed": {"type": "string"},
                    "details": {"type": "string"},
                },
            },
        }
    },
    "required": ["records"],
}

# Schema for "Inquiries"
INQUIRIES_SCHEMA = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "company_name": {"type": "string"},
            "date_of_inquiry": {"type": "string"},
        }
    }
}

# Schema for ONE account in "Account History"
ACCOUNT_SCHEMA = {
    "type": "object",
    "properties": {
        "furnisher_name": {"type": "string"},
        "account_number": {"type": "string"},
        "account_type": {"type": "string"},
        "account_status": {"type": "string"},
        "date_opened": {
        "type": ["string", "null"],
        "format": "date",
        "description": "Date account was opened, in MM/DD/YYYY format"
        },
        "balance": {"type": "number"},
        "credit_limit": {"type": "number"},
        "monthly_payment": {"type": "number"},
        "past_due": {"type": "number"},
        "payment_history": {"type": "object", "description": "A JSON object representing the payment grid, e.g., {'Jan 2024': 'OK', 'Feb 2024': '30'}"},
        "raw_text": {"type": "string", "description": "The full original text chunk for this account."}
    },
    "required": ["furnisher_name", "account_number", "account_status"]
}
