from flask import Blueprint, jsonify
from sqlalchemy import text
from models.db_helpers import db

db_bp = Blueprint("db", __name__)


@db_bp.route("/test-db", methods=["GET"])
def test_db():
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify({
            "status": "success",
            "message": "Database Connected"
        }), 200
    except Exception as e:
        return jsonify({
            "status": "error",
            "message": "Database Connection Failed",
            "detail": str(e)
        }), 500


@db_bp.route("/health", methods=["GET"])
def health():
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify({"status": "ok", "database": "connected"}), 200
    except Exception as e:
        return jsonify({"status": "degraded", "database": "error", "detail": str(e)}), 503
