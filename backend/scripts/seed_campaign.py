import asyncio
import sys
import os
from uuid import uuid4

# Add backend to path so we can import app
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select
from app.db.session import SessionLocal
from app.models.domain import FollowupCampaign, FollowupStage

async def seed_campaign():
    async with SessionLocal() as session:
        # Check if campaign already exists
        result = await session.execute(
            select(FollowupCampaign).where(FollowupCampaign.name == "Creator Outreach")
        )
        campaign = result.scalar_one_or_none()
        
        if not campaign:
            print("Creating 'Creator Outreach' campaign...")
            campaign = FollowupCampaign(
                id=uuid4(),
                name="Creator Outreach",
                description="Automated follow-ups for TikTok affiliate creators",
                is_active=True,
                max_stages=2
            )
            session.add(campaign)
            await session.flush()
        else:
            print("Campaign 'Creator Outreach' already exists.")

        # Stage 1: Initial reply (sent immediately after classification)
        result = await session.execute(
            select(FollowupStage).where(
                FollowupStage.campaign_id == campaign.id,
                FollowupStage.stage_number == 1
            )
        )
        stage1 = result.scalar_one_or_none()
        
        if not stage1:
            print("Creating Stage 1...")
            stage1 = FollowupStage(
                id=uuid4(),
                campaign_id=campaign.id,
                stage_number=1,
                delay_hours=0, # Initial reply is immediate
                subject_template="Re: {{subject}}",
                body_template="Could you share your WhatsApp contact and address with me? I will ask my team to connect with you immediately.",
                is_active=True
            )
            session.add(stage1)
        else:
            print("Stage 1 already exists.")

        # Stage 2: First Follow-Up (after 1 day if no response)
        result = await session.execute(
            select(FollowupStage).where(
                FollowupStage.campaign_id == campaign.id,
                FollowupStage.stage_number == 2
            )
        )
        stage2 = result.scalar_one_or_none()
        
        if not stage2:
            print("Creating Stage 2...")
            stage2 = FollowupStage(
                id=uuid4(),
                campaign_id=campaign.id,
                stage_number=2,
                delay_hours=24, # 1 day delay
                subject_template="Re: {{subject}} — Just checking in",
                body_template="Just checking in — can you please share your WhatsApp contact so we can connect quickly?",
                is_active=True
            )
            session.add(stage2)
        else:
            print("Stage 2 already exists.")

        await session.commit()
        print("Seeding completed successfully!")

if __name__ == "__main__":
    asyncio.run(seed_campaign())
