from datetime import datetime

DEFAULT_POLICY = {
    'standard_window_days': 14,
    'window_days': 14,
    'late_window_days': 60,
    'defect_window_days': 365,
    'approval_limit_usd': 300.0,
    'hardware_approval_amount_usd': 300.0,
    'loan_max_duration_days': 14,
    'approval_channel': '#it-ops',
    'reply_signature': '— Automated Refund Bot',
    'escalation_channels': ['#it-ops'],
    'refund_product_categories_excluded': ['custom', 'clearance', 'software', 'digital', 'service', 'gift_card'],
}

def parse_iso_date(dt_str):
    if not dt_str:
        return None
    clean = dt_str.replace('Z', '+00:00')
    try:
        return datetime.fromisoformat(clean)
    except Exception:
        return None

def evaluate_refund(payload, virtual_now_str, policy):
    virtual_now = parse_iso_date(virtual_now_str) or datetime.utcnow()
    amount = float(payload.get('amount') or payload.get('refund_amount') or payload.get('price') or 0.0)
    approval_limit = policy.get('approval_limit_usd', 300.0)
    if amount > approval_limit:
        return False, f'Amount ${amount:.2f} exceeds approval limit ${approval_limit:.2f}'
    
    category = str(payload.get('category') or payload.get('product_category') or '').lower()
    excluded = [c.lower() for c in policy.get('refund_product_categories_excluded', [])]
    if category and category in excluded:
        return False, f'Product category {category} is excluded from automatic refund'
    
    order_date_str = payload.get('purchase_date') or payload.get('order_date') or payload.get('purchased_at')
    if order_date_str:
        order_dt = parse_iso_date(order_date_str)
        if order_dt:
            diff_days = (virtual_now - order_dt).total_seconds() / 86400.0
            reason = str(payload.get('reason') or '').lower()
            if 'defect' in reason or 'damaged' in reason or 'broken' in reason:
                allowed = policy.get('defect_window_days', 365)
            elif 'late' in reason:
                allowed = policy.get('late_window_days', 60)
            else:
                allowed = policy.get('window_days', 14)
            if diff_days > allowed:
                return False, f'Refund requested {diff_days:.1f} days after purchase (limit {allowed} days)'
    
    if payload.get('escalate') or payload.get('flagged') or payload.get('requires_approval'):
        return False, 'Payload explicitly requests approval or escalation'
    return True, 'Eligible for automated refund'
