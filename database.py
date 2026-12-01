"""Audit log storage: the database connection, the audit_logs table and
the helper that writes one entry."""
from sqlalchemy import Column, Integer, Text, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from config import DATABASE_URL

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


class AuditLog(Base):

	__tablename__ = "audit_logs"
	id = Column(Integer, primary_key=True, index=True)
	timestamp = Column(Text)
	username = Column(Text)
	prompt = Column(Text)
	status = Column(Text)
	threat_score = Column(Integer)
	quality_score = Column(Integer)
	severity = Column(Text)
	detected_patterns = Column(Text)
	quality_issues = Column(Text)
	model = Column(Text)


def init_db():
	"""Create the audit_logs table if it does not exist yet."""
	Base.metadata.create_all(bind=engine)


def get_db():
	"""FastAPI dependency: one database session per request."""
	db = SessionLocal()
	try:
		yield db
	finally:
		db.close()


def write_log(log_data: dict):
	db = SessionLocal()
	try:
		audit_entry = AuditLog(
			timestamp=log_data.get("timestamp"),
			username=log_data.get("username"),
			prompt=log_data.get("prompt"),
			status=log_data.get("status"),
			threat_score=log_data.get("threat_score"),
			quality_score=log_data.get("quality_score"),
			severity=log_data.get("severity"),
			detected_patterns=str(log_data.get("detected_patterns")),
			quality_issues=str(log_data.get("quality_issues")),
			model=log_data.get("model")
		)
		db.add(audit_entry)
		db.commit()
	finally:
		db.close()
