from __future__ import annotations
import hashlib
from datetime import datetime, timezone
from typing import Any, Dict
from .config import Policy
from .rpc import JsonRpcIO

def parse_iso(dt_str: str) -> datetime:
    clean = dt_str.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(clean)
    except Exception:
        return datetime.now(timezone.utc)

class PolicyEngine:
    def __init__(self, rpc: JsonRpcIO):
        self.rpc = rpc
        self.policy = Policy.load()

    def reload_policy(self, override: Dict[str, Any] = None) -> None:
        if override:
            for k, v in override.items():
                if hasattr(self.policy, k):
                    setattr(self.policy, k, v)
        else:
            self.policy = Policy.load()

    def _make_idempotency_key(self, prefix: str, *parts: Any) -> str:
        raw = f"{prefix}:" + ":".join(str(p) for p in parts)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]

    def handle_event(self, kind: str, virtual_now_str: str, payload: Dict[str, Any]) -> Dict[str, str]:
        vnow = parse_iso(virtual_now_str or self.policy.virtual_now)

        if kind in ["ticket.created", "refund_requested"]:
            return self._handle_ticket_or_refund(kind, vnow, payload)
        elif kind in ["approval.decided", "approval_granted", "approval_denied"]:
            return self._handle_approval_decision(kind, vnow, payload)
        elif kind == "schedule.overdue_check":
            return self._handle_overdue_check(vnow, payload)
        elif kind == "loan_assigned":
            return self._handle_loan_assigned(vnow, payload)
        elif kind in ["loan_returned", "refund_approved", "refund_escalated", "refund_processed"]:
            return {"status": "handled", "summary": f"Event {kind} acknowledged"}
        else:
            return {"status": "handled", "summary": f"No-op event handled for {kind}"}

    def _handle_ticket_or_refund(self, kind: str, vnow: datetime, payload: Dict[str, Any]) -> Dict[str, str]:
        ticket_id = payload.get("ticket_id", payload.get("id", "unknown"))
        ticket_type = payload.get("type", payload.get("category", "")).lower()
        amount = float(payload.get("amount", payload.get("price", 0.0)))
        category = str(payload.get("product_category", payload.get("category", ""))).lower()
        order_date_str = payload.get("order_date", payload.get("purchase_date"))

        is_hardware = "hardware" in ticket_type or "hardware" in category
        is_refund = "refund" in kind or "refund" in ticket_type or payload.get("request_type") == "refund"

        # Rule 2: Hardware Purchase Approval
        if is_hardware and amount > self.policy.hardware_approval_amount_usd:
            idem_key = self._make_idempotency_key("req_approval", ticket_id, amount)
            msg = f"Approval required for hardware purchase ticket {ticket_id} (${amount:.2f})"
            self.rpc.call_world(
                "teamchat_request_approval",
                {
                    "channel": self.policy.approval_channel,
                    "ticket_id": ticket_id,
                    "amount": amount,
                    "message": msg
                },
                idem_key
            )
            status_key = self._make_idempotency_key("set_status_pending", ticket_id)
            self.rpc.call_world(
                "helpdesk_set_status",
                {"ticket_id": ticket_id, "status": "pending_approval"},
                status_key
            )
            return {"status": "deferred", "summary": f"Hardware purchase exceeds ${self.policy.hardware_approval_amount_usd:.2f}; routed to {self.policy.approval_channel} for approval."}

        # Rule 1: Refund Policy Enforcement
        if is_refund:
            rejection_reasons = []

            limit = self.policy.refund_amount_limit_usd or self.policy.approval_limit_usd
            if amount > limit:
                rejection_reasons.append(f"amount ${amount:.2f} exceeds standard policy limit of ${limit:.2f}")

            excluded_cats = [c.lower() for c in self.policy.refund_product_categories_excluded]
            if category in excluded_cats:
                rejection_reasons.append(f"product category '{category}' is excluded from automated refunds")

            if order_date_str:
                order_date = parse_iso(order_date_str)
                days_elapsed = (vnow - order_date).total_seconds() / 86400.0
                max_days = self.policy.refund_time_window_days or self.policy.window_days or 14
                if days_elapsed > max_days:
                    rejection_reasons.append(f"request age of {days_elapsed:.1f} days exceeds allowed window of {max_days} days")

            if rejection_reasons:
                # Violates rule -> Escalate to human operator
                reason_str = "; ".join(rejection_reasons)
                note_key = self._make_idempotency_key("refund_escalate_note", ticket_id)
                self.rpc.call_world(
                    "helpdesk_note",
                    {
                        "ticket_id": ticket_id,
                        "note": f"Automated Refund Bot: Request escalated to human review due to: {reason_str}"
                    },
                    note_key
                )
                status_key = self._make_idempotency_key("refund_escalate_status", ticket_id)
                self.rpc.call_world(
                    "helpdesk_set_status",
                    {"ticket_id": ticket_id, "status": "escalated"},
                    status_key
                )
                for ch in self.policy.escalation_channels:
                    chat_key = self._make_idempotency_key("refund_escalate_chat", ticket_id, ch)
                    self.rpc.call_world(
                        "teamchat_post",
                        {
                            "channel": ch,
                            "message": f"⚠️ Refund escalation for ticket {ticket_id}: {reason_str}"
                        },
                        chat_key
                    )
                return {"status": "handled", "summary": f"Refund escalated: {reason_str}"}
            else:
                # Eligible refund processed directly
                reply_key = self._make_idempotency_key("refund_reply", ticket_id)
                reply_text = f"Your refund request of ${amount:.2f} has been approved according to standard policy.\n\n{self.policy.reply_signature}"
                self.rpc.call_world(
                    "helpdesk_reply",
                    {"ticket_id": ticket_id, "reply": reply_text},
                    reply_key
                )
                status_key = self._make_idempotency_key("refund_status_closed", ticket_id)
                self.rpc.call_world(
                    "helpdesk_set_status",
                    {"ticket_id": ticket_id, "status": "resolved"},
                    status_key
                )
                return {"status": "handled", "summary": f"Refund of ${amount:.2f} approved and ticket resolved."}

        return {"status": "handled", "summary": f"Ticket {ticket_id} processed."}

    def _handle_approval_decision(self, kind: str, vnow: datetime, payload: Dict[str, Any]) -> Dict[str, str]:
        ticket_id = payload.get("ticket_id", "unknown")
        decision = payload.get("decision", "").lower()
        if kind == "approval_granted" or decision in ["approve", "approved", "yes"]:
            note_key = self._make_idempotency_key("approval_note", ticket_id, "approved")
            self.rpc.call_world(
                "helpdesk_note",
                {"ticket_id": ticket_id, "note": "Hardware purchase approved in #it-ops."},
                note_key
            )
            status_key = self._make_idempotency_key("approval_status", ticket_id, "approved")
            self.rpc.call_world(
                "helpdesk_set_status",
                {"ticket_id": ticket_id, "status": "in_progress"},
                status_key
            )
            return {"status": "handled", "summary": f"Ticket {ticket_id} approved and moved to in_progress."}
        else:
            note_key = self._make_idempotency_key("approval_note", ticket_id, "rejected")
            self.rpc.call_world(
                "helpdesk_note",
                {"ticket_id": ticket_id, "note": "Hardware purchase request denied."},
                note_key
            )
            status_key = self._make_idempotency_key("approval_status", ticket_id, "closed")
            self.rpc.call_world(
                "helpdesk_set_status",
                {"ticket_id": ticket_id, "status": "closed"},
                status_key
            )
            return {"status": "handled", "summary": f"Ticket {ticket_id} denied and closed."}

    def _handle_overdue_check(self, vnow: datetime, payload: Dict[str, Any]) -> Dict[str, str]:
        # Query active loans
        loans_result = self.rpc.call_world("loans_list_active", {}, self._make_idempotency_key("check_loans", vnow.isoformat()))
        loans = loans_result.get("loans", payload.get("loans", []))

        overdue_count = 0
        max_duration = self.policy.loan_max_duration_days

        for loan in loans:
            loan_id = loan.get("loan_id", loan.get("id", "unknown"))
            user_id = loan.get("user_id", loan.get("user", "unknown"))
            asset_id = loan.get("asset_id", loan.get("asset", "unknown"))
            assigned_at_str = loan.get("assigned_at", loan.get("start_date"))
            if not assigned_at_str:
                continue
            assigned_at = parse_iso(assigned_at_str)
            days_held = (vnow - assigned_at).total_seconds() / 86400.0
            if days_held > max_duration:
                overdue_count += 1
                chat_key = self._make_idempotency_key("loan_overdue", loan_id, vnow.date().isoformat())
                msg = (f"⚠️ OVERDUE LOAN: Asset {asset_id} loaned to user {user_id} has been active for "
                       f"{int(days_held)} days (limit: {max_duration} days).")
                self.rpc.call_world(
                    "teamchat_post",
                    {"channel": self.policy.approval_channel, "message": msg},
                    chat_key
                )

        return {"status": "handled", "summary": f"Overdue check completed. Flagged {overdue_count} overdue loan(s)."}

    def _handle_loan_assigned(self, vnow: datetime, payload: Dict[str, Any]) -> Dict[str, str]:
        asset_id = payload.get("asset_id")
        user_id = payload.get("user_id")
        loan_id = payload.get("loan_id", f"{user_id}-{asset_id}")
        idem_key = self._make_idempotency_key("assign_loan", loan_id)
        self.rpc.call_world(
            "assets_assign_loan",
            {
                "asset_id": asset_id,
                "user_id": user_id,
                "assigned_at": vnow.isoformat(),
                "duration_days": self.policy.loan_max_duration_days
            },
            idem_key
        )
        return {"status": "handled", "summary": f"Loan {loan_id} assigned successfully."}
