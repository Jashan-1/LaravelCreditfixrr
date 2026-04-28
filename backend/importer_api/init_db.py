# import asyncio
# from db import async_engine  # Use 'async_engine' as defined in db.py
# from models import (
#     AnnualCreditReport,
#     AnnualCreditReportAccountHistory
# )  # Import only the two tables we want to create
# from sqlalchemy import text # Import text for raw SQL

# async def enable_uuid_extension():
#     """
#     Safely enables the 'uuid-ossp' extension.
#     """
#     async with async_engine.begin() as conn:
#         # Raw SQL should be wrapped in text()
#         await conn.execute(text('CREATE EXTENSION IF NOT EXISTS "uuid-ossp";'))
#     print("UUID extension enabled.")

# async def create_tables():
#     """
#     Creates only the two new tables: annual_credit_report and annual_credit_report_account_history.
#     Does NOT create or modify the existing users table.
#     """
#     print("Connecting to database...")
#     await enable_uuid_extension()
    
#     async with async_engine.begin() as conn:
#         # Only create the two new tables - skip the users table
#         # Tables will only be created if they don't already exist (checkfirst=True)
#         print("Creating annual_credit_report table...")
#         await conn.run_sync(
#             lambda sync_conn: AnnualCreditReport.__table__.create(sync_conn, checkfirst=True)
#         )
        
#         print("Creating annual_credit_report_account_history table...")
#         await conn.run_sync(
#             lambda sync_conn: AnnualCreditReportAccountHistory.__table__.create(sync_conn, checkfirst=True)
#         )
    
#     print("Tables created successfully.")
#     await async_engine.dispose()

# if __name__ == "__main__":
#     asyncio.run(create_tables())


import asyncio
import sys
from sqlalchemy import text
from db import async_engine  # Use 'async_engine' as defined in db.py

# Import Base AND the specific models you want to remake
from models import (
    Base,
    AnnualCreditReport,
    AnnualCreditReportAccountHistory
)

async def enable_uuid_extension():
    """
    Safely enables the 'uuid-ossp' extension.
    """
    try:
        async with async_engine.begin() as conn:
            await conn.execute(text('CREATE EXTENSION IF NOT EXISTS "uuid-ossp";'))
        print("✅ UUID extension enabled.")
    except Exception as e:
        print(f"⚠️  Could not enable UUID extension (it may already exist): {e}")


async def init_database():
    """
    Drops and recreates ONLY the two specified tables,
    ensuring they match the models.py schema.
    Leaves the 'users' table untouched.
    """
    print("Connecting to database...")
    await enable_uuid_extension()
    
    # Define the specific tables we want to drop and recreate.
    # The order matters for creation, but drop_all is smart.
    tables_to_remake = [
        AnnualCreditReportAccountHistory.__table__,
        AnnualCreditReport.__table__
    ]

    async with async_engine.begin() as conn:
        print("\n--- WARNING: DROPPING TABLES ---")
        # Use Base.metadata.drop_all, but only for the tables we specified
        # This correctly handles foreign key dependencies.
        await conn.run_sync(
            Base.metadata.drop_all,
            tables=tables_to_remake,
            checkfirst=True
        )
        print(f"✅ Dropped: {AnnualCreditReport.__tablename__}")
        print(f"✅ Dropped: {AnnualCreditReportAccountHistory.__tablename__}")

        print("\n--- CREATING TABLES ---")
        # Use Base.metadata.create_all, but only for the tables we specified
        await conn.run_sync(
            Base.metadata.create_all,
            tables=tables_to_remake
        )
        print(f"✅ Created: {AnnualCreditReport.__tablename__}")
        print(f"✅ Created: {AnnualCreditReportAccountHistory.__tablename__}")
    
    print("\nDatabase initialization complete.")
    await async_engine.dispose()

async def main():
    """
    Main function with a safety check.
    """
    print("="*50)
    print("   !!! DESTRUCTIVE ACTION WARNING !!!")
    print("="*50)
    print("This script will permanently DROP and RECREATE the following tables:")
    print(f"  - {AnnualCreditReport.__tablename__}")
    print(f"  - {AnnualCreditReportAccountHistory.__tablename__}")
    print("\nALL DATA in these tables will be LOST.")
    print("The 'users' table will NOT be affected.")
    print("="*50)
    
    confirm = input("Type 'remake' to confirm and continue: ")
    
    if confirm.lower() == 'remake':
        print("\nConfirmation received. Running script...")
        await init_database()
    else:
        print("\nCancelled. No changes were made.")
        sys.exit(0)

if __name__ == "__main__":
    asyncio.run(main())