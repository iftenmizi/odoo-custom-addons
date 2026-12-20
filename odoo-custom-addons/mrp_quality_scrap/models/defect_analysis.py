# -*- coding: utf-8 -*-
from collections import defaultdict
from datetime import datetime, time, timedelta

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class QualityDefectAnalysis(models.TransientModel):
    """Tableau de bord : calcule les taux de défauts sur une période.

    Formules
      taux de défauts (%) = somme qté défectueuse / somme qté produite * 100
      FPY (%)             = 100 - taux de défauts
      coût des rebuts     = somme (qté rebutée * coût standard du produit)
    Périmètre : OF terminés (state = done) dont la date de fin est dans la période,
    non-conformités confirmées ou clôturées.
    """
    _name = 'quality.defect.analysis'
    _description = "Analyse du taux de défauts"

    date_from = fields.Date(string='Du', required=True,
                            default=lambda self: fields.Date.context_today(self) - timedelta(days=90))
    date_to = fields.Date(string='Au', required=True,
                          default=lambda self: fields.Date.context_today(self))
    product_ids = fields.Many2many('product.product', string='Produits (vide = tous)')
    threshold = fields.Float(string='Seuil d\'alerte (%)', digits=(16, 2),
                             default=lambda self: self.env['quality.nonconformity']._get_threshold())

    total_produced = fields.Float(string='Qté produite', readonly=True)
    total_defective = fields.Float(string='Qté défectueuse', readonly=True)
    total_scrapped = fields.Float(string='Qté rebutée', readonly=True)
    defect_rate = fields.Float(string='Taux de défauts (%)', digits=(16, 2), readonly=True)
    first_pass_yield = fields.Float(string='FPY (%)', digits=(16, 2), readonly=True)
    scrap_cost = fields.Monetary(string='Coût des rebuts', currency_field='currency_id',
                                 readonly=True)
    global_alert = fields.Boolean(readonly=True)
    currency_id = fields.Many2one('res.currency', default=lambda self: self.env.company.currency_id)

    sql_defective_qty = fields.Float(string='Qté défectueuse (requête SQL indépendante)',
                                     readonly=True)
    check_status = fields.Char(string='Vérification', readonly=True)

    line_ids = fields.One2many('quality.defect.analysis.line', 'analysis_id', string='Par produit')
    pareto_ids = fields.One2many('quality.defect.analysis.pareto', 'analysis_id',
                                 string='Pareto des défauts')

    # ------------------------------------------------------------------
    def _period_bounds(self):
        dt_from = datetime.combine(self.date_from, time.min)
        dt_to = datetime.combine(self.date_to + timedelta(days=1), time.min)
        return dt_from, dt_to

    def action_compute(self):
        self.ensure_one()
        if self.date_from > self.date_to:
            raise ValidationError(_("La date de début doit précéder la date de fin."))
        dt_from, dt_to = self._period_bounds()

        domain = [('state', '=', 'done'),
                  ('date_finished', '>=', dt_from), ('date_finished', '<', dt_to)]
        if self.product_ids:
            domain.append(('product_id', 'in', self.product_ids.ids))
        mos = self.env['mrp.production'].search(domain)
        ncs = self.env['quality.nonconformity'].search([
            ('production_id', 'in', mos.ids), ('state', 'in', ('confirmed', 'closed'))])

        per_product = {}
        for mo in mos:
            d = per_product.setdefault(mo.product_id.id, defaultdict(float))
            d['produced'] += mo._quality_base_qty()
        per_type = defaultdict(float)
        for nc in ncs:
            d = per_product.setdefault(nc.product_id.id, defaultdict(float))
            d['defective'] += nc.qty_defective
            d['scrapped'] += nc.qty_scrapped
            d['cost'] += nc.cost_scrap
            per_type[nc.defect_type_id.id] += nc.qty_defective

        lines = []
        for pid, d in per_product.items():
            rate = d['defective'] / d['produced'] * 100.0 if d['produced'] else 0.0
            lines.append({
                'product_id': pid, 'produced_qty': d['produced'],
                'defective_qty': d['defective'], 'scrapped_qty': d['scrapped'],
                'defect_rate': rate, 'first_pass_yield': 100.0 - rate if d['produced'] else 0.0,
                'scrap_cost': d['cost'], 'is_alert': rate > self.threshold,
            })
        lines.sort(key=lambda v: v['defect_rate'], reverse=True)

        total_def = sum(per_type.values())
        pareto, cumul = [], 0.0
        for seq, (tid, qty) in enumerate(sorted(per_type.items(), key=lambda kv: kv[1], reverse=True), 1):
            pct = qty / total_def * 100.0 if total_def else 0.0
            cumul += pct
            pareto.append({'sequence': seq, 'defect_type_id': tid, 'defective_qty': qty,
                           'percent': pct, 'cumulative_percent': cumul})

        produced = sum(l['produced_qty'] for l in lines)
        defective = sum(l['defective_qty'] for l in lines)
        rate = defective / produced * 100.0 if produced else 0.0

        sql_qty = self._sql_defective_qty(dt_from, dt_to)
        ok = abs(sql_qty - defective) < 1e-6
        self.write({
            'total_produced': produced, 'total_defective': defective,
            'total_scrapped': sum(l['scrapped_qty'] for l in lines),
            'defect_rate': rate, 'first_pass_yield': 100.0 - rate if produced else 0.0,
            'scrap_cost': sum(l['scrap_cost'] for l in lines),
            'global_alert': rate > self.threshold,
            'sql_defective_qty': sql_qty,
            'check_status': (
                _("⚠ Aucun OF terminé sur cette période : cliquez sur « Charger les données de démo » "
                  "ou élargissez les dates.") if not mos
                else _("✔ Cohérent (écart nul)") if ok
                else _("✘ Écart détecté : %.2f", sql_qty - defective)),
            'line_ids': [(5, 0, 0)] + [(0, 0, v) for v in lines],
            'pareto_ids': [(5, 0, 0)] + [(0, 0, v) for v in pareto],
        })
        return {
            'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id,
            'view_mode': 'form', 'target': 'current',
        }

    def _sql_defective_qty(self, dt_from, dt_to):
        """Vérification croisée : même KPI calculé directement en SQL."""
        query = """
            SELECT COALESCE(SUM(nc.qty_defective), 0)
              FROM quality_nonconformity nc
              JOIN mrp_production mo ON mo.id = nc.production_id
             WHERE nc.state IN ('confirmed', 'closed')
               AND mo.state = 'done'
               AND mo.date_finished >= %s AND mo.date_finished < %s
               AND mo.company_id IN %s
        """
        params = [dt_from, dt_to, tuple(self.env.companies.ids)]
        if self.product_ids:
            query += " AND mo.product_id IN %s"
            params.append(tuple(self.product_ids.ids))
        self.env.cr.execute(query, params)
        return self.env.cr.fetchone()[0] or 0.0


