import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from jose import jwt

from app.ai_evaluator import RECEIPTS_DIR, compare_v1_vs_v2, load_ground_truth
from app.config import settings
from app.llm_extractor import extract_receipt_data
from app.models import ClaimStatus, Company, RoleEnum, User
from app.seed import seed_database
from tests.conftest import TestingSessionLocal, auth_header, make_test_image_bytes

README_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "README.md")
)


def _create_and_submit_claim(
    client,
    emp_email: str,
    amount: float,
    vendor: str = "Uber India",
    filename: str = "receipt_uber.jpg",
):
    headers = auth_header(client, emp_email)
    img_bytes = make_test_image_bytes()
    up = client.post(
        "/api/claims/upload",
        headers=headers,
        files={"file": (filename, img_bytes, "image/jpeg")},
    )
    assert up.status_code == 201, up.text
    claim_id = up.json()["id"]

    sub = client.post(
        f"/api/claims/{claim_id}/submit",
        headers=headers,
        json={
            "amount": amount,
            "expense_date": "2026-03-15",
            "vendor": vendor,
            "category": "Travel & Transit",
            "notes": "Client meeting commute",
        },
    )
    assert sub.status_code == 200, sub.text
    return sub.json()


# =====================================================================
# A. Companies and Users (Cases 1 - 3)
# =====================================================================

def test_a1_two_companies_seeded_with_all_roles(client):
    """Case 1: Seed two companies; each has >=1 employee, >=1 manager, >=1 finance user."""
    db = TestingSessionLocal()
    try:
        # Calling seed_database again must remain idempotent
        seed_database(db)
        companies = db.query(Company).all()
        assert len(companies) >= 2

        for company in companies[:2]:
            users = db.query(User).filter(User.company_id == company.id).all()
            roles = {u.role for u in users}
            assert RoleEnum.EMPLOYEE in roles
            assert RoleEnum.MANAGER in roles
            assert RoleEnum.SENIOR_MANAGER in roles
            assert RoleEnum.FINANCE in roles
    finally:
        db.close()

    # Verify all 8 seeded accounts can log in
    for email in (
        "emp@acme.com", "mgr@acme.com", "smgr@acme.com", "fin@acme.com",
        "emp@globex.com", "mgr@globex.com", "smgr@globex.com", "fin@globex.com",
    ):
        hdr = auth_header(client, email)
        me = client.get("/api/auth/me", headers=hdr)
        assert me.status_code == 200


def test_a2_server_derives_company_from_session_ignores_client_company_id(client):
    """Case 2: Server decides company from login session; client-sent company_id is never trusted."""
    acme_headers = auth_header(client, "emp@acme.com")
    me_acme = client.get("/api/auth/me", headers=acme_headers).json()
    globex_headers = auth_header(client, "emp@globex.com")
    me_globex = client.get("/api/auth/me", headers=globex_headers).json()
    assert me_acme["company_id"] != me_globex["company_id"]

    # Create a Globex claim so company 2 has data
    globex_claim = _create_and_submit_claim(client, "emp@globex.com", 900.00, vendor="Globex Vendor")

    # Acme employee tries sending forged company_id in upload query/form, submit body, and list query
    up = client.post(
        f"/api/claims/upload?company_id={me_globex['company_id']}",
        headers=acme_headers,
        data={"company_id": str(me_globex["company_id"])},
        files={"file": ("receipt_1200_uber.jpg", make_test_image_bytes(), "image/jpeg")},
    )
    assert up.status_code == 201
    draft = up.json()
    assert draft["company_id"] == me_acme["company_id"]

    sub = client.post(
        f"/api/claims/{draft['id']}/submit",
        headers=acme_headers,
        json={
            "company_id": me_globex["company_id"],
            "amount": 1200.00,
            "expense_date": "2026-03-16",
            "vendor": "Uber India",
            "category": "Travel & Transit",
        },
    )
    assert sub.status_code == 200
    assert sub.json()["company_id"] == me_acme["company_id"]

    # Query param company_id on GET /api/claims must not return Globex claims
    listed = client.get(f"/api/claims?company_id={me_globex['company_id']}", headers=acme_headers).json()
    assert all(c["company_id"] == me_acme["company_id"] for c in listed)
    assert all(c["id"] != globex_claim["id"] for c in listed)

    # Even if a JWT payload carries a mismatched company_id claim, get_current_user uses DB company_id
    forged_claim_token = jwt.encode(
        {"sub": str(me_acme["id"]), "company_id": me_globex["company_id"], "role": "EMPLOYEE"},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )
    me_from_forged = client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {forged_claim_token}"}
    )
    assert me_from_forged.status_code == 200
    assert me_from_forged.json()["company_id"] == me_acme["company_id"]


