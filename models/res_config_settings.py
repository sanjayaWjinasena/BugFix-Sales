from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    """Bind the four Sales-workflow config values into Settings → Sales.

    Storage lives in ir.config_parameter (per-company keys) — see
    res_company._BUGFIX_SALES_CONFIG for the key format. On this
    transient model each field is `related` to the same-name proxy
    field on res.company, so Odoo's standard settings pipeline
    (get_values / set_values) is automatic:

      * Opening Settings → Sales computes each proxy field on
        env.company (reads from ir.config_parameter).
      * Clicking Save writes back through the proxy's inverse, which
        writes to ir.config_parameter.

    No get_values / set_values override needed. Field names match the
    legacy Studio names on both res.company and the old Studio
    catalogue model, so view arch and consumer code that already
    references either place keeps working with zero changes.

    Predecessor (v20) held stored fields on this transient and
    hand-rolled get_values / set_values to sync with rows on the
    minimum_sales_margin Studio catalogue (including raw-SQL
    INSERTs to bypass automation 146's cross-company single-row
    guard). All of that goes away — Odoo's related-field write path
    on res.company covers it cleanly.
    """

    _inherit = "res.config.settings"

    minimum_sales_margin_ = fields.Float(
        related="company_id.minimum_sales_margin_",
        readonly=False,
    )
    advance_payment_ = fields.Float(
        related="company_id.advance_payment_",
        readonly=False,
    )
    sales_order_validity = fields.Integer(
        related="company_id.sales_order_validity",
        readonly=False,
    )
    last_purchase_price_validity_days = fields.Integer(
        related="company_id.last_purchase_price_validity_days",
        readonly=False,
    )
    advance_payment_journal_id = fields.Many2one(
        related="company_id.advance_payment_journal_id", readonly=False
    )
    repair_advance_payment_journal_id = fields.Many2one(
        related="company_id.repair_advance_payment_journal_id", readonly=False
    )
    advance_outstanding_account_id = fields.Many2one(
        related="company_id.advance_outstanding_account_id", readonly=False
    )
    project_analytic_plan_id = fields.Many2one(
        related="company_id.project_analytic_plan_id", readonly=False
    )
