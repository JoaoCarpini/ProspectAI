from sqlalchemy import Column, Integer, String, TIMESTAMP, ForeignKey
from sqlalchemy.orm import relationship
from app.db.database import Base
from datetime import datetime


class Search(Base):
    __tablename__ = "searches"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    segment = Column(String(150), nullable=False)
    city = Column(String(100), nullable=False)
    state = Column(String(100), nullable=False)
    amount = Column(Integer, nullable=False)
    search_data = Column(TIMESTAMP, default=datetime.utcnow, nullable=False)

    user = relationship("User", back_populates="searches")
    companies = relationship("SearchCompany", back_populates="search")
    analyses = relationship("Analysis", back_populates="search")


class SearchCompany(Base):
    __tablename__ = "search_companies"

    id = Column(Integer, primary_key=True, index=True)
    search_id = Column(Integer, ForeignKey("searches.id"), nullable=False)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False)
    data_found = Column(TIMESTAMP, default=datetime.utcnow, nullable=False)

    search = relationship("Search", back_populates="companies")
    company = relationship("Company", back_populates="searches")