class QualityDefectAnalysisLine(models.TransientModel):
    _name = 'quality.defect.analysis.line'
    _description = "Analyse défauts : ligne produit"
    _order = 'defect_rate desc'

    analysis_id = fields.Many2one('quality.defect.analysis', ondelete='cascade')
    product_id = fields.Many2one('product.product', string='Produit')
    produced_qty = fields.Float(string='Qté produite')
    defective_qty = fields.Float(string='Qté défectueuse')
    scrapped_qty = fields.Float(string='Qté rebutée')
    defect_rate = fields.Float(string='Taux de défauts (%)', digits=(16, 2))
    first_pass_yield = fields.Float(string='FPY (%)', digits=(16, 2))
    scrap_cost = fields.Float(string='Coût rebuts', digits=(16, 2))
    is_alert = fields.Boolean(string='Alerte')


class QualityDefectAnalysisPareto(models.TransientModel):
    _name = 'quality.defect.analysis.pareto'
    _description = "Analyse défauts : Pareto"
    _order = 'sequence'

    analysis_id = fields.Many2one('quality.defect.analysis', ondelete='cascade')
    sequence = fields.Integer()
    defect_type_id = fields.Many2one('quality.defect.type', string='Type de défaut')
    defective_qty = fields.Float(string='Qté défectueuse')
    percent = fields.Float(string='% du total', digits=(16, 2))
    cumulative_percent = fields.Float(string='% cumulé', digits=(16, 2))
