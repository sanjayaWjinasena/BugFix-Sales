"""Customer-master Studio fields ported into BugFix-Sales.

These fields were originally created by Odoo Studio on res.partner
and were owned by the studio_customization module (state='manual').
The Jul 2026 migration flipped their state to 'base' and repinned
their ir.model.data rows to Fix-repair via raw SQL, but no Python
declaration existed anywhere — meaning a fresh module install on a
clean DB would not recreate them.

This file declares them under BugFix-Sales so that:
  1. On the current SH DB (where they already exist), the Python
     declaration takes over ownership on next module upgrade — same
     shape, same values.
  2. On a fresh DB install, the fields are actually created by
     Odoo's ORM at BugFix-Sales install time, not just left as
     dangling metadata.

These are all consumed by sale.order via `related=partner_id.x_...`
declarations in sale_order.py; declaring them here first guarantees
the related fields resolve.
"""

from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    # v0.1.0.58: computed count for purchase.requisition records where
    # vendor_id equals this partner. Studio declared this store=False.
    # Purchase.requisition is in standard purchase_requisition module -
    # env.get() would be safer but env['purchase.requisition'] works
    # because purchase_requisition is guaranteed by Purchase deps.
    # Kept in BugFix-Sales because Studio pinned it here.
    vendor_id__purchase_requisition_count = fields.Integer(
        string="Vendor count", store=False, compute="_compute_x_vendor_id_pr_count"
    )

    @api.depends()
    def _compute_x_vendor_id_pr_count(self):
        PR = self.env.get("purchase.requisition")
        if PR is None:
            for r in self:
                r.vendor_id__purchase_requisition_count = 0
            return
        results = PR.read_group(
            [("vendor_id", "in", self.ids)], ["vendor_id"], ["vendor_id"]
        )
        dic = {
            x["vendor_id"][0]: x["vendor_id_count"]
            for x in results
            if x.get("vendor_id")
        }
        for r in self:
            r.vendor_id__purchase_requisition_count = dic.get(r.id, 0)

    bank_guarantee_amount = fields.Float()
    expiry_date = fields.Date(
        string="Bank Guarantee Expiration Date",
    )
    payment_method = fields.Selection(
        [("Cash", "Cash"), ("Credit", "Credit")],
        string="Payment Type",
    )
    valid_bank_guarantee = fields.Boolean(
        help=(
            "True when the partner has an active bank guarantee "
            "(expiry_date in the future). Used by sale.order "
            "credit-limit gates via a related field."
        ),
    )


class ResPartnerGap(models.Model):
    _inherit = "res.partner"

    vendor_id__purchase_requisition_count = fields.Integer(string="Vendor count")


CUSTOMER_CODE_SEQUENCE = "jin.customer.code"


class ResPartnerCustomerCode(models.Model):
    """Bug sheet Sales row 21 (29/Dec): every new customer gets a unique code from
    one sequence, continuing the codes migrated from AX (AC + 6 digits), in Odoo's
    Reference field. Only the main partner (no parent), only when Reference is
    empty (a vendor's AV code is kept)."""

    _inherit = "res.partner"

    def _jin_assign_customer_code(self):
        todo = self.filtered(
            lambda p: p.customer_rank > 0 and not p.ref and not p.parent_id
        )
        if not todo:
            return
        sequence = self.env["ir.sequence"].sudo()
        for partner in todo:
            # the next code is always the last (highest) AC code in use + 1: checked
            # again for every new customer, so codes given by hand or imported are
            # never handed out twice (the no-gap sequence row is locked meanwhile)
            self._jin_sync_customer_code_sequence()
            code = sequence.next_by_code(CUSTOMER_CODE_SEQUENCE)
            if code:
                partner.ref = code

    @api.model_create_multi
    def create(self, vals_list):
        partners = super().create(vals_list)
        partners._jin_assign_customer_code()
        return partners

    def _increase_rank(self, field, n=1):
        # A partner becomes a customer (first sale / invoice): give it a code too.
        res = super()._increase_rank(field, n=n)
        if field == "customer_rank":
            self._jin_assign_customer_code()
        return res

    @api.model
    def _jin_sync_customer_code_sequence(self):
        """Set the customer code sequence to the last (highest) AC code in use + 1.
        It reads the highest code, it does not count records."""
        sequence = (
            self.env["ir.sequence"]
            .sudo()
            .search([("code", "=", CUSTOMER_CODE_SEQUENCE)], limit=1)
        )
        if not sequence:
            return
        # lock the sequence row first: a customer created at the same moment waits,
        # and Odoo retries it with the new last code
        self.env.cr.execute(
            "SELECT id FROM ir_sequence WHERE id = %s FOR UPDATE", [sequence.id]
        )
        self.env.cr.execute(
            "SELECT MAX(CAST(SUBSTRING(ref FROM 3) AS INTEGER)) FROM res_partner "
            "WHERE ref ~ '^AC[0-9]+$'"
        )
        highest = self.env.cr.fetchone()[0] or 0
        if sequence.number_next_actual != highest + 1:
            sequence.number_next_actual = highest + 1