def test_cross_company_access_returns_403(client):
    """Case 3: User requesting another company's claims or receipts gets 403 across all endpoints."""
    acme_claim = _create_and_submit_claim(client, "emp@acme.com", 1200.00)
    claim_id = acme_claim["id"]

    globex_emp_headers = auth_header(client, "emp@globex.com")
    globex_mgr_headers = auth_header(client, "mgr@globex.com")
    globex_fin_headers = auth_header(client, "fin@globex.com")

    assert client.get(f"/api/claims/{claim_id}", headers=globex_emp_headers).status_code == 403
    assert client.get(f"/api/claims/{claim_id}/receipt", headers=globex_mgr_headers).status_code == 403
    assert client.post(
        f"/api/claims/{claim_id}/decision",
        headers=globex_mgr_headers,
        json={"action": "APPROVE"},
    ).status_code == 403
    assert client.post(
        f"/api/claims/{claim_id}/decision",
        headers=globex_fin_headers,
        json={"action": "REJECT", "reason": "Wrong tenant"},
    ).status_code == 403
    assert client.post(
        f"/api/claims/{claim_id}/submit",
        headers=globex_emp_headers,
        json={
            "amount": 100.0,
            "expense_date": "2026-03-15",
            "vendor": "Tamper",
            "category": "Other",
        },
    ).status_code == 403
    assert client.delete(f"/api/claims/{claim_id}", headers=globex_emp_headers).status_code == 403

    # Same-company receipt access succeeds (200)
    acme_emp_headers = auth_header(client, "emp@acme.com")
    assert client.get(f"/api/claims/{claim_id}/receipt", headers=acme_emp_headers).status_code == 200

    # List endpoint does not leak Acme claims to Globex
    res_list = client.get("/api/claims", headers=globex_mgr_headers)
    assert res_list.status_code == 200
    assert all(c["id"] != claim_id for c in res_list.json())


# =====================================================================
# B. Receipt Reading & Schema Validation (Cases 4 - 6)
# =====================================================================

