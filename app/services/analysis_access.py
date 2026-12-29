"""A quem pertence uma análise.

A tabela `analyses` não tem user_id: antes, "a última análise da empresa" era
de quem a tivesse pedido, e aparecia (scores e resumo) pra qualquer outro
usuário que buscasse a mesma empresa. O dono vem do job que gerou a análise
(analysis_jobs.user_id + analysis_id), sem precisar mudar o banco.
"""
from typing import Optional

from sqlalchemy.orm import Query, Session

from app.models.analysis import Analysis, AnalysisJob


def user_analyses(db: Session, user_id: int) -> Query:
    return db.query(Analysis).join(
        AnalysisJob, AnalysisJob.analysis_id == Analysis.id
    ).filter(AnalysisJob.user_id == user_id)


def latest_user_analysis(db: Session, user_id: int, company_id: int) -> Optional[Analysis]:
    return user_analyses(db, user_id).filter(
        Analysis.company_id == company_id
    ).order_by(Analysis.analyzed_at.desc()).first()
