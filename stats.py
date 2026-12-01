"""Numbers for the dashboard, computed from the audit log."""
from collections import Counter

from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from database import AuditLog


def build_stats(db: Session) -> dict:
	total_requests = db.query(AuditLog).count()
	allowed_requests = db.query(AuditLog).filter(AuditLog.status == "allowed").count()
	blocked_requests = db.query(AuditLog).filter(AuditLog.status == "blocked").count()
	# Prompts that passed the checks but the model failed or timed out.
	error_requests = db.query(AuditLog).filter(AuditLog.status == "error").count()

	severity_distribution = {
		level: db.query(AuditLog).filter(AuditLog.severity == level).count()
		for level in ("LOW", "MEDIUM", "HIGH", "CRITICAL")
	}

	top_users_query = (
		db.query(
			AuditLog.username,
			func.count(AuditLog.id).label("request_count")
		)
		.group_by(AuditLog.username)
		.order_by(desc("request_count"))
		.limit(5)
		.all()
	)
	top_users = [{"username": u.username, "request_count": u.request_count} for u in top_users_query]

	# Bucket by date + hour ("YYYY-MM-DD HH:00") so requests from different
	# days are not merged into the same time-of-day slot.
	timeline_query = db.query(AuditLog.timestamp).order_by(AuditLog.timestamp.asc()).all()
	buckets = [
		f"{str(entry.timestamp)[:10]} {str(entry.timestamp)[11:13]}:00"
		for entry in timeline_query if entry.timestamp
	]
	timeline_counter = Counter(buckets)
	request_timeline = [{"time": t, "requests": c} for t, c in sorted(timeline_counter.items())]

	avg_quality = db.query(func.avg(AuditLog.quality_score)).filter(AuditLog.status == "allowed").scalar()

	return {
		"total_requests": total_requests,
		"allowed_requests": allowed_requests,
		"blocked_requests": blocked_requests,
		"error_requests": error_requests,
		"critical_attacks": severity_distribution["CRITICAL"],
		"avg_quality_score": round(avg_quality or 0, 1),
		"severity_distribution": severity_distribution,
		"top_users": top_users,
		"request_timeline": request_timeline
	}
