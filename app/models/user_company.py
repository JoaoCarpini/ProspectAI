from sqlalchemy import Column, Integer, String, Boolean, TIMESTAMP, ForeignKey
from sqlalchemy.orm import relationship
from app.db.database import Base
from datetime import datetime


class UserCompany(Base):
    __tablename__ = "user_company"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False)
    favorited = Column(Boolean, default=False, nullable=False)
    status = Column(String(20), default="nova", nullable=False)
    aditional_data = Column(TIMESTAMP, default=datetime.utcnow, nullable=False)

    user = relationship("User", back_populates="user_companies")
    company = relationship("Company", back_populates="user_companies")