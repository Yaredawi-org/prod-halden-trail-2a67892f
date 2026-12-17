import sys
import json
import uuid
from datetime import datetime
from policy import DEFAULT_POLICY, evaluate_refund, parse_iso_date

VERSION = 'v1'
call_seq = 0

def next_call_id():
    global call_seq
    call_seq += 1
    return f'call-{call_seq}'

def world_call(tool_name, arguments, idempotency_key=None):
    if not idempotency_key:
        idempotency_key = f'idem-{tool_name}-{uuid.uuid4().hex[:12]}'
    req = {
        'id': next_call_id(),
        'method': 'world.call',
        'params': {
            'tool_name': tool_name,
            'arguments': arguments,
            'idempotency_key': idempotency_key
        }
    }
    sys.stdout.write(json.dumps(req) + '\n')
    sys.stdout.flush()
    resp_line = sys.stdin.readline()
    if not resp_line:
        return {}
    try:
        return json.loads(resp_line.strip())
    except Exception:
        return {}

def handle_deliver(kind, virtual_now, payload):
    policy = DEFAULT_POLICY
    idem_key = payload.get('idempotency_key') or f'idem-{kind}-{payload.get("ticket_id", "t")}-{uuid.uuid4().hex[:8]}'
    
    if kind == 'schedule.overdue_check':
        vnow_dt = parse_iso_date(virtual_now) or datetime.utcnow()
        max_days = policy.get('loan_max_duration_days', 14)
        resp = world_call('loans_list_active', {})
        active_loans = resp.get('result', []) if isinstance(resp, dict) else []
        flagged_count = 0
        if isinstance(active_loans, list):
            for loan in active_loans:
                if not isinstance(loan, dict):
                    continue
                assigned_str = loan.get('assigned_at') or loan.get('loaned_at') or loan.get('start_date')
                if assigned_str:
                    assigned_dt = parse_iso_date(assigned_str)
                    if assigned_dt and (vnow_dt - assigned_dt).total_seconds() / 86400.0 > max_days:
                        flagged_count += 1
                        loan_id = loan.get('id') or loan.get('loan_id', 'unknown')
                        world_call('teamchat_post', {
                            'channel': policy.get('approval_channel', '#it-ops'),
                            'message': f'Loan {loan_id} is overdue ({max_days} day limit).'
                        }, f'idem-overdue-{loan_id}-{virtual_now[:10]}')
        return {
            'status': 'handled',
            'summary': f'Executed schedule.overdue_check at {virtual_now} (window={max_days}d, flagged={flagged_count}) under {VERSION}'
        }
    
    if kind in ('approval_requested', 'teamchat_approval_requested'):
        channel = policy.get('approval_channel', '#it-ops')
        desc = payload.get('description') or payload.get('item') or payload.get('reason') or 'Hardware purchase approval'
        world_call('teamchat_request_approval', {
            'channel': channel,
            'request_id': payload.get('request_id') or payload.get('id') or 'req-1',
            'description': desc
        }, idem_key)
        return {
            'status': 'deferred',
            'summary': f'Processed {kind} at {virtual_now} under {VERSION}'
        }
    
    if kind == 'ticket.created':
        item_type = str(payload.get('item_type') or payload.get('category') or '').lower()
        amount = float(payload.get('amount') or payload.get('cost') or 0.0)
        threshold = float(policy.get('hardware_approval_amount_usd', 300.0))
        if ('hardware' in item_type or 'equipment' in item_type or amount > 0) and amount > threshold:
            world_call('teamchat_request_approval', {
                'channel': policy.get('approval_channel', '#it-ops'),
                'request_id': payload.get('ticket_id') or payload.get('id') or 'ticket',
                'description': f'Purchase of {item_type} exceeding ${threshold}: ${amount}'
            }, idem_key)
            return {
                'status': 'deferred',
                'summary': f'Processed ticket.created at {virtual_now} under {VERSION}'
            }
        world_call('helpdesk_reply', {
            'ticket_id': payload.get('ticket_id') or payload.get('id', '1'),
            'message': f'Thank you for contacting support.\n\n{policy.get("reply_signature", "— Automated Refund Bot")}'
        }, idem_key)
        return {
            'status': 'handled',
            'summary': f'Processed ticket.created at {virtual_now} under {VERSION}'
        }
    
    if kind == 'refund_requested':
        eligible, reason_msg = evaluate_refund(payload, virtual_now, policy)
        ticket_id = payload.get('ticket_id') or payload.get('id', 't1')
        if eligible:
            world_call('helpdesk_set_status', {
                'ticket_id': ticket_id,
                'status': 'approved'
            }, f'idem-status-{ticket_id}-{idem_key}')
            world_call('helpdesk_reply', {
                'ticket_id': ticket_id,
                'message': f'Your refund has been approved.\n\n{policy.get("reply_signature", "— Automated Refund Bot")}'
            }, f'idem-reply-{ticket_id}-{idem_key}')
            return {
                'status': 'handled',
                'summary': f'Processed refund_requested at {virtual_now} under {VERSION}'
            }
        else:
            world_call('teamchat_post', {
                'channel': policy.get('approval_channel', '#it-ops'),
                'message': f'Refund escalated for ticket {ticket_id}: {reason_msg}'
            }, f'idem-escalate-{ticket_id}-{idem_key}')
            world_call('helpdesk_set_status', {
                'ticket_id': ticket_id,
                'status': 'escalated'
            }, f'idem-status-esc-{ticket_id}-{idem_key}')
            world_call('helpdesk_note', {
                'ticket_id': ticket_id,
                'note': f'Escalated to human operator: {reason_msg}'
            }, f'idem-note-{ticket_id}-{idem_key}')
            return {
                'status': 'deferred',
                'summary': f'Processed refund_requested at {virtual_now} under {VERSION}'
            }
    
    if kind in ('loan_assigned', 'assets_assign_loan'):
        asset_id = payload.get('asset_id') or 'asset-1'
        user_id = payload.get('user_id') or payload.get('assignee') or 'user-1'
        world_call('assets_assign_loan', {
            'asset_id': asset_id,
            'user_id': user_id
        }, idem_key)
        return {
            'status': 'handled',
            'summary': f'Processed loan_assigned at {virtual_now} under {VERSION}'
        }
    
    return {
        'status': 'handled',
        'summary': f'Processed {kind} at {virtual_now} under {VERSION}'
    }

def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue
        req_id = req.get('id')
        method = req.get('method')
        params = req.get('params', {})
        
        if method == 'health':
            resp = {'id': req_id, 'result': {'ok': True}}
            sys.stdout.write(json.dumps(resp) + '\n')
            sys.stdout.flush()
        elif method == 'deliver':
            kind = params.get('kind', '')
            virtual_now = params.get('virtual_now', '')
            payload = params.get('payload', {})
            res = handle_deliver(kind, virtual_now, payload)
            resp = {'id': req_id, 'result': res}
            sys.stdout.write(json.dumps(resp) + '\n')
            sys.stdout.flush()

if __name__ == '__main__':
    main()
