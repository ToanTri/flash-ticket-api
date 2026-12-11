from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.ticket import Event
from app.schemas.ticket import EventCreate


async def get_all_events(db: AsyncSession) -> list[Event]:
    result = await db.execute(select(Event))
    return list(result.scalars().all())


async def create_new_event(db: AsyncSession, payload: EventCreate) -> Event:
    event = Event(
        title=payload.title,
        total_tickets=payload.total_tickets,
        available_tickets=payload.total_tickets,
        price=payload.price,
    )
    db.add(event)
    await db.commit()
    await db.refresh(event)
    return event
