from sqlalchemy import Column, Integer, Date, TIMESTAMP, ForeignKey
from sqlalchemy.orm import relationship
from app.db.database import Base
from datetime import datetime


class Consumption(Base):
    __tablename__ = "consumption"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    month_reference = Column(Date, nullable=False)
    utility_analyses = Column(Integer, default=0, nullable=False)
    register_data = Column(TIMESTAMP, default=datetime.utcnow, nullable=False)
    quick_analyses_used = Column(Integer, default=0, nullable=False)
    deep_analyses_used = Column(Integer, default=0, nullable=False)

    user = relationship("User", back_populates="consumptions")