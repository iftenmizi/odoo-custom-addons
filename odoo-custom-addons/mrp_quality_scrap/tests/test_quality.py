# -*- coding: utf-8 -*-
"""Tests de validation : les KPI calculés sont comparés à des valeurs connues.

Lancer :
    odoo-bin -c odoo.conf -d test_db -i mrp_quality_scrap --test-tags mrp_quality_scrap --stop-after-init
"""
from datetime import timedelta

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install', 'mrp_quality_scrap')
class TestQualityScrap(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        vals = {'name': 'Test Carter', 'standard_price': 40.0}
        if 'is_storable' in cls.env['product.template']._fields:  # Odoo 18
            vals.update(type='consu', is_storable=True)
        else:  # Odoo 17
            vals.update(type='product')
        cls.product = cls.env['product.product'].create(vals)
        cls.dim = cls.env.ref('mrp_quality_scrap.defect_type_dimension')
        cls.scratch = cls.env.ref('mrp_quality_scrap.defect_type_scratch')

    # ------------------------------------------------------------ helpers
    def _done_mo(self, qty):
        mo = self.env['mrp.production'].create({
            'product_id': self.product.id,
            'product_qty': qty,
            'product_uom_id': self.product.uom_id.id,
        })
        mo.action_confirm()
        try:
            mo.qty_producing = qty
            mo.with_context(skip_immediate=True, skip_consumption=True,
                            skip_backorder=True).button_mark_done()
        except Exception:  # flux standard indisponible : on force l'état
            pass
        if mo.state != 'done':
            self.env.cr.execute(
                "UPDATE mrp_production SET state='done', date_finished=%s WHERE id=%s",
                (fields.Datetime.now(), mo.id))
            mo.invalidate_recordset()
        return mo

    def _nc(self, mo, qty, dtype=None, disposition='scrap', confirm=True):
        nc = self.env['quality.nonconformity'].create({
            'production_id': mo.id,
            'defect_type_id': (dtype or self.dim).id,
            'qty_defective': qty,
            'disposition': disposition,
        })
        if confirm:
            nc.action_confirm()
        return nc

    # ------------------------------------------------------------ tests
    def test_mo_defect_rate(self):
        mo = self._done_mo(100)
        nc = self._nc(mo, 4)
        self.assertTrue(nc.name.startswith('NC/'))
        self.assertAlmostEqual(mo.defect_rate, 4.0, places=2)
        self.assertAlmostEqual(mo.first_pass_yield, 96.0, places=2)
        self.assertEqual(mo.qty_scrapped_nc, 4)
        self.assertFalse(mo.quality_alert)

    def test_draft_nc_not_counted(self):
        mo = self._done_mo(100)
        self._nc(mo, 10, confirm=False)
        self.assertEqual(mo.defect_rate, 0.0)

    def test_rework_is_not_scrap(self):
        mo = self._done_mo(100)
        nc = self._nc(mo, 5, disposition='rework')
        self.assertEqual(nc.qty_scrapped, 0.0)
        self.assertEqual(nc.cost_scrap, 0.0)
        self.assertAlmostEqual(mo.defect_rate, 5.0, places=2)

    def test_scrap_cost(self):
        mo = self._done_mo(100)
        nc = self._nc(mo, 3)
        self.assertAlmostEqual(nc.cost_scrap, 3 * 40.0, places=2)

    def test_constraint_scrap_greater_than_defective(self):
        mo = self._done_mo(100)
        nc = self._nc(mo, 3, confirm=False)
        with self.assertRaises(ValidationError):
            nc.qty_scrapped = 10

    def test_alert_activity_above_threshold(self):
        mo = self._done_mo(100)
        self._nc(mo, 10)  # 10 % > 5 %
        self.assertTrue(mo.quality_alert)
        self.assertTrue(mo.activity_ids)

    def test_analysis_matches_known_values(self):
        mo1, mo2 = self._done_mo(100), self._done_mo(100)
        self._nc(mo1, 4)
        self._nc(mo2, 6, dtype=self.scratch)
        today = fields.Date.context_today(self.env['quality.defect.analysis'])
        wiz = self.env['quality.defect.analysis'].create({
            'date_from': today - timedelta(days=1),
            'date_to': today + timedelta(days=1),
            'product_ids': [(6, 0, self.product.ids)],
        })
        wiz.action_compute()
        self.assertEqual(wiz.total_produced, 200)
        self.assertEqual(wiz.total_defective, 10)
        self.assertAlmostEqual(wiz.defect_rate, 5.0, places=2)
        self.assertAlmostEqual(wiz.first_pass_yield, 95.0, places=2)
        self.assertEqual(wiz.sql_defective_qty, 10)
        self.assertTrue(wiz.check_status.startswith('✔'))
        # Pareto : "rayure" (6) précède "dimension" (4)
        self.assertEqual(wiz.pareto_ids[0].defect_type_id, self.scratch)
        self.assertAlmostEqual(wiz.pareto_ids[-1].cumulative_percent, 100.0, places=2)
