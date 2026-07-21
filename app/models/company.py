from sqlalchemy import Column, Integer, String, TIMESTAMP
from sqlalchemy.orm import relationship
from app.db.database import Base
from datetime import datetime


class Company(Base):
    __tablename__ = "companies"

    id = Column(Integer, primary_key=True, index=True)
    google_place_id = Column(String(255), unique=True, nullable=False)
    name = Column(String(255), nullable=False)
    website = Column(String(255))
    phone = Column(String(50))
    email = Column(String(255))
    instagram = Column(String(255))
    linkedin = Column(String(255))
    city = Column(String(100), nullable=False)
    state = Column(String(100), nullable=False)
    segment = Column(String(150), nullable=False)
    created_at = Column(TIMESTAMP, default=datetime.utcnow, nullable=False)

    searches = relationship("SearchCompany", back_populates="company")
    user_companies = relationship("UserCompany", back_populates="company")
    analyses = relationship("Analysis", back_populates="company")
    notes = relationship("Note", back_populates="company")