from odoo import api, fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    # ---- Studio-ported fields (v0.1.0.58) ----
    binary_field_lN2B8 = fields.Binary(string="New File")
    binary_field_lN2B8_filename = fields.Char(string="Filename for binary_field_lN2B8")
    category_id = fields.Integer(string="Category ID")
    char_field_zSfyl = fields.Char(string="New Text")
    clean = fields.Boolean()
    item_approval_request_sent = fields.Boolean()
    item_approval_request_sent_prod = fields.Boolean(
        compute="_compute_item_approval_prod"
    )
    item_approved = fields.Boolean()
    item_approved_prod = fields.Boolean(compute="_compute_item_approval_prod")
    many2one_field_8eWzY = fields.Many2one(
        "product.pricelist", string="Pricelist", ondelete="set null"
    )
    maximum_discount = fields.Float(string="Maximum  Discount %")
    melt_item = fields.Boolean()
    product_type = fields.Selection(
        [
            ("Motor", "Motor"),
            ("Other Products", "Other Products"),
            ("Vehicles", "Vehicles"),
            ("Pumps", "Pumps"),
            ("None", "None"),
        ],
        string="Internal Product Type",
    )
    sub_contract = fields.Boolean(string="Sub-Contract")
    tariff_code = fields.Many2one("tariffmaster", ondelete="set null")

    # Clear-DB Studio computes: the variant's approval flags, read by the Product
    # form's "Approve Item" / "Request Item Approval" buttons. Clear-DB also wrote the
    # template's own item_approved / item_approval_request_sent from here; that
    # side effect is left out (a compute must not write other fields).
    # product_variant_ids, not product_variant_id: the latter is not searchable, so Odoo
    # could not build the recompute triggers ("should be searchable" warning).
    @api.depends(
        "product_variant_ids.item_approved",
        "product_variant_ids.item_approval_request_sent",
    )
    def _compute_item_approval_prod(self):
        for template in self:
            variant = template.product_variant_id
            template.item_approved_prod = variant.item_approved
            template.item_approval_request_sent_prod = (
                variant.item_approval_request_sent
            )
