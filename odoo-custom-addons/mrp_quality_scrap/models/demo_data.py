# -*- coding: utf-8 -*-
"""Bouton « Charger les données de démo » du tableau de bord : crée produits,
partenaires, nomenclatures, 8 OF terminés et 10 non-conformités (Phase 2)."""
from datetime import timedelta

from odoo import fields, models, _
from odoo.exceptions import UserError


class QualityDefectAnalysisDemo(models.TransientModel):
    _inherit = 'quality.defect.analysis'

    def action_load_demo_data(self):
        self.ensure_one()
        env = self.env
        nc_count = env['quality.nonconformity'].search_count([])
        if nc_count:
            raise UserError(_("Des non-conformités existent déjà (%d) : "
                              "les données de démo ne sont pas rechargées.", nc_count))

        Product = env['product.product']
        is_v18 = 'is_storable' in env['product.template']._fields

        def make_product(name, cost, price):
            found = Product.search([('name', '=', name)], limit=1)
            if found:
                return found
            vals = {'name': name, 'standard_price': cost, 'list_price': price}
            if is_v18:
                vals.update(type='consu', is_storable=True)
            else:
                vals.update(type='product')
            return Product.create(vals)

        def make_bom(prod, comps):
            old = env['mrp.bom'].search(
                [('product_tmpl_id', '=', prod.product_tmpl_id.id)], limit=1)
            if old:
                return old
            return env['mrp.bom'].create({
                'product_tmpl_id': prod.product_tmpl_id.id,
                'product_qty': 1.0,
                'bom_line_ids': [(0, 0, {'product_id': c.id, 'product_qty': q})
                                 for c, q in comps],
            })

        if not env['res.partner'].search([('name', '=', 'SARL AutoParts Algérie')]):
            env['res.partner'].create({'name': 'SARL AutoParts Algérie', 'customer_rank': 1})
        if not env['res.partner'].search([('name', '=', 'Aluminium Maghreb SPA')]):
            env['res.partner'].create({'name': 'Aluminium Maghreb SPA', 'supplier_rank': 1})

        ingot = make_product('Lingot aluminium', 3.0, 0.0)
        steel = make_product('Acier brut', 2.0, 0.0)
        carter = make_product('Carter moteur aluminium', 42.0, 80.0)
        support = make_product('Support de palier', 18.0, 35.0)
        arbre = make_product('Arbre de transmission', 65.0, 120.0)
        boms = {
            carter.id: make_bom(carter, [(ingot, 5.0)]),
            support.id: make_bom(support, [(steel, 2.0)]),
            arbre.id: make_bom(arbre, [(steel, 6.0)]),
        }

        def done_mo(prod, qty, days_ago):
            mo = env['mrp.production'].create({
                'product_id': prod.id, 'product_qty': qty,
                'product_uom_id': prod.uom_id.id, 'bom_id': boms[prod.id].id,
            })
            mo.action_confirm()
            try:
                with env.cr.savepoint():
                    mo.qty_producing = qty
                    mo.with_context(skip_immediate=True, skip_consumption=True,
                                    skip_backorder=True).button_mark_done()
            except Exception:  # flux standard indisponible : on force l'état
                pass
            finish = fields.Datetime.now() - timedelta(days=days_ago)
            env.cr.execute(
                "UPDATE mrp_production SET state='done', date_finished=%s, date_start=%s WHERE id=%s",
                (finish, finish - timedelta(hours=8), mo.id))
            mo.invalidate_recordset()
            return mo, finish

        plan = [
            (carter, 100, 80, [('dimension', 4, 'scrap', None)]),
            (carter, 120, 65, [('scratch', 3, 'scrap', None), ('material', 5, 'rework', None)]),
            (carter, 100, 50, []),
            (support, 200, 45, [('weld', 10, 'scrap', 8)]),
            (support, 150, 30, [('assembly', 6, 'scrap', None)]),
            (arbre, 80, 25, [('dimension', 7, 'scrap', None), ('material', 2, 'scrap', None)]),
            (arbre, 90, 10, [('scratch', 2, 'rework', None)]),
            (carter, 110, 5, [('dimension', 12, 'scrap', None)]),
        ]
        for prod, qty, days, ncs in plan:
            mo, finish = done_mo(prod, qty, days)
            for code, dq, disp, scrapped in ncs:
                nc = env['quality.nonconformity'].create({
                    'production_id': mo.id,
                    'defect_type_id': env.ref('mrp_quality_scrap.defect_type_' + code).id,
                    'qty_defective': dq, 'disposition': disp, 'date': finish,
                    'description': 'Donnée de démonstration',
                })
                if scrapped is not None:
                    nc.qty_scrapped = scrapped
                nc.action_confirm()

        self.write({'date_from': fields.Date.context_today(self) - timedelta(days=120),
                    'date_to': fields.Date.context_today(self)})
        return self.action_compute()
