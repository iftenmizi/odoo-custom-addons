# -*- coding: utf-8 -*-
"""Données de démonstration (Phase 2) : produits, partenaires, nomenclatures,
8 ordres de fabrication historiques et leurs non-conformités.

Exécution (invite de commandes Windows cmd, PAS PowerShell), sur UNE seule ligne :
  "C:\\Program Files\\Odoo 18.0.xxxx\\python\\python.exe" "C:\\Program Files\\Odoo 18.0.xxxx\\server\\odoo-bin" shell -c C:\\odoo-custom-addons\\odoo.conf -d test < C:\\odoo-custom-addons\\scripts\\seed_data.py

Valeurs attendues après exécution (voir README) :
  produit = 950, défectueux = 51, taux = 5.37 %, rebuts = 42, coût rebuts = 1 635
"""
from datetime import timedelta

from odoo import fields

# --- Droits : l'utilisateur admin devient administrateur Fabrication
try:
    env['res.users'].browse(2).write(  # noqa: F821
        {'groups_id': [(4, env.ref('mrp.group_mrp_manager').id)]})  # noqa: F821
    env.cr.commit()  # noqa: F821
except Exception as exc:  # noqa: BLE001
    print("Droits admin non modifies :", exc)

if env['quality.nonconformity'].search_count([]):  # noqa: F821
    print("Données déjà présentes (%d non-conformités) : rien à faire." % env['quality.nonconformity'].search_count([]))  # noqa: F821
else:
    Product = env['product.product']  # noqa: F821
    tmpl_fields = env['product.template']._fields  # noqa: F821

    def make_product(name, cost, price):
        found = Product.search([('name', '=', name)], limit=1)
        if found:
            return found
        vals = {'name': name, 'standard_price': cost, 'list_price': price}
        if 'is_storable' in tmpl_fields:           # Odoo 18
            vals.update(type='consu', is_storable=True)
        else:                                      # Odoo 17
            vals.update(type='product')
        return Product.create(vals)

    # --- Partenaires
    env['res.partner'].create({'name': 'SARL AutoParts Algérie', 'customer_rank': 1})  # noqa: F821
    env['res.partner'].create({'name': 'Aluminium Maghreb SPA', 'supplier_rank': 1})  # noqa: F821

    # --- Produits finis et composants
    ingot = make_product('Lingot aluminium', 3.0, 0.0)
    steel = make_product('Acier brut', 2.0, 0.0)
    carter = make_product('Carter moteur aluminium', 42.0, 80.0)
    support = make_product('Support de palier', 18.0, 35.0)
    arbre = make_product('Arbre de transmission', 65.0, 120.0)

    def make_bom(prod, comps):
        old = env['mrp.bom'].search([('product_tmpl_id', '=', prod.product_tmpl_id.id)], limit=1)  # noqa: F821
        if old:
            return old
        return env['mrp.bom'].create({  # noqa: F821
            'product_tmpl_id': prod.product_tmpl_id.id,
            'product_qty': 1.0,
            'bom_line_ids': [(0, 0, {'product_id': c.id, 'product_qty': q}) for c, q in comps],
        })

    boms = {
        carter.id: make_bom(carter, [(ingot, 5.0)]),
        support.id: make_bom(support, [(steel, 2.0)]),
        arbre.id: make_bom(arbre, [(steel, 6.0)]),
    }

    def done_mo(prod, qty, days_ago):
        mo = env['mrp.production'].create({  # noqa: F821
            'product_id': prod.id, 'product_qty': qty,
            'product_uom_id': prod.uom_id.id, 'bom_id': boms[prod.id].id,
        })
        mo.action_confirm()
        try:
            mo.qty_producing = qty
            mo.with_context(skip_immediate=True, skip_consumption=True,
                            skip_backorder=True).button_mark_done()
        except Exception as exc:  # noqa: BLE001
            print("Flux standard impossible (%s) : état forcé." % exc)
        finish = fields.Datetime.now() - timedelta(days=days_ago)
        if mo.state != 'done':
            env.cr.execute("UPDATE mrp_production SET state='done' WHERE id=%s", (mo.id,))  # noqa: F821
        env.cr.execute(  # noqa: F821
            "UPDATE mrp_production SET date_finished=%s, date_start=%s WHERE id=%s",
            (finish, finish - timedelta(hours=8), mo.id))
        mo.invalidate_recordset()
        return mo, finish

    def ref(code):
        return env.ref('mrp_quality_scrap.defect_type_' + code)  # noqa: F821

    # (produit, qté, il y a N jours, [(type, qté défectueuse, décision, qté rebutée ou None)])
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
            nc = env['quality.nonconformity'].create({  # noqa: F821
                'production_id': mo.id, 'defect_type_id': ref(code).id,
                'qty_defective': dq, 'disposition': disp, 'date': finish,
                'description': 'Donnée de démonstration',
            })
            if scrapped is not None:
                nc.qty_scrapped = scrapped
            nc.action_confirm()
    env.cr.commit()  # noqa: F821
    print("Données de démonstration créées.")
    print("  OF terminés : %d" % env['mrp.production'].search_count([('state', '=', 'done')]))  # noqa: F821
    print("  Non-conformités confirmées : %d" % env['quality.nonconformity'].search_count([('state', '=', 'confirmed')]))  # noqa: F821
