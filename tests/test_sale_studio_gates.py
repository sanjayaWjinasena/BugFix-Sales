"""Sales-order gates and line helpers ported from the Clear-DB Studio computes."""

from datetime import timedelta

from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestSaleStudioGates(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env["res.partner"].create({"name": "Gate customer"})
        cls.product = cls.env["product.product"].create(
            {"name": "Gate product", "type": "product", "list_price": 100.0}
        )

    def _order(self, quotation_type, **vals):
        order = self.env["sale.order"].create(
            dict(
                {"partner_id": self.partner.id, "quotation_type": quotation_type},
                **vals,
            )
        )
        line = self.env["sale.order.line"].create(
            {"order_id": order.id, "product_id": self.product.id, "product_uom_qty": 2}
        )
        return order, line

    def test_expired(self):
        yesterday = fields.Date.context_today(self.env.user) - timedelta(days=1)
        sales, _line = self._order("Sales", validity_date=yesterday)
        self.assertTrue(sales.expired)
        project, _line = self._order("Project", validity_date=yesterday)
        self.assertFalse(project.expired, "Project quotations never expire")
        sales.validity_date = False
        self.assertFalse(sales.expired, "no validity date = not expired")

    def test_project_price_and_new_item_gates(self):
        order, line = self._order("Project")
        self.product.item_approved = False
        self.assertEqual(line.product_status, "New Item")
        self.assertTrue(order.new_item_from_project)
        self.assertTrue(order.price_not_confirmed)
        line.price_confirmed = True
        self.assertFalse(order.price_not_confirmed)
        # any unconfirmed line keeps the gate closed (Clear-DB only read the last)
        second = self.env["sale.order.line"].create(
            {"order_id": order.id, "product_id": self.product.id, "product_uom_qty": 1}
        )
        second.price_confirmed = True
        line.price_confirmed = False
        self.assertTrue(order.price_not_confirmed)
        self.product.item_approved = True
        self.assertEqual(line.product_status, "Existing Item")
        self.assertFalse(order.new_item_from_project)

    def test_gates_only_on_project_quotations(self):
        order, line = self._order("Sales")
        line.inventory_shortage = 5
        self.assertEqual(line.product_status, "Blank")
        self.assertFalse(order.price_not_confirmed)
        self.assertFalse(order.inventory_short)

    def test_inventory_short(self):
        order, line = self._order("Project")
        self.assertFalse(order.inventory_short)
        line.inventory_shortage = 3
        self.assertTrue(order.inventory_short)

    def test_credit_limit_validation(self):
        self.partner.credit_limit = 50.0
        order, _line = self._order("Sales", order_payment_method="Credit")
        self.assertTrue(order.credit_limit_validation)
        order.credit_limit_approved = True
        self.assertFalse(order.credit_limit_validation)
        order.credit_limit_approved = False
        order.order_payment_method = "Cash"
        self.assertFalse(order.credit_limit_validation)

    def test_clear_free_items(self):
        order, line = self._order("Sales")
        self.assertFalse(order.clear_free_items)
        line.clear_free_items = True
        self.assertTrue(order.clear_free_items)

    def test_main_project_no(self):
        order, line = self._order("Project")
        project = self.env["project.project"].create(
            {"name": "Gate project", "sale_order_id": order.id}
        )
        order.invalidate_recordset(["main_project_no"])
        self.assertEqual(order.main_project_no, project)
        self.assertEqual(line.main_project_no, project)
        self.assertFalse(order.main_project_2, "no side effect on main_project_2")

    def test_trans_type_is_the_product_category(self):
        _order, line = self._order("Sales")
        self.assertEqual(line.trans_type, self.product.categ_id.display_name)

    def test_transfer_inventory_ok_on_repair(self):
        order, _line = self._order("Repair")
        if not order.warehouse_id or order.warehouse_id.resupply_wh_ids:
            self.skipTest("needs a warehouse without resupply warehouses")
        self.assertTrue(order.transfer_inventory_ok, "no stock = not OK")
        self.env["stock.quant"]._update_available_quantity(
            self.product, order.warehouse_id.lot_stock_id, 5
        )
        order.invalidate_recordset(["transfer_inventory_ok"])
        self.assertFalse(order.transfer_inventory_ok)

    def test_product_item_approval_flags(self):
        template = self.product.product_tmpl_id
        self.product.write({"item_approved": True, "item_approval_request_sent": True})
        self.assertTrue(template.item_approved_prod)
        self.assertTrue(template.item_approval_request_sent_prod)
