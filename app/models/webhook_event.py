from sqlalchemy import Column, Integer, String, TIMESTAMP
from app.db.database import Base
from datetime import datetime


class WebhookEvent(Base):
    __tablename__ = "webhook_events"

    id = Column(Integer, primary_key=True, index=True)
    mp_notification_id = Column(String(255), unique=True, nullable=False)
    processed_at = Column(TIMESTAMP, default=datetime.utcnow, nullable=False)
