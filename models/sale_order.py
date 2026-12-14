import datetime

from odoo import _, api, fields, models
from odoo.exceptions import UserError

# Header fields hidden on Sales-type quotations. Project quotations
# keep them (Project genuinely uses Recurring Plan + Main Project No
# etc.). Repair quotations are independently handled by Fix-repair's
# own _get_view override; the OR-merge in our _get_view below plays
# nicely with that — both hides stack when both apply.
_HIDE_ON_SALES_TYPE_FIELDS = (
    "service_item_available",
    "main_project_no",
    "re_estimate_request_count",  # boolean
    "re_estimate_request_count_1",  # integer counter
    "re_estimate_count",
    "plan_id",  # Recurring Plan (core)
)

# Header fields that must be filled before a Sales-type quotation can be
# saved from the form or confirmed into a Sales Order (bug sheet, Sales
# rows 1-3, 16/Oct: "Make these Fields Mandatory").
_REQUIRED_ON_SALES_CONFIRM = (
    "payment_term_id",  # Payment Terms
    "user_id",  # Salesperson
    "team_id",  # Sales Team
)


class SaleOrder(models.Model):
    _inherit = "sale.order"

    # ---- Studio-ported fields ----
    many2one_field_KjdJ3 = fields.Many2one(
        "account.budget.post", string="Budgetary Position"
    )
    # Un-TODO'd in v0.1.0.58: inverse=order_id (standard sale.order.line M2O).
    one2many_field_ERCBB = fields.One2many(
        "sale.order.line", "order_id", string="New One2many"
    )
    project_budget = fields.Many2one("crossovered.budget")
    project_group = fields.Many2one("project_groups")
    # Smart button counts. The budget, requisition and subcontracting counts
    # are computed in BugFix-Accounting / BugFix-Purchase, which define the
    # counted models' link fields and load after this module.
    created_from_sales_order_1_crossovered_budget_count = fields.Integer(
        string="Project Budget", store=False
    )
    created_from_so_x_purchase_request_count = fields.Integer(
        string="Created From SO count", store=False
    )
    sales_order_account_payment_count = fields.Integer(
        string="Sales Order count",
        store=False,
        compute="_compute_sales_order_account_payment_count",
    )
    subcontracting_so_purchase_order_count = fields.Integer(
        string="Subcontracting SO count", store=False
    )
    # ---- End Studio-ported ----

    # Selected template — for reference / re-loading. The salesperson
    # picks one from the header; the corresponding description is
    # copied into the *_text field below, which is the field actually
    # printed on the quotation.
    bugfix_sales_intro_id = fields.Many2one(
        "bugfix_sales.doc_intro",
        string="Document Introduction",
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
    )
    bugfix_sales_conclusion_id = fields.Many2one(
        "bugfix_sales.doc_conclusion",
        string="Document Conclusion",
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
    )

    # Editable copies of the template text. Storing them per-SO means
    # the salesperson can tweak wording for a specific customer without
    # touching the shared library entry.
    bugfix_sales_intro_text = fields.Text(string="Introduction")
    bugfix_sales_conclusion_text = fields.Text(string="Conclusion")

    # ------------------------------------------------------------------
    # Studio → BugFix-Sales port of Sales-workflow credit / bank-guarantee
    # / margin / overdue gate fields.
    #
    # These were created in Studio (state='manual', owned by
    # studio_customization). The Jul 2026 migration flipped them to
    # state='base' and repinned ir.model.data ownership to Fix-repair
    # via raw SQL — but no Python declaration existed. Consumed by
    # code in Fix-repair (Confirm gates) and BugFix-Sales (config
    # setters, view arch inheriting these attrs).
    #
    # Declaring them here means:
    #  - Current DB: ownership takes over cleanly on next upgrade
    #  - Fresh DB install of BugFix-Sales: the fields are actually
    #    created by the ORM instead of relying on Studio DB state
    # ------------------------------------------------------------------

    # --- Quotation type selector ------------------------------------------
    # Chooses which downstream workflow the SO drives: plain Sales,
    # Project-linked, or Repair (helpdesk ticket driven). Fix-repair's
    # project.task carries a stored related= that walks into this field,
    # so it must be Python-declared on sale.order or fresh installs of
    # Fix-repair blow up in setup_related. Kept as a Selection here to
    # match the Studio-manual shape and preserve stored values.
    quotation_type = fields.Selection(
        [
            ("Sales", "Sales"),
            ("Project", "Project"),
            ("Repair", "Repair"),
        ],
    )
    # --- Repair-flow gate flags read by Fix-repair ------------------------
    # These three fields live on sale.order (Sales-owned by definition)
    # but drive Fix-repair's Repair-Under-Guarantee (RUG) workflow. Since
    # Fix-repair's @api.depends chains walk into them and rec['...'].write
    # calls assign them, they must exist at Python setup time on any DB
    # where Fix-repair is installed — hence Python declarations here
    # rather than leaving them state=manual on sale.order.
    rug_approved = fields.Boolean(
        string="RUG Approved",
        help="Repair-Under-Guarantee approved on this SO — releases the "
        "downstream repair pickings and closes the RUG cycle.",
    )
    rug_rejected = fields.Boolean(
        string="RUG Rejected",
        help="Repair-Under-Guarantee rejected — the repair falls through "
        "to customer-pays.",
    )
    # v40: RUG confirmed flag — read by Studio invisible expressions
    # in the sale.order form arch (Confirm-button gate references
    # rug_confirmed together with rug_rejected and
    # ticket_repair_stage_state). Missed in v38's RUG batch; landing
    # now so form-arch load stops raising Name 'rug_confirmed'
    # is not defined.
    rug_confirmed = fields.Boolean(
        string="RUG Confirmed",
        help="Repair-Under-Guarantee confirmed by the operator — one "
        "step before rug_approved; used by button-gate expressions "
        'to distinguish "in review" from final decision.',
    )
    re_estimate_count = fields.Integer(
        string="Re-estimate Count",
        help="Counter incremented every time the repair is re-estimated "
        "(driven by Fix-repair). Ticket-side re-estimate status "
        "rolls up from this.",
    )
    # --- Credit-limit gate --------------------------------------------------
    credit_limit_approved = fields.Boolean()
    # --- Bank guarantee -----------------------------------------------------
    bank_guarantee_approved = fields.Boolean()
    over_bank_guarantee = fields.Boolean()
    over_bank_guarantee_amount = fields.Float()
    valid_bank_guarantee = fields.Boolean(
        string="Valid Bank Guarantee",
        related="partner_id.valid_bank_guarantee",
        store=True,
    )
    # --- Over-credit --------------------------------------------------------
    over_credit = fields.Boolean()
    over_credit_amount = fields.Float()
    # --- Over-commission ----------------------------------------------------
    over_commission = fields.Boolean()
    over_commission_approved = fields.Boolean()
    # --- Overdue ------------------------------------------------------------
    overdue = fields.Boolean()
    overdue_approved = fields.Boolean()
    # --- Margin -------------------------------------------------------------
    margin_approved = fields.Boolean()
    # Clear-DB: non-stored rollup of the lines' margin check, so Confirm hides and
    # "Request Insufficient Margin Approval" shows (bug sheet Sales row 9).
    margin_exceed = fields.Boolean(compute="_compute_margin_exceed")
    # --- Order-payment / lock / expiry --------------------------------------
    order_payment_method = fields.Selection(
        [("Cash", "Cash"), ("Credit", "Credit")],
        string="Order Payment Type",
    )
    sales_locked = fields.Boolean(string="Locked")
    unlocked = fields.Boolean()
    expired = fields.Boolean(compute="_compute_expired")
    expiry_date = fields.Date(
        string="Bank Guarantee Expiration Date",
        related="partner_id.expiry_date",
        store=True,
    )
    # --- Confirm-time gates -------------------------------------------------
    price_not_confirmed = fields.Boolean(compute="_compute_project_line_gates")
    valid_order_lines = fields.Boolean(
        compute="_compute_valid_order_lines",
        store=True,
    )

    @api.depends(
        "order_line",
        "order_line.product_uom_qty",
        "order_line.price_unit",
        "order_line.display_type",
    )
    def _compute_valid_order_lines(self):
        """True iff the SO has at least one non-note/section line with
        qty > 0 AND price > 0. Ports Clear-DB's Studio automation that
        set this boolean based on order_line contents — without the
        port, dev env's valid_order_lines stayed False forever,
        blocking the Confirm button via Fix-repair's Repair-flow
        invisible expression.
        """
        for order in self:
            valid = False
            for line in order.order_line:
                if line.display_type:  # skip section / note lines
                    continue
                if line.product_uom_qty > 0 and line.price_unit > 0:
                    valid = True
                    break
            order.valid_order_lines = valid

    # Compute-only (unstored) — reads days-of-validity from the SO's company.
    # Matches CDB compute: rec.company_id.sales_order_validity.
    sales_order_validity = fields.Integer(
        compute="_compute_sales_order_validity",
        store=False,
    )

    @api.depends("order_line.margin_exceed")
    def _compute_margin_exceed(self):
        for rec in self:
            rec.margin_exceed = any(rec.order_line.mapped("margin_exceed"))

    @api.depends("company_id")
    def _compute_sales_order_validity(self):
        for rec in self:
            rec.sales_order_validity = (
                rec.company_id.sales_order_validity or 0 if rec.company_id else 0
            )

    # --- Gates and helpers ported from the Clear-DB Studio computes ------------
    # On ISO they were plain fields, always False/empty, so the Confirm button and
    # the approval / detail buttons that read them never closed. All non-stored, as
    # on Clear-DB, so they are fresh on every read.

    @api.depends("quotation_type", "validity_date")
    @api.depends_context("tz")
    def _compute_expired(self):
        # Clear-DB: a non-Project quotation whose validity date has passed.
        # No validity date = not expired (Clear-DB would fail comparing None).
        today = fields.Date.context_today(self)
        for rec in self:
            rec.expired = bool(
                rec.quotation_type != "Project"
                and rec.validity_date
                and rec.validity_date < today
            )

    @api.depends(
        "quotation_type",
        "order_line.display_type",
        "order_line.price_confirmed",
        "order_line.product_status",
        "order_line.inventory_shortage",
        "order_line.sub_contract",
    )
    def _compute_project_line_gates(self):
        """Project-quotation gates read by the Confirm / Create PR / Update RFQ
        Cost buttons (Fix-repair builds the Confirm rule from them)."""
        for rec in self:
            lines = rec.order_line.filtered(lambda line: not line.display_type)
            project = rec.quotation_type == "Project"
            # Clear-DB only looked at the last line (its loop overwrote the
            # result); the gate means "every line price is confirmed".
            rec.price_not_confirmed = project and any(
                not line.price_confirmed for line in lines
            )
            rec.new_item_from_project = project and any(
                line.product_status == "New Item" for line in lines
            )
            rec.sub_contract = project and any(lines.mapped("sub_contract"))
            rec.inventory_short = project and any(
                line.inventory_shortage > 0 or line.sub_contract for line in lines
            )

    @api.depends(
        "partner_id",
        "partner_invoice_id.credit",
        "partner_invoice_id.credit_limit",
        "amount_total",
        "order_payment_method",
        "credit_limit_approved",
    )
    def _compute_credit_limit_validation(self):
        # Credit customer whose open balance plus this order passes the limit.
        for rec in self:
            partner = rec.partner_invoice_id
            rec.credit_limit_validation = bool(
                not rec.credit_limit_approved
                and rec.partner_id
                and rec.order_payment_method == "Credit"
                and partner.credit + rec.amount_total > partner.credit_limit
            )

    @api.depends("order_line.clear_free_items")
    def _compute_clear_free_items(self):
        # Read by "SLS - Validate Sales", which then removes the free reward lines.
        for rec in self:
            rec.clear_free_items = any(rec.order_line.mapped("clear_free_items"))

    @api.depends("quotation_type", "project_no")
    def _compute_main_project_no(self):
        # Clear-DB also filled main_project_2 here when empty; that side effect is
        # left out (a compute must not write other fields).
        projects = self.env["project.project"]
        for rec in self:
            project = projects
            if rec.quotation_type == "Project":
                project = rec.project_no
                if not project and rec.id:
                    project = projects.search([("sale_order_id", "=", rec.id)], limit=1)
            rec.main_project_no = project

    @api.depends(
        "quotation_type",
        "warehouse_id",
        "order_line.product_template_id",
        "order_line.product_uom_qty",
    )
    def _compute_transfer_inventory_ok(self):
        """Repair quotations: True when an item is NOT available - in a supplying
        warehouse whose resupply route feeds this warehouse, or, without resupply
        warehouses, in this warehouse's stock. Clear-DB's logic (one quant holding
        the full ordered quantity of the item), minus its debug records."""
        quants = self.env["stock.quant"].sudo()

        def in_stock(template, location, qty):
            return bool(
                quants.search_count(
                    [
                        ("product_tmpl_id", "=", template.id),
                        ("location_id", "=", location.id),
                        ("quantity", ">=", qty),
                    ],
                    limit=1,
                )
            )

        for rec in self:
            short = False
            warehouse = rec.warehouse_id
            if rec.quotation_type == "Repair" and warehouse:
                lines = rec.order_line.filtered("product_template_id")
                ordered = {}
                for line in lines:
                    tmpl = line.product_template_id
                    ordered[tmpl] = ordered.get(tmpl, 0.0) + line.product_uom_qty
                if warehouse.resupply_wh_ids:
                    for supplier in warehouse.resupply_wh_ids:
                        for line in lines:
                            tmpl = line.product_template_id
                            for route in tmpl.route_ids:
                                if (
                                    route.supplier_wh_id == supplier
                                    and route.supplied_wh_id == warehouse
                                    and not in_stock(
                                        tmpl, supplier.lot_stock_id, ordered[tmpl]
                                    )
                                ):
                                    short = True
                else:
                    for line in lines:
                        tmpl = line.product_template_id
                        if not in_stock(tmpl, warehouse.lot_stock_id, ordered[tmpl]):
                            short = True
            rec.transfer_inventory_ok = short

    # --- Re-estimate request tracker ---------------------------------------
    re_estimate_request_count = fields.Boolean(
        string="Re-estimate Request Count (bool)",
    )
    re_estimate_request_count_1 = fields.Integer(
        string="Re-estimate Request Count",
    )
    re_estimate_request_sent = fields.Boolean(
        string="Re-estimate Request Sent",
    )
    # --- Misc SO gates ------------------------------------------------------
    account_mandatory = fields.Boolean()
    new_item_from_project = fields.Boolean(
        string="New Item from Project",
        compute="_compute_project_line_gates",
    )
    guarantee_status = fields.Char()
    inventory_short = fields.Boolean(compute="_compute_project_line_gates")
    # --- Project link -------------------------------------------------------
    project_no = fields.Many2one(
        "project.project",
        string="Project No",
        related="task_id.project_id",
        store=True,
    )
    main_project_no = fields.Many2one(
        "project.project",
        compute="_compute_main_project_no",
    )
    # --- v33 additions ------------------------------------------------------
    # (The Studio "Test Field", a boolean named with the bare Studio prefix, was
    # removed in 17.0.1.0.178: True on no order; Odoo drops the column.)
    approval_request_sent = fields.Boolean()
    authorized_repair_user = fields.Boolean(
        readonly=True,
    )

    # --- v39 additions ------------------------------------------------------
    # Chunk 1g-audit findings (2026-08-12): 5 sale.order Studio fields
    # referenced by Studio view arch but never declared. On Clear-DB
    # state='manual' owned by studio_customization. Ported to state=base
    # here so standalone form-arch load doesn't error with
    # `"sale.order"."budget_created" field is undefined`.
    # Types + selection values verified verbatim vs Clear-DB
    # ir.model.fields (2026-08-12).
    budget_created = fields.Boolean()
    current_tot_amount = fields.Float(
        string="Current Total Amount",
    )
    current_tot_amount_1 = fields.Float(
        string="Current Total Amount (v2)",
    )
    proj_budget_status = fields.Selection(
        selection=[
            ("draft", "Draft"),
            ("cancel", "Cancelled"),
            ("confirm", "Confirmed"),
            ("validate", "Validated"),
            ("done", "Done"),
        ],
        string="Project Budget Status",
    )
    service_item_available = fields.Boolean(
        compute="_compute_service_item_available",
        store=False,
    )

    @api.depends(
        "partner_id", "partner_invoice_id", "amount_total", "bank_guarantee_approved"
    )
    def _compute_bank_guarantee_gates(self):
        """Port of Clear-DB Studio computes for bank_guarantee_notification /
        _validation (sale.order).

        Only when BG not approved, partner is a customer and its customer
        group type is not 'General': if the BG is expired or the BG amount
        is below (invoice partner credit + order total), raise validation
        for mandatory-BG partners, otherwise raise notification.
        """
        today = datetime.date.today()
        for record in self:
            notification = validation = False
            p = record.partner_id
            if not record.bank_guarantee_approved and p and (p.customer_rank or 0) > 0:
                cg = getattr(p, "customer_group", False)
                group_type = getattr(cg, "group_type", False) if cg else False
                if group_type != "General":
                    expiry = getattr(p, "expiry_date", False)
                    bg_amount = getattr(p, "bank_guarantee_amount", 0) or 0
                    exposure = (record.partner_invoice_id.credit or 0) + (
                        record.amount_total or 0
                    )
                    if (expiry and expiry < today) or bg_amount < exposure:
                        if getattr(p, "mandatory_bank_guarantee", False):
                            validation = True
                        else:
                            notification = True
            record.bank_guarantee_notification = notification
            record.bank_guarantee_validation = validation

    def _compute_sales_order_account_payment_count(self):
        """Count for the "Payments" smart button."""
        target = self.env["account.payment"]
        counts = {}
        if target.check_access_rights("read", raise_exception=False):
            counts = {
                order.id: count
                for order, count in target._read_group(
                    [("sales_order", "in", self._origin.ids)],
                    ["sales_order"],
                    ["__count"],
                )
            }
        for rec in self:
            rec.sales_order_account_payment_count = counts.get(rec._origin.id, 0)

    @api.depends("order_line.product_id.service_tracking", "order_line.product_type")
    def _compute_service_item_available(self):
        """Port of Clear-DB Studio compute (v-earlier):
        for rec in self:
          val = False
          for line in rec.order_line:
            if line.product_type == 'service':
              if line.product_id.service_tracking == 'project_only':
                val = True
          rec['service_item_available'] = val
        """
        for rec in self:
            val = False
            for line in rec.order_line:
                if (
                    line.product_type == "service"
                    and line.product_id.service_tracking == "project_only"
                ):
                    val = True
                    break
            rec.service_item_available = val

    # --- v41 bulk sale.order Studio field port ------------------------------
    # Second full pass of Chunk 1g-audit backlog. Declares every safe
    # state=manual sale.order Studio field on Clear-DB so standalone
    # form-arch load stops raising "field is undefined" for each in turn.
    #
    # Types verified verbatim vs Clear-DB `ir.model.fields` (2026-08-12).
    # Selection values likewise (see customer_payment_method).
    #
    # Deliberately SKIPPED (relations to Studio models not yet ported —
    # port them later once the target models land as Python declarations):
    #   - project_group (m2o project_groups)
    #   - project_budget (m2o crossovered.budget — deprecated)
    #   - many2one_field_KjdJ3 (m2o account.budget.post — deprecated)
    #   - one2many_field_ERCBB (o2m subclass sale.order.line)
    # The four smart button *_count fields are declared with the
    # Studio-ported fields at the top of this class (see the note there).
    #
    # Booleans (27) --------------------------------------------------------
    # BG gates: non-stored computes, as on Clear-DB (Studio fields with
    # depends 'partner_id,partner_invoice_id,amount_total'). Partner credit
    # and today's date are not trackable, so keep them store=False.
    bank_guarantee_notification = fields.Boolean(
        string="BG Notification",
        store=False,
        readonly=True,
        compute="_compute_bank_guarantee_gates",
    )
    bank_guarantee_request_sent = fields.Boolean(string="BG Request Sent")
    bank_guarantee_validation = fields.Boolean(
        string="BG Validation",
        store=False,
        readonly=True,
        compute="_compute_bank_guarantee_gates",
    )
    bg_sent = fields.Boolean(string="BG Sent")
    cancelled = fields.Boolean()
    clear_free_items = fields.Boolean(compute="_compute_clear_free_items")
    credit_limit_validation = fields.Boolean(compute="_compute_credit_limit_validation")
    fsm_done = fields.Boolean(string="FSM Done")
    fully_paid = fields.Boolean()
    grant_temporary_credit = fields.Boolean()
    margin_approval_request_sent = fields.Boolean()
    over_comm_approval_request_sent = fields.Boolean(
        string="Over Commission Approval Request Sent"
    )
    overdue_request_sent = fields.Boolean()
    petty_cash_reimbursement = fields.Boolean()
    pr_cost_updated = fields.Boolean(string="PR Cost Updated")
    pr_created = fields.Boolean(string="PR Created")
    project_item_approved = fields.Boolean()
    project_item_request_sent = fields.Boolean()
    rug_request_sent = fields.Boolean(string="RUG Request Sent")
    sell_and_win = fields.Boolean(string="Sell and Win")
    sub_contract = fields.Boolean(compute="_compute_project_line_gates")
    tem_credit_approval_request_sent = fields.Boolean(
        string="Temporary Credit Approval Request Sent"
    )
    temporary_credit_approved = fields.Boolean()
    # True when stock is NOT enough (Clear-DB label "Transfer Inventory Not OK").
    transfer_inventory_ok = fields.Boolean(
        string="Transfer Inventory OK", compute="_compute_transfer_inventory_ok"
    )
    # Compute (unstored) — True if the SO has at least one order line.
    # Matches CDB compute: iterate rec.order_line, val=True if any.
    valid_order_lines_for_projects = fields.Boolean(
        string="Valid Order Lines for Projects",
        compute="_compute_valid_order_lines_for_projects",
        store=False,
    )
    # Compute (unstored) — True if all non-display order lines have qty > 0,
    # and at least one such line exists. Matches CDB compute (val=True when
    # a real line has qty>0, but any zero-qty real line disqualifies via val3).
    valid_order_lines_for_update_rfq_cost = fields.Boolean(
        string="Valid Order Lines for Update RFQ Cost",
        compute="_compute_valid_order_lines_for_update_rfq_cost",
        store=False,
    )

    @api.depends("order_line")
    def _compute_valid_order_lines_for_projects(self):
        for rec in self:
            rec.valid_order_lines_for_projects = bool(rec.order_line)

    @api.depends("order_line.product_uom_qty", "order_line.display_type")
    def _compute_valid_order_lines_for_update_rfq_cost(self):
        for rec in self:
            real_lines = rec.order_line.filtered(lambda line: not line.display_type)
            has_positive = any(line.product_uom_qty > 0 for line in real_lines)
            has_zero = any(line.product_uom_qty == 0 for line in real_lines)
            rec.valid_order_lines_for_update_rfq_cost = has_positive and not has_zero

    valid_transfer = fields.Boolean()

    # Texts / Chars (5) ----------------------------------------------------
    confirm_validation = fields.Text()
    confirm_validation_1 = fields.Text(string="Confirm Validation (v2)")
    reject_reason = fields.Text()
    repair_validation = fields.Char()
    total = fields.Char()

    # Dates (2) ------------------------------------------------------------
    project_end_date = fields.Date()
    project_start_date = fields.Date()
    # Ticked by "PROJ - Update with Main SO" once a project order took the project
    # dates and warehouse of its task's main order (never created on the database).
    update_with_main_so = fields.Boolean(string="Update with Main SO", copy=False)

    # Floats (2) -----------------------------------------------------------
    customer_bank_guarantee = fields.Float(string="Customer BG Amount")
    customer_credit_limit = fields.Float()

    # Monetary (3) — related to partner receivables. Match CDB:
    # cust_total_receivable / _1 both point at partner_id.credit (account),
    # total_overdue points at partner_id.total_overdue (account_followup).
    cust_total_receivable = fields.Monetary(
        string="Customer Total Receivable",
        related="partner_id.credit",
        currency_field="currency_id",
        store=False,
    )
    cust_total_receivable_1 = fields.Monetary(
        string="Customer Total Receivable (v2)",
        related="partner_id.credit",
        currency_field="currency_id",
        store=False,
    )
    total_overdue = fields.Monetary(
        string="Total Overdue",
        related="partner_id.total_overdue",
        currency_field="currency_id",
        store=False,
    )

    # Binary (9) — documents + images + warranty + related info -----------
    document_1 = fields.Binary()
    document_2 = fields.Binary()
    document_3 = fields.Binary()
    image_1 = fields.Binary()
    image_2 = fields.Binary()
    image_3 = fields.Binary()
    related_information = fields.Binary()
    repair_image_01 = fields.Binary()
    repair_image_02 = fields.Binary()
    warranty_card = fields.Binary()

    # Selection (1) — related to res.partner.payment_method.
    # CDB stores this related; keeping stored here so search/filter on the
    # sale.order form works without extra joins.
    customer_payment_method = fields.Selection(
        string="Customer Payment Method",
        related="partner_id.payment_method",
        store=True,
    )

    # Many2one to safe (already-existing) target (1) ----------------------
    main_project_2 = fields.Many2one(
        "project.project",
        ondelete="set null",
    )

    # Char placeholder (was Many2many to repair_reason).
    #
    # The repair_reason model is declared in Fix-repair which loads AFTER
    # BugFix-Sales in the dep graph. At Sales install time the comodel didn't
    # exist yet, so Odoo stored relation='_unknown' in ir.model.fields — and
    # kept it stored that way even after Fix-repair created the model. Any
    # form read on sale.order then crashed with:
    #   ValueError: Invalid field 'id' on model '_unknown'
    # in fields.py line 4879 (query.order = comodel._order_to_sql(...)).
    #
    # Repair Reason on sale.order is a repair-workflow concept - Studio sourced
    # it via related='task_id.repair_reason' on CDB. Downgrading to
    # Char here loses the m2m semantics but unblocks all Sales-workflow reads.
    # Permanent fix: move the repair_reason model declaration to BugFix-Sales
    # (or an upstream shared module) so it exists before the m2m needs to
    # resolve. Ticket left in memory as an open follow-up.
    repair_reason = fields.Char()

    @api.onchange("bugfix_sales_intro_id")
    def _onchange_bugfix_sales_intro_id(self):
        for order in self:
            if order.bugfix_sales_intro_id:
                order.bugfix_sales_intro_text = order.bugfix_sales_intro_id.description

    @api.onchange("bugfix_sales_conclusion_id")
    def _onchange_bugfix_sales_conclusion_id(self):
        for order in self:
            if order.bugfix_sales_conclusion_id:
                order.bugfix_sales_conclusion_text = (
                    order.bugfix_sales_conclusion_id.description
                )

    def _bugfix_sales_check_required_on_confirm(self):
        """Block confirming a Sales-type quotation that is missing
        Payment Terms, Salesperson or Sales Team. Project and Repair
        quotations are not affected."""
        for order in self:
            if order.quotation_type not in (False, "Sales"):
                continue
            missing = [
                order._fields[fname].get_description(self.env)["string"]
                for fname in _REQUIRED_ON_SALES_CONFIRM
                if not order[fname]
            ]
            if missing:
                raise UserError(
                    _(
                        "Quotation %(name)s cannot be confirmed. "
                        "Please fill in: %(fields)s.",
                        name=order.name,
                        fields=", ".join(missing),
                    )
                )

    def action_confirm(self):
        self._bugfix_sales_check_required_on_confirm()
        return super().action_confirm()

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        """Hide the header fields listed in _HIDE_ON_SALES_TYPE_FIELDS
        on Sales-type quotations. Runs on the merged arch (post all
        inherits), so Studio-added fields are addressable by xpath.

        Merges with any existing `invisible` expression instead of
        overwriting it — e.g. Fix-repair sets
        invisible="quotation_type == 'Repair'" on the same
        fields; our OR keeps both conditions in place so a field is
        hidden on Sales OR Repair, visible on Project.
        """
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == "form":
            # `not quotation_type` also covers a brand-new SO
            # where the type hasn't been picked yet — we want the fields
            # gone from form open, not to flash into view before the
            # user selects a type.
            sales_only = "not quotation_type or quotation_type == 'Sales'"
            for fname in _HIDE_ON_SALES_TYPE_FIELDS:
                # The responsive SO header renders labels and fields as
                # sibling elements — <label for="fname"/> sits in one
                # cell, <field name="fname"/> in the next. Setting
                # invisible on the field alone leaves the label
                # dangling with no value beside it. Hide both.
                elements = arch.xpath(f"//field[@name='{fname}']") + arch.xpath(
                    f"//label[@for='{fname}']"
                )
                for el in elements:
                    existing = el.get("invisible", "")
                    if existing and existing not in ("0", "False"):
                        el.set(
                            "invisible",
                            f"({existing}) or ({sales_only})",
                        )
                    else:
                        el.set("invisible", sales_only)
            # Payment Terms / Salesperson / Sales Team are mandatory on
            # Sales-type quotations, so the form flags them on save too.
            # The server-side check in action_confirm covers every other
            # path (e.g. confirming from the list view).
            for fname in _REQUIRED_ON_SALES_CONFIRM:
                for el in arch.xpath(f"//field[@name='{fname}']"):
                    existing = el.get("required", "")
                    if existing and existing not in ("0", "False"):
                        el.set("required", f"({existing}) or ({sales_only})")
                    else:
                        el.set("required", sales_only)
        return arch, view
