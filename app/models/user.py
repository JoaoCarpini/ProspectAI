from sqlalchemy import Column, Integer, String, Boolean, TIMESTAMP, ForeignKey
from sqlalchemy.orm import relationship
from app.db.database import Base
from datetime import datetime


class Plan(Base):
    __tablename__ = "plans"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    monthly_analysis_limit = Column(Integer, nullable=False)
    price = Column(Integer, nullable=False)
    active = Column(Boolean, default=True, nullable=False)
    created_at = Column(TIMESTAMP, default=datetime.utcnow, nullable=False)
    quick_analyses_limit = Column(Integer, nullable=False, default=0)
    deep_analyses_limit = Column(Integer, nullable=False, default=0)

    users = relationship("User", back_populates="plan")


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(150), nullable=False)
    email = Column(String(255), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    plan_id = Column(Integer, ForeignKey("plans.id"), nullable=False)
    active = Column(Boolean, default=True, nullable=False)
    created_at = Column(TIMESTAMP, default=datetime.utcnow, nullable=False)
    profile_type = Column(String(50), nullable=True)
    mercadopago_subscription_id = Column(String(255), nullable=True)
    subscription_status = Column(String(50), nullable=True)

    plan = relationship("Plan", back_populates="users")
    searches = relationship("Search", back_populates="user")
    user_companies = relationship("UserCompany", back_populates="user")
    notes = relationship("Note", back_populates="user")
    consumptions = relationship("Consumption", back_populates="user")