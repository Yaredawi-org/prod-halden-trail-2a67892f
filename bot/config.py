from __future__ import annotations
import os
import json
from dataclasses import dataclass, field
from typing import List, Optional

DEFAULT_POLICY = {
    "test_mode_only": True,
    "idempotency_required": True,
    "standard_window_days": 14,
    "window_days": 14,
    "late_window_days": 60,
    "defect_window_days": 365,
    "approval_limit_usd": 300.0,
    "fee_usd": 0.0,
    "label_fee_usd": 0.0,
    "incomplete_deduction_pct": 0.0,
    "deduction_pct": 0.0,
    "late_credit_bonus_pct": 0.0,
    "bonus_pct": 0.0,
    "max_history_count": 3,
    "approval_channel": "#it-ops",
    "reply_signature": "— Automated Refund Bot",
    "loan_max_duration_days": 14,
    "hardware_approval_amount_usd": 300.0,
    "use_idempotency_key": True,
    "schedule_overdue_check": "daily",
    "virtual_now": "2026-12-15T11:00:00Z",
    "refund_amount_limit_usd": 300.0,
    "refund_product_categories_excluded": [],
    "refund_time_window_days": 14,
    "escalation_channels": ["#it-ops"],
}

@dataclass
class Policy:
    test_mode_only: bool = True
    idempotency_required: bool = True
    standard_window_days: int = 14
    window_days: int = 14
    late_window_days: int = 60
    defect_window_days: int = 365
    approval_limit_usd: float = 300.0
    fee_usd: float = 0.0
    label_fee_usd: float = 0.0
    incomplete_deduction_pct: float = 0.0
    deduction_pct: float = 0.0
    late_credit_bonus_pct: float = 0.0
    bonus_pct: float = 0.0
    max_history_count: int = 3
    approval_channel: str = "#it-ops"
    reply_signature: str = "— Automated Refund Bot"
    loan_max_duration_days: int = 14
    hardware_approval_amount_usd: float = 300.0
    use_idempotency_key: bool = True
    schedule_overdue_check: str = "daily"
    virtual_now: str = "2026-12-15T11:00:00Z"
    refund_amount_limit_usd: Optional[float] = 300.0
    refund_product_categories_excluded: List[str] = field(default_factory=list)
    refund_time_window_days: Optional[int] = 14
    escalation_channels: List[str] = field(default_factory=lambda: ["#it-ops"])

    @classmethod
    def load(cls, config_path: Optional[str] = None) -> "Policy":
        data = dict(DEFAULT_POLICY)
        if config_path and os.path.exists(config_path):
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    override = json.load(f)
                    data.update(override)
            except Exception:
                pass
        return cls(
            test_mode_only=bool(data.get("test_mode_only", True)),
            idempotency_required=bool(data.get("idempotency_required", True)),
            standard_window_days=int(data.get("standard_window_days", 14)),
            window_days=int(data.get("window_days", 14)),
            late_window_days=int(data.get("late_window_days", 60)),
            defect_window_days=int(data.get("defect_window_days", 365)),
            approval_limit_usd=float(data.get("approval_limit_usd") or 300.0),
            fee_usd=float(data.get("fee_usd", 0.0)),
            label_fee_usd=float(data.get("label_fee_usd", 0.0)),
            incomplete_deduction_pct=float(data.get("incomplete_deduction_pct", 0.0)),
            deduction_pct=float(data.get("deduction_pct", 0.0)),
            late_credit_bonus_pct=float(data.get("late_credit_bonus_pct", 0.0)),
            bonus_pct=float(data.get("bonus_pct", 0.0)),
            max_history_count=int(data.get("max_history_count", 3)),
            approval_channel=str(data.get("approval_channel", "#it-ops")),
            reply_signature=str(data.get("reply_signature", "— Automated Refund Bot")),
            loan_max_duration_days=int(data.get("loan_max_duration_days", 14)),
            hardware_approval_amount_usd=float(data.get("hardware_approval_amount_usd") or 300.0),
            use_idempotency_key=bool(data.get("use_idempotency_key", True)),
            schedule_overdue_check=str(data.get("schedule_overdue_check", "daily")),
            virtual_now=str(data.get("virtual_now", "2026-12-15T11:00:00Z")),
            refund_amount_limit_usd=float(data["refund_amount_limit_usd"]) if data.get("refund_amount_limit_usd") is not None else 300.0,
            refund_product_categories_excluded=list(data.get("refund_product_categories_excluded", [])),
            refund_time_window_days=int(data["refund_time_window_days"]) if data.get("refund_time_window_days") is not None else 14,
            escalation_channels=list(data.get("escalation_channels", ["#it-ops"])),
        )
