import asyncio
import sys
import os
from uuid import uuid4

# Add backend to path so we can import app
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select
from app.db.session import SessionLocal
from app.models.domain import EmailAccount

async def seed_accounts():
    async with SessionLocal() as session:
        accounts = [
            {"email": "prithvirajiitbhu@gmail.com", "display_name": "Prithviraj"},
            {"email": "outreach1@brand.com", "display_name": "Outreach Team 1"},
            {"email": "outreach2@brand.com", "display_name": "Outreach Team 2"},
            {"email": "outreach3@brand.com", "display_name": "Outreach Team 3"},
        ]
        
        for acc_data in accounts:
            result = await session.execute(
                select(EmailAccount).where(EmailAccount.email == acc_data["email"])
            )
            acc = result.scalar_one_or_none()
            
            if not acc:
                print(f"Creating account {acc_data['email']}...")
                acc = EmailAccount(
                    id=uuid4(),
                    email=acc_data["email"],
                    display_name=acc_data["display_name"],
                    oauth_credentials_encrypted="DUMMY_ENCRYPTED_DATA",
                    is_active=True
                )
                session.add(acc)
            else:
                print(f"Account {acc_data['email']} already exists.")

        await session.commit()
        print("Account seeding completed successfully!")

if __name__ == "__main__":
    asyncio.run(seed_accounts())
