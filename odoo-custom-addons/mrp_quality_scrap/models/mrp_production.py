# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class MrpProduction(models.Model):
    _inherit = 'mrp.production'

    nc_ids = fields.One2many('quality.nonconformity', 'production_id',
                             string='Non-conformités')
    nc_count = fields.Integer(string='Nb non-conformités', compute='_compute_quality_kpi')
    qty_defective = fields.Float(string='Qté défectueuse', compute='_compute_quality_kpi',
                                 digits='Product Unit of Measure')
    qty_scrapped_nc = fields.Float(string='Qté rebutée', compute='_compute_quality_kpi',
                                   digits='Product Unit of Measure')
    defect_rate = fields.Float(string='Taux de défauts (%)', compute='_compute_quality_kpi',
                               digits=(16, 2))
    first_pass_yield = fields.Float(string='FPY (%)', compute='_compute_quality_kpi',
                                    digits=(16, 2))
    quality_alert = fields.Boolean(string='Alerte qualité', compute='_compute_quality_kpi')

    def _quality_base_qty(self):
        """Quantité de référence pour les taux : quantité produite, sinon planifiée."""
        self.ensure_one()
        return self.qty_produced or self.product_qty

    @api.depends('nc_ids.state', 'nc_ids.qty_defective', 'nc_ids.qty_scrapped',
                 'qty_produced', 'product_qty')
    def _compute_quality_kpi(self):
        threshold = self.env['quality.nonconformity']._get_threshold()
        for mo in self:
            valid = mo.nc_ids.filtered(lambda n: n.state in ('confirmed', 'closed'))
            defective = sum(valid.mapped('qty_defective'))
            base = mo._quality_base_qty() if mo.id else mo.product_qty
            rate = (defective / base * 100.0) if base else 0.0
            mo.nc_count = len(mo.nc_ids)
            mo.qty_defective = defective
            mo.qty_scrapped_nc = sum(valid.mapped('qty_scrapped'))
            mo.defect_rate = rate
            mo.first_pass_yield = 100.0 - rate if base else 0.0
            mo.quality_alert = rate > threshold

    def action_view_nonconformities(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Non-conformités'),
            'res_model': 'quality.nonconformity',
            'view_mode': 'list,form',
            'domain': [('production_id', '=', self.id)],
            'context': {'default_production_id': self.id},
        }

    def action_declare_nonconformity(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Nouvelle non-conformité'),
            'res_model': 'quality.nonconformity',
            'view_mode': 'form',
            'context': {'default_production_id': self.id},
        }
