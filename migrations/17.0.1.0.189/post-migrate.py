"""17.0.1.0.189: the customer code sequence continues after the highest AC code in
use (bug sheet Sales row 21). The data file's <function> runs on install only."""

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["res.partner"]._jin_sync_customer_code_sequence()
