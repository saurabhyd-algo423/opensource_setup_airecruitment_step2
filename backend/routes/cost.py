"""
routes/cost.py — Blueprint for live LLM cost visibility.

GET /api/costDashboard?minutes=60  → aggregated usage + USD estimate for the
last N minutes (default 60). Source: services/cost_tracker.py (in-memory ring
buffer, Cosmos fallback after restarts).
"""
from flask import Blueprint, jsonify, request

from services.cost_tracker import cost_summary

cost_bp = Blueprint("cost", __name__)


@cost_bp.route("/api/costDashboard", methods=["GET"])
def api_cost_dashboard():
    """Live cost dashboard data for the last N minutes (default 60)."""
    raw = request.args.get("minutes", 60)
    try:
        minutes = int(raw)
    except (TypeError, ValueError):
        return jsonify({"error": "minutes must be an integer"}), 400
    return jsonify(cost_summary(minutes))
