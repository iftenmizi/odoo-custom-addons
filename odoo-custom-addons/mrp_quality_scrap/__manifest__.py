# -*- coding: utf-8 -*-
{
    'name': 'Qualité & Suivi des Rebuts (MRP)',
    'version': '18.0.1.0.0',
    'summary': "Enregistrement des non-conformités sur les ordres de fabrication "
               "et calcul des taux de défauts / rebuts",
    'category': 'Manufacturing/Quality',
    'author': 'ERP Lab - Industrial Engineering & Mechatronics',
    'license': 'LGPL-3',
    'depends': ['mrp', 'stock', 'mail'],
    'data': [
        'security/ir.model.access.csv',
        'security/security.xml',
        'data/sequence_data.xml',
        'data/defect_type_data.xml',
        'views/defect_type_views.xml',
        'views/nonconformity_views.xml',
        'views/mrp_production_views.xml',
        'views/defect_analysis_views.xml',
        'views/menus.xml',
    ],
    'installable': True,
    'application': False,
}
