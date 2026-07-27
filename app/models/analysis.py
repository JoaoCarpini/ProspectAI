from sqlalchemy import Column, Integer, String, Text, TIMESTAMP, ForeignKey
from sqlalchemy.orm import relationship
from app.db.database import Base
from datetime import datetime


class Analysis(Base):
    __tablename__ = "analyses"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False)
    search_id = Column(Integer, ForeignKey("searches.id"), nullable=False)
    digital_score = Column(Integer, nullable=False)
    technology_score = Column(Integer, nullable=False)
    branding_score = Column(Integer, nullable=False)
    opportunity_score = Column(Integer, nullable=False)
    buyer_score = Column(Integer, nullable=False)
    priority_score = Column(Integer, nullable=False)
    resume = Column(Text)
    ai_provider = Column(String(50), nullable=False)
    ai_model = Column(String(100), nullable=False)
    analyzed_at = Column(TIMESTAMP, default=datetime.utcnow, nullable=False)
    user_profile = Column(String(50), nullable=True)
    analysis_type = Column(String(10), default="quick", nullable=False)

    company = relationship("Company", back_populates="analyses")
    search = relationship("Search", back_populates="analyses")
    opportunities = relationship("Opportunity", back_populates="analysis")
    ai_requests = relationship("AIRequest", back_populates="analysis")


class Opportunity(Base):
    __tablename__ = "opportunities"

    id = Column(Integer, primary_key=True, index=True)
    analysis_id = Column(Integer, ForeignKey("analyses.id"), nullable=False)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=False)
    priority = Column(String(20), nullable=False, default="low")
    orders = Column(Integer, nullable=False, default=1)

    analysis = relationship("Analysis", back_populates="opportunities")