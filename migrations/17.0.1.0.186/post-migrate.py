"""17.0.1.0.186: sales records chosen in Settings instead of found by name.

Fills the new company settings once, per company, with what the old name lookups found:
- Advance Payment Journal: the journal named "Advance Payment" of that company;
- Repair Advance Payment Journal: the journal named "Advance Payment - Repairs";
- Advance Outstanding Receipts Account: the reconcilable current-asset account named
  "Outstanding Receipts" (Fix-repair's rule);
- Project Analytic Plan: the analytic plan named "Projects" (plans are shared by
  companies).
A value that is already set is never changed. Every result is logged.
"""

import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {"active_test": False})
    plan = env["account.analytic.plan"].search([("name", "=", "Projects")], limit=1)
    for company in env["res.company"].search([]):
        vals = {}
        for fname, journal_name in (
            ("advance_payment_journal_id", "Advance Payment"),
            ("repair_advance_payment_journal_id", "Advance Payment - Repairs"),
        ):
            if company[fname]:
                continue
            journal = env["account.journal"].search(
                [("name", "=", journal_name), ("company_id", "=", company.id)], limit=1
            )
            if journal:
                vals[fname] = journal.id
            _logger.info(
                "BugFix-Sales settings, %s: %s journal %s",
                company.name,
                journal_name,
                journal.display_name or "NOT FOUND",
            )
        if not company.advance_outstanding_account_id:
            account = env["account.account"].search(
                [
                    ("company_id", "=", company.id),
                    ("account_type", "=", "asset_current"),
                    ("reconcile", "=", True),
                    ("name", "=ilike", "Outstanding Receipts"),
                ],
                limit=1,
            )
            if account:
                vals["advance_outstanding_account_id"] = account.id
            _logger.info(
                "BugFix-Sales settings, %s: outstanding receipts account %s",
                company.name,
                account.display_name or "NOT FOUND",
            )
        if not company.project_analytic_plan_id:
            if plan:
                vals["project_analytic_plan_id"] = plan.id
            _logger.info(
                "BugFix-Sales settings, %s: project analytic plan %s",
                company.name,
                plan.name or "NOT FOUND",
            )
        if vals:
            company.write(vals)
