"""Sales Team locked for sales-team members (bug sheet Sales row 16).

A user who belongs to a sales team (and is not a Sales administrator) gets the
Sales Team of their quotations filled from their own team and cannot change it.
"""

from odoo import _, api, fields, models
from odoo.exceptions import UserError

SALES_ADMIN = "sales_team.group_sale_manager"


class SaleOrder(models.Model):
    _inherit = "sale.order"

    team_locked = fields.Boolean(
        compute="_compute_team_locked",
        help="The current user belongs to a sales team: "
        "the Sales Team is theirs and read-only.",
    )

    @api.depends_context("uid")
    def _compute_team_locked(self):
        locked = self._team_lock_team()
        for order in self:
            order.team_locked = bool(locked)

    def _team_lock_team(self):
        """The current user's sales team when locked for them, else no team."""
        user = self.env.user
        if user._is_superuser() or user.has_group(SALES_ADMIN):
            return self.env["crm.team"]
        return user.sale_team_id

    def _check_team_lock(self, vals):
        team = self._team_lock_team()
        if team and vals.get("team_id") and vals["team_id"] != team.id:
            raise UserError(
                _(
                    "You belong to the sales team %(team)s: quotations use your team.",
                    team=team.display_name,
                )
            )

    @api.model_create_multi
    def create(self, vals_list):
        team = self._team_lock_team()
        for vals in vals_list:
            if team and not vals.get("team_id"):
                vals["team_id"] = team.id
            self._check_team_lock(vals)
        return super().create(vals_list)

    def write(self, vals):
        if "team_id" in vals:
            self._check_team_lock(vals)
        return super().write(vals)
