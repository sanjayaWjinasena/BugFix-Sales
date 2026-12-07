from odoo import api, fields, models


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    # ---- Studio-ported fields ----
    category = fields.Many2one("project_category")
    category_name = fields.Char(readonly=True)
    clear_free_items = fields.Boolean()
    commission = fields.Float(string="Commission %")
    cost_amount_inventory_shortage = fields.Float(
        string="Cost Amount (Inventory Shortage)"
    )
    cost_amount_req_qty = fields.Float(string="Cost Amount (Req. Qty)")
    cost_value = fields.Float()
    count_2 = fields.Integer()
    current_onhand = fields.Float()
    inventory_shortage = fields.Float()
    invt_status = fields.Boolean(string="Invt. Status")
    main_project_2 = fields.Many2one("project.project", readonly=True)
    main_project_no = fields.Many2one(
        "project.project", readonly=True, store=False, compute="_compute_studio_info"
    )
    many2one_field_btM1W = fields.Many2one("mrp.production", string="Production Order")
    margin_exceed = fields.Boolean(compute="_compute_margin_exceed")
    over_commission = fields.Boolean()
    pr_created = fields.Boolean(string="PR Created")
    price_confirmed = fields.Boolean()
    pricelist_id = fields.Many2one(
        "product.pricelist", string="Pricelist Id", readonly=True
    )
    product_status = fields.Selection(
        [
            ("Blank", "Blank"),
            ("New Item", "New Item"),
            ("Existing Item", "Existing Item"),
        ],
        readonly=True,
        store=False,
        compute="_compute_studio_info",
    )
    production_completed = fields.Boolean()
    project_no = fields.Many2one("project.project", readonly=True)
    project_no_1 = fields.Many2one(
        "project.project", string="Project No", readonly=True
    )
    purch_type = fields.Selection(
        [("Local", "Local"), ("Import", "Import")], string="Purch. Type"
    )
    quotation_type = fields.Selection(
        [("Sales", "Sales"), ("Project", "Project"), ("Repair", "Repair")],
        readonly=True,
    )
    re_estimate_count = fields.Integer(string="Re-estimate Count", readonly=True)
    re_estimate_request_sent = fields.Boolean(
        string="Re-estimate Request Sent", readonly=True
    )
    req_for_production = fields.Boolean(string="Req. for Production")
    req_qty = fields.Integer(string="Req. Qty")
    rug_confirmed = fields.Boolean(string="RUG Confirmed", readonly=True)
    sales_report_type = fields.Many2one("sales_report_type")
    sub_contract = fields.Boolean(
        string="Sub-Contract",
        readonly=True,
        store=False,
        compute="_compute_studio_info",
    )
    total = fields.Char(store=False)
    trans_type = fields.Char(readonly=True, store=False, compute="_compute_studio_info")
    unlocked = fields.Boolean(readonly=True)
    sales_warehouse_id = fields.Many2one("stock.warehouse", string="Warehouse")
    # ---- End Studio-ported ----

    # Ported from Studio (v33). Consumed by BugFix-Sales' account-mandatory
    # gate on the parent sale.order (mirrored per-line).
    account_mandatory = fields.Boolean()
    # v43: original line price captured by Fix-repair's RUG-repricing
    # logic (sale_order_line.py's create/write override on Fix-repair
    # v279+). Studio also uses this field to restore the customer-facing
    # price if RUG is later rejected. Declared here so BugFix-Sales
    # owns the schema (single home for sale.order.line Studio fields);
    # Fix-repair reads/writes via the same field name.
    price_unit_original = fields.Float()
    # v44: per-line re-estimation marker + instance counter.
    # Written by Fix-repair v283's port of Studio automation 204
    # (RR - Track Lock Status - 3): when a Repair SO is currently
    # unlocked (parent unlocked=True) and the user edits a
    # line in the form, re_estimated flips to True and
    # count_1 is set to (parent.re_estimate_count + 1).
    # sale.order-side automations 202/203 read the max count_1
    # of re-estimated lines to know the target re-estimate count for
    # the header. Declared here (BugFix-Sales owns line-level Studio
    # schema) so Fix-repair only carries the automation logic.
    re_estimated = fields.Boolean(
        string="Re-estimated",
    )
    count_1 = fields.Integer(
        string="Re-estimate Instance",
    )

    # Line helpers ported from the Clear-DB Studio computes / related fields (plain,
    # always-empty fields on ISO). Product Status feeds the order's "New Item from
    # Project" gate and Sub-Contract its "Inventory Short" gate.
    @api.depends(
        "order_id.quotation_type",
        "order_id.main_project_no",
        "product_id",
        "product_id.item_approved",
        "product_id.categ_id",
    )
    def _compute_studio_info(self):
        has_service_to_purchase = (
            "service_to_purchase" in self.env["product.product"]._fields
        )
        for line in self:
            product = line.product_id
            status = "Blank"
            # Clear-DB read the line's own quotation type, a stored copy of the
            # order's; the order's value is read directly here.
            if line.order_id.quotation_type == "Project" and product:
                status = "Existing Item" if product.item_approved else "New Item"
            line.product_status = status
            line.trans_type = product.categ_id.display_name or False
            line.main_project_no = line.order_id.main_project_no
            line.sub_contract = bool(
                has_service_to_purchase and product.service_to_purchase
            )

    # Bug sheet Sales row 9 (4/Nov): a low-margin line never asked for margin
    # approval, because the field was declared here without the compute Clear-DB
    # has (minimum_sales_margin_seed skips Python-declared fields). Clear-DB's
    # formula, unchanged, value_1 / value_2 quirk included.
    @api.depends(
        "product_id",
        "product_id.standard_price",
        "product_uom_qty",
        "price_subtotal",
        "commission",
        "quotation_type",
    )
    def _compute_margin_exceed(self):
        for record in self:
            exceeded = False
            if (
                record.product_id
                and record.quotation_type != "Project"
                and record.product_uom_qty
                and record.product_uom_qty > 0
            ):
                commission = record.price_subtotal * (record.commission / 100)
                value_1 = (
                    record.price_subtotal / record.product_uom_qty
                    - commission
                    - record.product_id.standard_price
                )
                value_2 = record.price_subtotal / record.product_uom_qty - commission
                if value_2 > 0:
                    net_margin = (value_1 / value_2) * 100
                    if net_margin and net_margin < (
                        record.company_id.minimum_sales_margin_ or 0.0
                    ):
                        exceeded = True
            record.margin_exceed = exceeded
