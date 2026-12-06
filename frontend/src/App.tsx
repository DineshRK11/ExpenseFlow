import React, { useEffect, useState } from "react";
import { api, getToken, setToken } from "./api";
import type { ApprovalAction, ExpenseClaim, User } from "./types";

function getErrorMessage(err: unknown): string {
  if (err instanceof Error && err.message) return err.message;
  return "Request failed";
}

const SEED_ACCOUNTS = [
  { label: "Acme — Employee (Aarav)", email: "emp@acme.com" },
  { label: "Acme — Manager (Priya)", email: "mgr@acme.com" },
  { label: "Acme — Senior Manager (Karan)", email: "smgr@acme.com" },
  { label: "Acme — Finance (Rohan)", email: "fin@acme.com" },
  { label: "Globex — Employee (Ananya)", email: "emp@globex.com" },
  { label: "Globex — Manager (Vikram)", email: "mgr@globex.com" },
  { label: "Globex — Senior Manager (Neha)", email: "smgr@globex.com" },
  { label: "Globex — Finance (Meera)", email: "fin@globex.com" },
];

const STATUS_BADGE: Record<string, { bg: string; fg: string; label: string }> =
  {
    DRAFT: { bg: "#e2e8f0", fg: "#334155", label: "Draft (Review AI)" },
    PENDING_MANAGER: {
      bg: "#fef3c7",
      fg: "#92400e",
      label: "Awaiting Manager",
    },
    PENDING_FINANCE: {
      bg: "#dbeafe",
      fg: "#1e40af",
      label: "Awaiting Finance (≥ ₹5,000)",
    },
    APPROVED: { bg: "#dcfce7", fg: "#166534", label: "Approved" },
    REJECTED: { bg: "#fee2e2", fg: "#991b1b", label: "Rejected" },
  };

