from sqlalchemy.orm import Session
from sqlalchemy import select

from app.domain.talent_profile.resume import Resume


class ResumeRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, resume: Resume) -> Resume:
        self._session.add(resume)
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise
        self._session.refresh(resume)
        return resume

    def get(self, resume_id: str) -> Resume | None:
        return self._session.get(Resume, resume_id)

    def get_for_owner(self, resume_id: str, owner_id: str) -> Resume | None:
        return self._session.scalar(
            select(Resume).where(
                Resume.id == resume_id,
                Resume.owner_id == owner_id,
            )
        )

    def list_for_owner(self, owner_id: str) -> list[Resume]:
        return list(self._session.scalars(
            select(Resume)
            .where(Resume.owner_id == owner_id)
            .order_by(Resume.created_at.desc())
        ).all())

    def save(self, resume: Resume) -> Resume:
        self._session.add(resume)
        self._session.commit()
        self._session.refresh(resume)
        return resume

    def delete(self, resume: Resume) -> None:
        self._session.delete(resume)
        self._session.commit()