def test_b4_receipt_upload_extracts_amount_date_vendor_category(client):
    """Case 4: Employee uploads a receipt image and extraction populates amount, date, vendor, category."""
    headers = auth_header(client, "emp@acme.com")
    res = client.post(
        "/api/claims/upload",
        headers=headers,
        files={"file": ("receipt_1850_starbucks.jpg", make_test_image_bytes(), "image/jpeg")},
    )
    assert res.status_code == 201
    data = res.json()
    assert data["status"] == "DRAFT"
    assert float(data["amount"]) == 1850.00
    assert data["expense_date"] is not None
    assert data["vendor"] == "Third Wave Coffee"
    assert data["category"] == "Meals & Entertainment"

    # Rejects unsupported MIME types cleanly
    bad_file = client.post(
        "/api/claims/upload",
        headers=headers,
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad_file.status_code == 400


def test_llm_schema_validation_handles_malformed_and_low_confidence():
    """Case 5 (unit): Checks LLM output against ReceiptExtractionSchema; handles missing, invalid, failed."""
    # 1. Malformed non-JSON
    schema, low_conf, status, _ = extract_receipt_data("dummy.jpg", "dummy.jpg", raw_llm_override="not-json")
    assert schema is None
    assert status == "FAILED"
    assert set(low_conf) == {"amount", "date", "vendor", "category"}

    # 2. Empty object / missing schema keys
    schema_empty, low_empty, status_empty, _ = extract_receipt_data("dummy.jpg", "dummy.jpg", raw_llm_override="{}")
    assert schema_empty is None
    assert status_empty == "FAILED"
    assert set(low_empty) == {"amount", "date", "vendor", "category"}

    # 3. Wrong data types / out-of-bounds confidence
    bad_types = json.dumps({
        "amount": {"value": "twelve hundred", "confidence": 0.9},
        "date": {"value": "2026-03-15", "confidence": 1.5},
        "vendor": {"value": "Uber", "confidence": 0.9},
        "category": {"value": "Travel & Transit", "confidence": 0.9},
    })
    schema_bad, low_bad, status_bad, _ = extract_receipt_data("dummy.jpg", "dummy.jpg", raw_llm_override=bad_types)
    assert schema_bad is None
    assert status_bad == "FAILED"
    assert set(low_bad) == {"amount", "date", "vendor", "category"}

    # 4. Unknown category + unparseable date + low confidence on vendor -> PARTIAL & flagged
    partial_payload = json.dumps({
        "amount": {"value": 1200.50, "confidence": 0.96},
        "date": {"value": "15/03/2026", "confidence": 0.55},
        "vendor": {"value": "Blurry Cafe", "confidence": 0.62},
        "category": {"value": "Random Unknown Category", "confidence": 0.91},
    })
    schema2, low_conf2, status2, _ = extract_receipt_data("dummy.jpg", "dummy.jpg", raw_llm_override=partial_payload)
    assert schema2 is not None
    assert schema2.date.value == "2026-03-15"
    assert schema2.category.value == "Other"
    assert status2 == "PARTIAL"
    assert set(low_conf2) == {"date", "vendor", "category"}


def test_b5_b6_upload_handles_llm_failure_and_employee_review_correction_flow(client, monkeypatch):
    """Cases 5 & 6 (end-to-end): Failed/unsure LLM output creates editable draft with unsure flags, employee corrects and submits."""
    headers = auth_header(client, "emp@acme.com")

    # Simulate an LLM provider crash during upload -> must NOT 500; creates blank FAILED draft
    monkeypatch.setattr(
        "app.main.extract_receipt_data",
        lambda path, fname: (None, ["amount", "date", "vendor", "category"], "FAILED", {"error": "LLM timeout"}),
    )
    failed_up = client.post(
        "/api/claims/upload",
        headers=headers,
        files={"file": ("scan_1.jpg", make_test_image_bytes(), "image/jpeg")},
    )
    assert failed_up.status_code == 201
    failed_draft = failed_up.json()
    assert failed_draft["ai_status"] == "FAILED"
    assert set(failed_draft["ai_low_confidence_fields"]) == {"amount", "date", "vendor", "category"}
    assert failed_draft["amount"] is None

    # Simulate partial extraction where vendor & date are low-confidence (< 0.80)
    partial_json = json.dumps({
        "amount": {"value": 999.00, "confidence": 0.92},
        "date": {"value": "10/03/2026", "confidence": 0.45},
        "vendor": {"value": "Unclear Vendor", "confidence": 0.51},
        "category": {"value": "Meals & Entertainment", "confidence": 0.90},
    })
    monkeypatch.setattr(
        "app.main.extract_receipt_data",
        lambda path, fname: extract_receipt_data(path, fname, raw_llm_override=partial_json),
    )
    partial_up = client.post(
        "/api/claims/upload",
        headers=headers,
        files={"file": ("scan_2.jpg", make_test_image_bytes(), "image/jpeg")},
    )
    assert partial_up.status_code == 201
    draft = partial_up.json()
    assert draft["ai_status"] == "PARTIAL"
    assert set(draft["ai_low_confidence_fields"]) == {"date", "vendor"}

    # Employee reviews unsure fields, corrects amount, date, vendor, category, and submits
    submitted = client.post(
        f"/api/claims/{draft['id']}/submit",
        headers=headers,
        json={
            "amount": 1450.00,
            "expense_date": "2026-03-11",
            "vendor": "Third Wave Coffee",
            "category": "Meals & Entertainment",
            "notes": "Corrected blurry date and vendor from receipt",
        },
    )
    assert submitted.status_code == 200
    sub_data = submitted.json()
    assert sub_data["status"] == "PENDING_MANAGER"
    assert float(sub_data["amount"]) == 1450.00
    assert sub_data["expense_date"] == "2026-03-11"
    assert sub_data["vendor"] == "Third Wave Coffee"


# =====================================================================
# C. Approval Flow, Thresholds, Concurrency, Audit Trail (Cases 7 - 11)
# =====================================================================

def test_c7_state_machine_and_readme_diagram(client):
    """Case 7: All 5 claim states exist, invalid transitions return 409, and README draws the state flow."""
    assert {s.value for s in ClaimStatus} == {
        "DRAFT", "PENDING_MANAGER", "PENDING_FINANCE", "APPROVED", "REJECTED"
    }

    emp_headers = auth_header(client, "emp@acme.com")
    mgr_headers = auth_header(client, "mgr@acme.com")

    # Upload -> DRAFT; cannot approve/reject while DRAFT (409)
    up = client.post(
        "/api/claims/upload",
        headers=emp_headers,
        files={"file": ("draft_only.jpg", make_test_image_bytes(), "image/jpeg")},
    )
    claim_id = up.json()["id"]
    assert client.post(
        f"/api/claims/{claim_id}/decision",
        headers=mgr_headers,
        json={"action": "APPROVE"},
    ).status_code == 409

    # Submit -> PENDING_MANAGER; cannot re-submit or delete (409)
    sub = client.post(
        f"/api/claims/{claim_id}/submit",
        headers=emp_headers,
        json={
            "amount": 500.00,
            "expense_date": "2026-03-15",
            "vendor": "Uber India",
            "category": "Travel & Transit",
        },
    )
    assert sub.status_code == 200
    assert client.delete(f"/api/claims/{claim_id}", headers=emp_headers).status_code == 409
    assert client.post(
        f"/api/claims/{claim_id}/submit",
        headers=emp_headers,
        json={
            "amount": 500.00,
            "expense_date": "2026-03-15",
            "vendor": "Uber India",
            "category": "Travel & Transit",
        },
    ).status_code == 409

    with open(README_PATH, "r", encoding="utf-8") as f:
        readme_text = f.read()
    for state in ("DRAFT", "PENDING_MANAGER", "PENDING_FINANCE", "APPROVED", "REJECTED"):
        assert state in readme_text


def test_under_5000_approved_by_manager_directly(client):
    """Case 8a: Claims under ₹5,000 require Manager approval only and move directly to APPROVED."""
    claim = _create_and_submit_claim(client, "emp@acme.com", 4999.99)
    assert claim["status"] == "PENDING_MANAGER"

    mgr_headers = auth_header(client, "mgr@acme.com")
    res = client.post(
        f"/api/claims/{claim['id']}/decision",
        headers=mgr_headers,
        json={"action": "APPROVE"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "APPROVED"
    assert len(data["audit_logs"]) == 3


def test_5000_or_more_requires_manager_then_finance(client):
    """Case 8b: Claims >= ₹5,000 require Manager approval, then Finance approval."""
    claim = _create_and_submit_claim(client, "emp@acme.com", 5000.00)
    assert claim["status"] == "PENDING_MANAGER"

    fin_headers = auth_header(client, "fin@acme.com")
    mgr_headers = auth_header(client, "mgr@acme.com")

    # Finance cannot skip manager approval
    early_fin = client.post(
        f"/api/claims/{claim['id']}/decision",
        headers=fin_headers,
        json={"action": "APPROVE"},
    )
    assert early_fin.status_code == 403

    # Manager approves -> escalates to PENDING_FINANCE
    mgr_res = client.post(
        f"/api/claims/{claim['id']}/decision",
        headers=mgr_headers,
        json={"action": "APPROVE"},
    )
    assert mgr_res.status_code == 200
    assert mgr_res.json()["status"] == "PENDING_FINANCE"

    # Manager cannot act again in PENDING_FINANCE
    assert client.post(
        f"/api/claims/{claim['id']}/decision",
        headers=mgr_headers,
        json={"action": "APPROVE"},
    ).status_code == 403

    # Finance approves -> APPROVED
    fin_res = client.post(
        f"/api/claims/{claim['id']}/decision",
        headers=fin_headers,
        json={"action": "APPROVE"},
    )
    assert fin_res.status_code == 200
    assert fin_res.json()["status"] == "APPROVED"
    assert len(fin_res.json()["audit_logs"]) == 4


def test_nobody_can_approve_own_claim(client):
    """Case 9a: Nobody (Manager or Finance) can approve or reject their own claim."""
    # Manager submits own claim -> cannot approve or reject it
    mgr_claim = _create_and_submit_claim(client, "mgr@acme.com", 1500.00)
    mgr_headers = auth_header(client, "mgr@acme.com")
    res = client.post(
        f"/api/claims/{mgr_claim['id']}/decision",
        headers=mgr_headers,
        json={"action": "APPROVE"},
    )
    assert res.status_code == 403
    assert "Self-approval is forbidden" in res.json()["detail"]

    # Finance submits >= 5000 claim; Manager escalates it; Finance cannot approve own claim
    fin_claim = _create_and_submit_claim(client, "fin@acme.com", 6500.00)
    esc = client.post(
        f"/api/claims/{fin_claim['id']}/decision",
        headers=mgr_headers,
        json={"action": "APPROVE"},
    )
    assert esc.status_code == 200
    assert esc.json()["status"] == "PENDING_FINANCE"

    fin_headers = auth_header(client, "fin@acme.com")
    self_fin = client.post(
        f"/api/claims/{fin_claim['id']}/decision",
        headers=fin_headers,
        json={"action": "APPROVE"},
    )
    assert self_fin.status_code == 403

    # Regular Employee cannot approve another employee's claim
    emp_claim = _create_and_submit_claim(client, "emp@acme.com", 700.00)
    # Create second attempt by same employee (self-approval -> 403)
    emp_headers = auth_header(client, "emp@acme.com")
    assert client.post(
        f"/api/claims/{emp_claim['id']}/decision",
        headers=emp_headers,
        json={"action": "APPROVE"},
    ).status_code == 403


def test_reject_requires_reason(client):
    """Case 9b: Manager and Finance rejection require a non-empty reason."""
    # Manager reject
    claim1 = _create_and_submit_claim(client, "emp@acme.com", 800.00)
    mgr_headers = auth_header(client, "mgr@acme.com")

    assert client.post(
        f"/api/claims/{claim1['id']}/decision",
        headers=mgr_headers,
        json={"action": "REJECT", "reason": "   "},
    ).status_code == 400

    good_reject = client.post(
        f"/api/claims/{claim1['id']}/decision",
        headers=mgr_headers,
        json={"action": "REJECT", "reason": "Missing itemized GST invoice"},
    )
    assert good_reject.status_code == 200
    assert good_reject.json()["status"] == "REJECTED"
    assert good_reject.json()["rejection_reason"] == "Missing itemized GST invoice"

    # Finance reject on >= 5000 claim
    claim2 = _create_and_submit_claim(client, "emp@acme.com", 7500.00, vendor="Taj Krishna")
    assert client.post(
        f"/api/claims/{claim2['id']}/decision",
        headers=mgr_headers,
        json={"action": "APPROVE"},
    ).status_code == 200

    fin_headers = auth_header(client, "fin@acme.com")
    assert client.post(
        f"/api/claims/{claim2['id']}/decision",
        headers=fin_headers,
        json={"action": "REJECT"},
    ).status_code == 400

    fin_reject = client.post(
        f"/api/claims/{claim2['id']}/decision",
        headers=fin_headers,
        json={"action": "REJECT", "reason": "Exceeds hotel per-diem cap"},
    )
    assert fin_reject.status_code == 200
    assert fin_reject.json()["status"] == "REJECTED"
    assert fin_reject.json()["rejection_reason"] == "Exceeds hotel per-diem cap"


def test_duplicate_or_concurrent_approval_rejected(client):
    """Case 10: Two approvers acting at the same moment must never approve a claim twice."""
    # Concurrent Manager approvals (< 5000)
    claim = _create_and_submit_claim(client, "emp@acme.com", 2500.00)
    mgr_headers = auth_header(client, "mgr@acme.com")

    def attempt_mgr_approve():
        return client.post(
            f"/api/claims/{claim['id']}/decision",
            headers=mgr_headers,
            json={"action": "APPROVE"},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(attempt_mgr_approve) for _ in range(2)]
        statuses = sorted([f.result().status_code for f in futures])

    assert statuses == [200, 409]
    detail = client.get(f"/api/claims/{claim['id']}", headers=mgr_headers).json()
    assert detail["status"] == "APPROVED"
    assert sum(1 for log in detail["audit_logs"] if log["action"] == "MANAGER_APPROVED_FINAL") == 1

    # Concurrent Finance approvals (>= 5000)
    high_claim = _create_and_submit_claim(client, "emp@acme.com", 9500.00, vendor="IndiGo Airlines")
    assert client.post(
        f"/api/claims/{high_claim['id']}/decision",
        headers=mgr_headers,
        json={"action": "APPROVE"},
    ).status_code == 200

    fin_headers = auth_header(client, "fin@acme.com")

    def attempt_fin_approve():
        return client.post(
            f"/api/claims/{high_claim['id']}/decision",
            headers=fin_headers,
            json={"action": "APPROVE"},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(attempt_fin_approve) for _ in range(2)]
        fin_statuses = sorted([f.result().status_code for f in futures])

    assert fin_statuses == [200, 409]
    high_detail = client.get(f"/api/claims/{high_claim['id']}", headers=fin_headers).json()
    assert high_detail["status"] == "APPROVED"
    assert sum(1 for log in high_detail["audit_logs"] if log["action"] == "FINANCE_APPROVED_FINAL") == 1


def test_c11_audit_trail_records_who_what_when(client):
    """Case 11: Every action is recorded in an immutable audit trail with actor (who), action/transitions (what), and timestamp (when)."""
    claim = _create_and_submit_claim(client, "emp@acme.com", 8200.00, vendor="Marriott Suites")
    mgr_headers = auth_header(client, "mgr@acme.com")
    fin_headers = auth_header(client, "fin@acme.com")

    assert client.post(
        f"/api/claims/{claim['id']}/decision",
        headers=mgr_headers,
        json={"action": "APPROVE"},
    ).status_code == 200
    final_res = client.post(
        f"/api/claims/{claim['id']}/decision",
        headers=fin_headers,
        json={"action": "APPROVE"},
    )
    assert final_res.status_code == 200
    logs = final_res.json()["audit_logs"]

    assert [l["action"] for l in logs] == [
        "RECEIPT_UPLOADED",
        "CLAIM_SUBMITTED",
        "MANAGER_APPROVED_ESCALATED",
        "FINANCE_APPROVED_FINAL",
    ]
    expected_roles = ["EMPLOYEE", "EMPLOYEE", "MANAGER", "FINANCE"]
    expected_transitions = [
        (None, "DRAFT"),
        ("DRAFT", "PENDING_MANAGER"),
        ("PENDING_MANAGER", "PENDING_FINANCE"),
        ("PENDING_FINANCE", "APPROVED"),
    ]

    timestamps = []
    for log, role, (frm, to) in zip(logs, expected_roles, expected_transitions):
        assert log["actor_id"] > 0
        assert log["actor_name"]
        assert log["actor_role"] == role
        assert log["from_status"] == frm
        assert log["to_status"] == to
        assert log["created_at"]
        timestamps.append(datetime.fromisoformat(log["created_at"].replace("Z", "+00:00")))

    assert timestamps == sorted(timestamps)


def test_senior_manager_approves_manager_level_and_cannot_upload_receipts(client):
    """Senior Manager can approve/reject at manager level (and race safely with Manager), and cannot upload receipts."""
    smgr_headers = auth_header(client, "smgr@acme.com")

    # 1. Senior Manager cannot upload receipts (403 Forbidden)
    blocked_upload = client.post(
        "/api/claims/upload",
        headers=smgr_headers,
        files={"file": ("smgr_receipt.jpg", make_test_image_bytes(), "image/jpeg")},
    )
    assert blocked_upload.status_code == 403
    assert "not permitted to upload" in blocked_upload.json()["detail"]

    # 2. Senior Manager approves < ₹5,000 claim directly -> APPROVED
    low_claim = _create_and_submit_claim(client, "emp@acme.com", 2200.00, vendor="Starbucks Coffee")
    low_res = client.post(
        f"/api/claims/{low_claim['id']}/decision",
        headers=smgr_headers,
        json={"action": "APPROVE"},
    )
    assert low_res.status_code == 200
    assert low_res.json()["status"] == "APPROVED"
    assert low_res.json()["audit_logs"][-1]["actor_role"] == "SENIOR_MANAGER"
    assert low_res.json()["audit_logs"][-1]["action"] == "MANAGER_APPROVED_FINAL"

    # 3. Senior Manager approves >= ₹5,000 claim -> PENDING_FINANCE (cannot approve Finance stage)
    high_claim = _create_and_submit_claim(client, "emp@acme.com", 7200.00, vendor="Taj Krishna")
    esc_res = client.post(
        f"/api/claims/{high_claim['id']}/decision",
        headers=smgr_headers,
        json={"action": "APPROVE"},
    )
    assert esc_res.status_code == 200
    assert esc_res.json()["status"] == "PENDING_FINANCE"
    assert esc_res.json()["audit_logs"][-1]["actor_role"] == "SENIOR_MANAGER"

    # Senior Manager cannot approve PENDING_FINANCE
    assert client.post(
        f"/api/claims/{high_claim['id']}/decision",
        headers=smgr_headers,
        json={"action": "APPROVE"},
    ).status_code == 403

    # 4. Senior Manager can reject at manager stage (reason required)
    rej_claim = _create_and_submit_claim(client, "emp@acme.com", 950.00, vendor="Ola Cabs")
    assert client.post(
        f"/api/claims/{rej_claim['id']}/decision",
        headers=smgr_headers,
        json={"action": "REJECT", "reason": ""},
    ).status_code == 400
    rej_res = client.post(
        f"/api/claims/{rej_claim['id']}/decision",
        headers=smgr_headers,
        json={"action": "REJECT", "reason": "Duplicate cab fare"},
    )
    assert rej_res.status_code == 200
    assert rej_res.json()["status"] == "REJECTED"

    # 5. Cross-company Senior Manager gets 403
    globex_smgr_headers = auth_header(client, "smgr@globex.com")
    race_claim = _create_and_submit_claim(client, "emp@acme.com", 1800.00, vendor="Staples Office")
    assert client.post(
        f"/api/claims/{race_claim['id']}/decision",
        headers=globex_smgr_headers,
        json={"action": "APPROVE"},
    ).status_code == 403

    # 6. Concurrent Manager + Senior Manager approval -> exactly one 200 and one 409
    mgr_headers = auth_header(client, "mgr@acme.com")
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_mgr = pool.submit(
            lambda: client.post(
                f"/api/claims/{race_claim['id']}/decision",
                headers=mgr_headers,
                json={"action": "APPROVE"},
            )
        )
        f_smgr = pool.submit(
            lambda: client.post(
                f"/api/claims/{race_claim['id']}/decision",
                headers=smgr_headers,
                json={"action": "APPROVE"},
            )
        )
        statuses = sorted([f_mgr.result().status_code, f_smgr.result().status_code])
    assert statuses == [200, 409]


# =====================================================================
# D. Accuracy Benchmark & Improvement Verification (Cases 12 - 14)
# =====================================================================

def test_d12_d13_d14_10_receipt_accuracy_benchmark_and_readme_report():
    """Cases 12-14: 10 annotated receipt images exist, v2 improves over v1, and README reports before/after accuracy."""
    gt = load_ground_truth()
    assert len(gt) == 10
    for item in gt:
        img_path = os.path.join(RECEIPTS_DIR, item["image"])
        assert os.path.exists(img_path), f"Missing benchmark receipt image: {img_path}"
        assert item["vendor"] and item["date"] and item["amount"] > 0 and item["category"]

    report = compare_v1_vs_v2(mode="offline")
    v1 = report["v1"]
    v2 = report["v2"]

    # Every receipt in v2 validates cleanly against ReceiptExtractionSchema
    assert v2["schema_valid_count"] == 10

    # Improved v2 outperforms baseline v1 across every field
    for field in ("amount", "date", "vendor", "category"):
        assert v2["accuracy_pct"][field] > v1["accuracy_pct"][field], (
            f"Expected v2 to beat v1 on {field}: v1={v1['accuracy_pct'][field]}, v2={v2['accuracy_pct'][field]}"
        )

    assert v2["accuracy_pct"]["amount"] == 100.0
    assert v2["accuracy_pct"]["date"] == 100.0
    assert v2["accuracy_pct"]["category"] == 100.0
    assert v2["accuracy_pct"]["vendor"] >= 90.0

    with open(README_PATH, "r", encoding="utf-8") as f:
        readme = f.read()
    assert "Baseline (v1)" in readme
    assert "Improved (v2)" in readme
    assert "evaluate_accuracy.py" in readme