function ErrorAlert({
  message,
  onClose,
}: {
  message: string | null;
  onClose: () => void;
}) {
  if (!message) return null;

  return (
    <div
      role="alert"
      style={{
        display: "flex",
        alignItems: "flex-start",
        justifyContent: "space-between",
        gap: 12,
        color: "#991b1b",
        background: "#fee2e2",
        border: "1px solid #fecaca",
        padding: "10px 14px",
        borderRadius: 8,
        marginBottom: 16,
        fontSize: 13,
        lineHeight: 1.4,
      }}
    >
      <span>{message}</span>
      <button
        type="button"
        onClick={onClose}
        aria-label="Dismiss error"
        title="Dismiss"
        style={{
          background: "transparent",
          border: "none",
          color: "#991b1b",
          fontWeight: 700,
          fontSize: 16,
          lineHeight: 1,
          padding: "0 2px",
          cursor: "pointer",
          flexShrink: 0,
        }}
      >
        ×
      </button>
    </div>
  );
}

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [authChecking, setAuthChecking] = useState<boolean>(() =>
    Boolean(getToken()),
  );
  const [email, setEmail] = useState("emp@acme.com");
  const [password, setPassword] = useState("password123");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const [claims, setClaims] = useState<ExpenseClaim[]>([]);
  const [categories, setCategories] = useState<string[]>([]);
  const [draftClaim, setDraftClaim] = useState<ExpenseClaim | null>(null);
  const [selectedClaim, setSelectedClaim] = useState<ExpenseClaim | null>(null);

  // Draft form fields
  const [amount, setAmount] = useState("");
  const [expenseDate, setExpenseDate] = useState("");
  const [vendor, setVendor] = useState("");
  const [category, setCategory] = useState("Meals & Entertainment");
  const [notes, setNotes] = useState("");

  // Rejection modal/inline input
  const [rejectingId, setRejectingId] = useState<number | null>(null);
  const [rejectReason, setRejectReason] = useState("");

  const loadWorkspace = async () => {
    try {
      const [meData, claimList, cats] = await Promise.all([
        api.me(),
        api.listClaims(),
        api.categories(),
      ]);
      setUser(meData);
      setClaims(claimList);
      setCategories(cats);
    } catch {
      setToken(null);
      setUser(null);
    } finally {
      setAuthChecking(false);
    }
  };

  useEffect(() => {
    if (getToken()) {
      loadWorkspace();
    } else {
      setAuthChecking(false);
    }
  }, []);

  const handleLogin = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.login(email, password);
      setToken(res.access_token);
      setUser(res.user);
      await loadWorkspace();
    } catch (err: unknown) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const handleLogout = () => {
    setToken(null);
    setUser(null);
    setClaims([]);
    setDraftClaim(null);
    setSelectedClaim(null);
    setError(null);
  };

  const populateDraftForm = (claim: ExpenseClaim) => {
    setDraftClaim(claim);
    setAmount(claim.amount ? String(claim.amount) : "");
    setExpenseDate(claim.expense_date || new Date().toISOString().slice(0, 10));
    setVendor(claim.vendor || "");
    setCategory(claim.category || categories[0] || "Meals & Entertainment");
    setNotes(claim.notes || "");
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(null);
    setLoading(true);
    try {
      const created = await api.uploadReceipt(file);
      populateDraftForm(created);
      await loadWorkspace();
    } catch (err: unknown) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
      e.target.value = "";
    }
  };

  const handleDeleteDraft = async (claimId: number) => {
    setError(null);
    setLoading(true);
    try {
      await api.deleteClaim(claimId);
      if (draftClaim?.id === claimId) {
        setDraftClaim(null);
      }
      await loadWorkspace();
    } catch (err: unknown) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const handleSubmitClaim = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!draftClaim) return;
    const parsedAmount = Number(amount);
    if (!Number.isFinite(parsedAmount) || parsedAmount <= 0) {
      setError("Please enter a valid positive amount.");
      return;
    }
    setError(null);
    setLoading(true);
    try {
      await api.submitClaim(draftClaim.id, {
        amount: parsedAmount,
        expense_date: expenseDate,
        vendor,
        category,
        notes,
      });
      setDraftClaim(null);
      await loadWorkspace();
    } catch (err: unknown) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const handleDecision = async (
    claimId: number,
    action: ApprovalAction,
    reason?: string,
  ) => {
    setError(null);
    setLoading(true);
    try {
      const updated = await api.decideClaim(claimId, action, reason);
      setRejectingId(null);
      setRejectReason("");
      if (selectedClaim?.id === claimId) setSelectedClaim(updated);
      await loadWorkspace();
    } catch (err: unknown) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  if (authChecking) {
    return (
      <div
        style={{
          maxWidth: 440,
          margin: "120px auto",
          textAlign: "center",
          color: "#64748b",
          fontSize: 14,
        }}
      >
        Restoring session...
      </div>
    );
  }

  if (!user) {
    return (
      <div
        style={{
          maxWidth: 440,
          margin: "64px auto",
          background: "#fff",
          padding: 28,
          borderRadius: 10,
          boxShadow: "0 2px 12px rgba(0,0,0,0.08)",
        }}
      >
        <h2 style={{ marginTop: 0 }}>ExpenseFlow Sign In</h2>
        <p style={{ color: "#64748b", fontSize: 14 }}>
          Multi-tenant AI receipt extraction & approval workflow.
        </p>

        <div style={{ marginBottom: 16 }}>
          <label
            style={{
              display: "block",
              fontSize: 12,
              fontWeight: 600,
              marginBottom: 6,
            }}
          >
            Quick-Fill Demo Account
          </label>
          <select
            value={email}
            onChange={(e) => {
              setEmail(e.target.value);
              setPassword("password123");
            }}
            style={{
              width: "100%",
              padding: 8,
              borderRadius: 6,
              border: "1px solid #cbd5e1",
            }}
          >
            {SEED_ACCOUNTS.map((acc) => (
              <option key={acc.email} value={acc.email}>
                {acc.label} ({acc.email})
              </option>
            ))}
          </select>
        </div>

        <form onSubmit={handleLogin}>
          <div style={{ marginBottom: 12 }}>
            <label style={{ display: "block", fontSize: 13, marginBottom: 4 }}>
              Email
            </label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              style={{
                width: "100%",
                padding: 8,
                boxSizing: "border-box",
                borderRadius: 6,
                border: "1px solid #cbd5e1",
              }}
            />
          </div>
          <div style={{ marginBottom: 16 }}>
            <label style={{ display: "block", fontSize: 13, marginBottom: 4 }}>
              Password
            </label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              style={{
                width: "100%",
                padding: 8,
                boxSizing: "border-box",
                borderRadius: 6,
                border: "1px solid #cbd5e1",
              }}
            />
          </div>
          <ErrorAlert message={error} onClose={() => setError(null)} />
          <button
            type="submit"
            disabled={loading}
            style={{
              width: "100%",
              padding: 10,
              background: "#0f172a",
              color: "#fff",
              border: "none",
              borderRadius: 6,
              fontWeight: 600,
              cursor: "pointer",
            }}
          >
            {loading ? "Signing in..." : "Sign In"}
          </button>
        </form>
      </div>
    );
  }

  const actionableClaims = claims.filter((c) => {
    if (c.submitter_id === user.id) return false;
    if (
      (user.role === "MANAGER" || user.role === "SENIOR_MANAGER") &&
      c.status === "PENDING_MANAGER"
    )
      return true;
    if (user.role === "FINANCE" && c.status === "PENDING_FINANCE") return true;
    return false;
  });

  const isLowConf = (field: string) =>
    draftClaim?.ai_low_confidence_fields.includes(field);

  return (
    <div style={{ maxWidth: 1050, margin: "0 auto", padding: 24 }}>
      {/* Top Bar */}
      <header
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          background: "#fff",
          padding: "14px 20px",
          borderRadius: 10,
          boxShadow: "0 1px 4px rgba(0,0,0,0.06)",
          marginBottom: 20,
        }}
      >
        <div>
          <strong style={{ fontSize: 18 }}>ExpenseFlow</strong>
          <span
            style={{
              marginLeft: 12,
              padding: "3px 10px",
              borderRadius: 999,
              background: "#e0f2fe",
              color: "#0369a1",
              fontSize: 12,
              fontWeight: 700,
            }}
          >
            {user.company_name} (Tenant #{user.company_id})
          </span>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
          <span style={{ fontSize: 14 }}>
            {user.full_name} · <strong>{user.role}</strong>
          </span>
          <button
            onClick={handleLogout}
            style={{
              padding: "6px 12px",
              borderRadius: 6,
              border: "1px solid #cbd5e1",
              background: "#fff",
              cursor: "pointer",
            }}
          >
            Sign Out
          </button>
        </div>
      </header>

      <ErrorAlert message={error} onClose={() => setError(null)} />

      {/* Actionable Approval Queue for Managers, Senior Managers & Finance */}
      {(user.role === "MANAGER" ||
        user.role === "SENIOR_MANAGER" ||
        user.role === "FINANCE") && (
        <section
          style={{
            background: "#fff",
            padding: 20,
            borderRadius: 10,
            boxShadow: "0 1px 4px rgba(0,0,0,0.06)",
            marginBottom: 20,
            borderLeft: "4px solid #2563eb",
          }}
        >
          <h3 style={{ marginTop: 0 }}>
            Needs Your Attention ({actionableClaims.length})
          </h3>
          {actionableClaims.length === 0 ? (
            <p style={{ color: "#64748b", margin: 0, fontSize: 14 }}>
              No claims currently waiting on your approval.
            </p>
          ) : (
            <table
              style={{
                width: "100%",
                borderCollapse: "collapse",
                fontSize: 14,
              }}
            >
              <thead>
                <tr
                  style={{
                    textAlign: "left",
                    borderBottom: "1px solid #e2e8f0",
                    color: "#475569",
                  }}
                >
                  <th style={{ padding: 8 }}>ID</th>
                  <th style={{ padding: 8 }}>Employee</th>
                  <th style={{ padding: 8 }}>Vendor</th>
                  <th style={{ padding: 8 }}>Date</th>
                  <th style={{ padding: 8 }}>Amount</th>
                  <th style={{ padding: 8 }}>Rule</th>
                  <th style={{ padding: 8 }}>Decision</th>
                </tr>
              </thead>
              <tbody>
                {actionableClaims.map((c) => {
                  const amt = parseFloat(c.amount || "0");
                  return (
                    <tr
                      key={c.id}
                      style={{ borderBottom: "1px solid #f1f5f9" }}
                    >
                      <td style={{ padding: 8 }}>#{c.id}</td>
                      <td style={{ padding: 8 }}>{c.submitter_name}</td>
                      <td style={{ padding: 8 }}>
                        {c.vendor} ({c.category})
                      </td>
                      <td style={{ padding: 8 }}>{c.expense_date}</td>
                      <td style={{ padding: 8, fontWeight: 700 }}>
                        ₹{amt.toLocaleString("en-IN")}
                      </td>
                      <td
                        style={{ padding: 8, fontSize: 12, color: "#475569" }}
                      >
                        {amt >= 5000 ? "≥ ₹5k: Mgr + Fin" : "< ₹5k: Mgr only"}
                      </td>
                      <td style={{ padding: 8 }}>
                        {rejectingId === c.id ? (
                          <div style={{ display: "flex", gap: 6 }}>
                            <input
                              placeholder="Reason..."
                              value={rejectReason}
                              onChange={(e) => setRejectReason(e.target.value)}
                              style={{
                                padding: 4,
                                borderRadius: 4,
                                border: "1px solid #cbd5e1",
                              }}
                            />
                            <button
                              onClick={() =>
                                handleDecision(c.id, "REJECT", rejectReason)
                              }
                              style={{
                                background: "#dc2626",
                                color: "#fff",
                                border: "none",
                                borderRadius: 4,
                                padding: "4px 8px",
                                cursor: "pointer",
                              }}
                            >
                              Confirm
                            </button>
                            <button
                              onClick={() => setRejectingId(null)}
                              style={{
                                border: "1px solid #cbd5e1",
                                borderRadius: 4,
                                padding: "4px 6px",
                              }}
                            >
                              Cancel
                            </button>
                          </div>
                        ) : (
                          <div style={{ display: "flex", gap: 6 }}>
                            <button
                              onClick={() => handleDecision(c.id, "APPROVE")}
                              style={{
                                background: "#16a34a",
                                color: "#fff",
                                border: "none",
                                borderRadius: 5,
                                padding: "5px 10px",
                                cursor: "pointer",
                                fontWeight: 600,
                              }}
                            >
                              Approve
                            </button>
                            <button
                              onClick={() => {
                                setRejectingId(c.id);
                                setRejectReason("");
                              }}
                              style={{
                                background: "#dc2626",
                                color: "#fff",
                                border: "none",
                                borderRadius: 5,
                                padding: "5px 10px",
                                cursor: "pointer",
                                fontWeight: 600,
                              }}
                            >
                              Reject
                            </button>
                            <button
                              onClick={() => setSelectedClaim(c)}
                              style={{
                                background: "#f1f5f9",
                                border: "1px solid #cbd5e1",
                                borderRadius: 5,
                                padding: "5px 8px",
                                cursor: "pointer",
                              }}
                            >
                              Details
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </section>
      )}

      {/* Upload Receipt & Review AI Extraction (blocked for Senior Managers) */}
      {user.role === "SENIOR_MANAGER" ? (
        <section
          style={{
            background: "#f8fafc",
            padding: "14px 20px",
            borderRadius: 10,
            border: "1px solid #e2e8f0",
            marginBottom: 20,
            color: "#475569",
            fontSize: 13,
          }}
        >
          <strong>Approval-Only Role:</strong> Senior Managers can approve or
          reject manager-level claims above, and are not permitted to upload
          receipts.
        </section>
      ) : (
        <section
          style={{
            background: "#fff",
            padding: 20,
            borderRadius: 10,
            boxShadow: "0 1px 4px rgba(0,0,0,0.06)",
            marginBottom: 20,
          }}
        >
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
          }}
        >
          <div>
            <h3 style={{ margin: 0 }}>New Expense Claim</h3>
            <p style={{ margin: "4px 0 0", fontSize: 13, color: "#64748b" }}>
              Upload a receipt image (JPG/PNG). AI extracts amount, date, vendor
              & category for your review.
            </p>
          </div>
          <label
            style={{
              background: "#0f172a",
              color: "#fff",
              padding: "9px 16px",
              borderRadius: 6,
              cursor: "pointer",
              fontWeight: 600,
              fontSize: 14,
            }}
          >
            {loading ? "Processing..." : "+ Upload Receipt"}
            <input
              type="file"
              accept="image/png,image/jpeg,image/webp"
              onChange={handleFileUpload}
              style={{ display: "none" }}
            />
          </label>
        </div>

        {draftClaim && (
          <form
            onSubmit={handleSubmitClaim}
            style={{
              marginTop: 18,
              paddingTop: 18,
              borderTop: "1px solid #e2e8f0",
            }}
          >
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                marginBottom: 12,
              }}
            >
              <strong>
                Review Extracted Fields — Draft #{draftClaim.id} (
                {draftClaim.receipt_filename})
              </strong>
              <span
                style={{
                  fontSize: 12,
                  padding: "3px 8px",
                  borderRadius: 6,
                  background:
                    draftClaim.ai_status === "SUCCESS"
                      ? "#dcfce7"
                      : draftClaim.ai_status === "PARTIAL"
                        ? "#fef3c7"
                        : "#fee2e2",
                  color:
                    draftClaim.ai_status === "SUCCESS"
                      ? "#166534"
                      : draftClaim.ai_status === "PARTIAL"
                        ? "#92400e"
                        : "#991b1b",
                }}
              >
                AI Status: {draftClaim.ai_status}
                {draftClaim.ai_low_confidence_fields.length > 0 &&
                  ` · Verify highlighted fields`}
              </span>
            </div>

            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(4, 1fr)",
                gap: 12,
              }}
            >
              <div>
                <label
                  style={{
                    display: "block",
                    fontSize: 12,
                    fontWeight: 600,
                    marginBottom: 4,
                  }}
                >
                  Amount (₹){" "}
                  {isLowConf("amount") && (
                    <span style={{ color: "#b45309" }}>⚠ Unsure</span>
                  )}
                </label>
                <input
                  type="number"
                  step="0.01"
                  required
                  value={amount}
                  onChange={(e) => setAmount(e.target.value)}
                  style={{
                    width: "100%",
                    padding: 8,
                    boxSizing: "border-box",
                    borderRadius: 6,
                    border: isLowConf("amount")
                      ? "2px solid #f59e0b"
                      : "1px solid #cbd5e1",
                    background: isLowConf("amount") ? "#fffbeb" : "#fff",
                  }}
                />
              </div>

              <div>
                <label
                  style={{
                    display: "block",
                    fontSize: 12,
                    fontWeight: 600,
                    marginBottom: 4,
                  }}
                >
                  Date{" "}
                  {isLowConf("date") && (
                    <span style={{ color: "#b45309" }}>⚠ Unsure</span>
                  )}
                </label>
                <input
                  type="date"
                  required
                  value={expenseDate}
                  onChange={(e) => setExpenseDate(e.target.value)}
                  style={{
                    width: "100%",
                    padding: 8,
                    boxSizing: "border-box",
                    borderRadius: 6,
                    border: isLowConf("date")
                      ? "2px solid #f59e0b"
                      : "1px solid #cbd5e1",
                    background: isLowConf("date") ? "#fffbeb" : "#fff",
                  }}
                />
              </div>

              <div>
                <label
                  style={{
                    display: "block",
                    fontSize: 12,
                    fontWeight: 600,
                    marginBottom: 4,
                  }}
                >
                  Vendor{" "}
                  {isLowConf("vendor") && (
                    <span style={{ color: "#b45309" }}>⚠ Unsure</span>
                  )}
                </label>
                <input
                  type="text"
                  required
                  value={vendor}
                  onChange={(e) => setVendor(e.target.value)}
                  style={{
                    width: "100%",
                    padding: 8,
                    boxSizing: "border-box",
                    borderRadius: 6,
                    border: isLowConf("vendor")
                      ? "2px solid #f59e0b"
                      : "1px solid #cbd5e1",
                    background: isLowConf("vendor") ? "#fffbeb" : "#fff",
                  }}
                />
              </div>

              <div>
                <label
                  style={{
                    display: "block",
                    fontSize: 12,
                    fontWeight: 600,
                    marginBottom: 4,
                  }}
                >
                  Category{" "}
                  {isLowConf("category") && (
                    <span style={{ color: "#b45309" }}>⚠ Unsure</span>
                  )}
                </label>
                <select
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  style={{
                    width: "100%",
                    padding: 8,
                    boxSizing: "border-box",
                    borderRadius: 6,
                    border: isLowConf("category")
                      ? "2px solid #f59e0b"
                      : "1px solid #cbd5e1",
                    background: isLowConf("category") ? "#fffbeb" : "#fff",
                  }}
                >
                  {categories.map((cat) => (
                    <option key={cat} value={cat}>
                      {cat}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div style={{ marginTop: 12 }}>
              <label
                style={{
                  display: "block",
                  fontSize: 12,
                  fontWeight: 600,
                  marginBottom: 4,
                }}
              >
                Business Purpose / Notes
              </label>
              <input
                type="text"
                placeholder="Optional context for approvers..."
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                style={{
                  width: "100%",
                  padding: 8,
                  boxSizing: "border-box",
                  borderRadius: 6,
                  border: "1px solid #cbd5e1",
                }}
              />
            </div>

            <div style={{ marginTop: 14, display: "flex", gap: 10 }}>
              <button
                type="submit"
                disabled={loading}
                style={{
                  background: "#2563eb",
                  color: "#fff",
                  border: "none",
                  padding: "9px 18px",
                  borderRadius: 6,
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                Submit Claim for Approval
              </button>
              <button
                type="button"
                disabled={loading}
                onClick={() => handleDeleteDraft(draftClaim.id)}
                style={{
                  background: "#fee2e2",
                  color: "#991b1b",
                  border: "1px solid #fecaca",
                  padding: "9px 14px",
                  borderRadius: 6,
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                Delete Draft
              </button>
              <button
                type="button"
                onClick={() => setDraftClaim(null)}
                style={{
                  background: "#fff",
                  border: "1px solid #cbd5e1",
                  padding: "9px 14px",
                  borderRadius: 6,
                  cursor: "pointer",
                }}
              >
                Close
              </button>
            </div>
          </form>
        )}
        </section>
      )}

      {/* All Company Claims */}
      <section
        style={{
          background: "#fff",
          padding: 20,
          borderRadius: 10,
          boxShadow: "0 1px 4px rgba(0,0,0,0.06)",
        }}
      >
        <h3 style={{ marginTop: 0 }}>
          {user.company_name} Claims ({claims.length})
        </h3>
        <table
          style={{ width: "100%", borderCollapse: "collapse", fontSize: 14 }}
        >
          <thead>
            <tr
              style={{
                textAlign: "left",
                borderBottom: "1px solid #e2e8f0",
                color: "#475569",
              }}
            >
              <th style={{ padding: 8 }}>ID</th>
              <th style={{ padding: 8 }}>Submitted By</th>
              <th style={{ padding: 8 }}>Vendor</th>
              <th style={{ padding: 8 }}>Category</th>
              <th style={{ padding: 8 }}>Date</th>
              <th style={{ padding: 8 }}>Amount</th>
              <th style={{ padding: 8 }}>Status</th>
              <th style={{ padding: 8 }}>Actions</th>
            </tr>
          </thead>
          <tbody>
            {claims.map((c) => {
              const badge = STATUS_BADGE[c.status] || {
                bg: "#eee",
                fg: "#333",
                label: c.status,
              };
              return (
                <tr key={c.id} style={{ borderBottom: "1px solid #f1f5f9" }}>
                  <td style={{ padding: 8 }}>#{c.id}</td>
                  <td style={{ padding: 8 }}>{c.submitter_name}</td>
                  <td style={{ padding: 8 }}>{c.vendor || "—"}</td>
                  <td style={{ padding: 8 }}>{c.category || "—"}</td>
                  <td style={{ padding: 8 }}>{c.expense_date || "—"}</td>
                  <td style={{ padding: 8, fontWeight: 600 }}>
                    {c.amount
                      ? `₹${parseFloat(c.amount).toLocaleString("en-IN")}`
                      : "—"}
                  </td>
                  <td style={{ padding: 8 }}>
                    <span
                      style={{
                        background: badge.bg,
                        color: badge.fg,
                        padding: "3px 8px",
                        borderRadius: 999,
                        fontSize: 12,
                        fontWeight: 600,
                      }}
                    >
                      {badge.label}
                    </span>
                    {c.rejection_reason && (
                      <div
                        style={{ fontSize: 12, color: "#991b1b", marginTop: 3 }}
                      >
                        Reason: {c.rejection_reason}
                      </div>
                    )}
                  </td>
                  <td style={{ padding: 8 }}>
                    {c.status === "DRAFT" && c.submitter_id === user.id ? (
                      <div style={{ display: "flex", gap: 6 }}>
                        <button
                          onClick={() => populateDraftForm(c)}
                          style={{
                            padding: "4px 10px",
                            borderRadius: 5,
                            border: "1px solid #2563eb",
                            color: "#2563eb",
                            background: "#fff",
                            cursor: "pointer",
                          }}
                        >
                          Resume Draft
                        </button>
                        <button
                          onClick={() => handleDeleteDraft(c.id)}
                          disabled={loading}
                          style={{
                            padding: "4px 10px",
                            borderRadius: 5,
                            border: "1px solid #fecaca",
                            color: "#991b1b",
                            background: "#fee2e2",
                            cursor: "pointer",
                          }}
                        >
                          Delete
                        </button>
                      </div>
                    ) : (
                      <button
                        onClick={() => setSelectedClaim(c)}
                        style={{
                          padding: "4px 10px",
                          borderRadius: 5,
                          border: "1px solid #cbd5e1",
                          background: "#fff",
                          cursor: "pointer",
                        }}
                      >
                        Audit Trail ({c.audit_logs.length})
                      </button>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>

      {/* Audit Trail Drawer/Modal */}
      {selectedClaim && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            background: "rgba(15,23,42,0.45)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: 20,
          }}
        >
          <div
            style={{
              background: "#fff",
              maxWidth: 620,
              width: "100%",
              borderRadius: 10,
              padding: 24,
              maxHeight: "85vh",
              overflowY: "auto",
            }}
          >
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
              }}
            >
              <h3 style={{ margin: 0 }}>
                Claim #{selectedClaim.id} — Audit Trail
              </h3>
              <button
                onClick={() => setSelectedClaim(null)}
                style={{
                  border: "1px solid #cbd5e1",
                  borderRadius: 6,
                  padding: "4px 10px",
                  cursor: "pointer",
                }}
              >
                Close
              </button>
            </div>
            <p style={{ fontSize: 13, color: "#475569" }}>
              Vendor: <strong>{selectedClaim.vendor}</strong> · Amount:{" "}
              <strong>₹{selectedClaim.amount}</strong> · Receipt:{" "}
              <em>{selectedClaim.receipt_filename}</em>
            </p>
            <ul style={{ listStyle: "none", padding: 0, margin: "16px 0 0" }}>
              {selectedClaim.audit_logs.map((log) => (
                <li
                  key={log.id}
                  style={{
                    padding: 10,
                    borderLeft: "3px solid #2563eb",
                    background: "#f8fafc",
                    marginBottom: 10,
                    borderRadius: "0 6px 6px 0",
                  }}
                >
                  <div style={{ fontSize: 13, fontWeight: 700 }}>
                    {log.action}{" "}
                    <span style={{ fontWeight: 400, color: "#64748b" }}>
                      ({log.from_status || "NEW"} → {log.to_status})
                    </span>
                  </div>
                  <div style={{ fontSize: 12, color: "#334155", marginTop: 2 }}>
                    By <strong>{log.actor_name}</strong> [{log.actor_role}] at{" "}
                    {new Date(log.created_at).toLocaleString()}
                  </div>
                  {log.details && (
                    <div
                      style={{ fontSize: 12, color: "#475569", marginTop: 4 }}
                    >
                      {log.details}
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </div>
  );
}
