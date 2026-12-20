# -*- coding: utf-8 -*-
from odoo import fields, models


class QualityDefectType(models.Model):
    _name = 'quality.defect.type'
    _description = 'Type de défaut qualité'
    _order = 'sequence, name'

    name = fields.Char(string='Défaut', required=True, translate=True)
    code = fields.Char(string='Code', required=True)
    severity = fields.Selection(
        [('minor', 'Mineur'), ('major', 'Majeur'), ('critical', 'Critique')],
        string='Gravité', required=True, default='minor')
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    description = fields.Text(string='Description')

    _sql_constraints = [
        ('code_uniq', 'unique(code)', 'Le code du type de défaut doit être unique.'),
    ]
