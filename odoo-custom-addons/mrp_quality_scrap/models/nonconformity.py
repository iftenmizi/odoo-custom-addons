# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError

THRESHOLD_PARAM = 'mrp_quality_scrap.defect_threshold'
DEFAULT_THRESHOLD = 5.0  # % de défauts au-delà duquel une alerte est levée


class QualityNonConformity(models.Model):
    _name = 'quality.nonconformity'
    _description = 'Non-conformité qualité'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(string='Référence', required=True, copy=False, readonly=True,
                       default=lambda self: _('Nouveau'))
    state = fields.Selection(
        [('draft', 'Brouillon'), ('confirmed', 'Confirmée'),
         ('closed', 'Clôturée'), ('cancel', 'Annulée')],
        string='Statut', default='draft', required=True, tracking=True, copy=False)
    production_id = fields.Many2one(
        'mrp.production', string='Ordre de fabrication', required=True, index=True,
        ondelete='restrict', tracking=True, domain="[('state', '!=', 'cancel')]")
    product_id = fields.Many2one(related='production_id.product_id', string='Produit',
                                 store=True, readonly=True)
    product_uom_id = fields.Many2one(related='production_id.product_uom_id',
                                     string='Unité', readonly=True)
    company_id = fields.Many2one(related='production_id.company_id', store=True,
                                 readonly=True)
    currency_id = fields.Many2one(related='company_id.currency_id', readonly=True)
    workcenter_id = fields.Many2one('mrp.workcenter', string='Poste de travail')
    date = fields.Datetime(string='Date de détection', default=fields.Datetime.now,
                           required=True, tracking=True)
    responsible_id = fields.Many2one('res.users', string='Responsable qualité',
                                     default=lambda self: self.env.user, tracking=True)

    defect_type_id = fields.Many2one('quality.defect.type', string='Type de défaut',
                                     required=True, tracking=True)
    severity = fields.Selection(related='defect_type_id.severity', store=True,
                                string='Gravité')
    qty_defective = fields.Float(string='Qté défectueuse', required=True, default=1.0,
                                 digits='Product Unit of Measure', tracking=True)
    disposition = fields.Selection(
        [('scrap', 'Rebut'), ('rework', 'Retouche'), ('accept', 'Accepté en dérogation')],
        string='Décision', required=True, default='scrap', tracking=True)
    qty_scrapped = fields.Float(
        string='Qté mise au rebut', digits='Product Unit of Measure',
        compute='_compute_qty_scrapped', store=True, readonly=False)
    cost_scrap = fields.Monetary(string='Coût du rebut', currency_field='currency_id',
                                 compute='_compute_cost_scrap', store=True)
    description = fields.Text(string='Cause / description')
    scrap_id = fields.Many2one('stock.scrap', string='Rebut de stock', readonly=True,
                               copy=False)

    # ------------------------------------------------------------------ helpers
    @api.model
    def _get_threshold(self):
        value = self.env['ir.config_parameter'].sudo().get_param(
            THRESHOLD_PARAM, DEFAULT_THRESHOLD)
        try:
            return float(value)
        except (TypeError, ValueError):
            return DEFAULT_THRESHOLD

    # ------------------------------------------------------------------ computes
    @api.depends('disposition', 'qty_defective')
    def _compute_qty_scrapped(self):
        for nc in self:
            nc.qty_scrapped = nc.qty_defective if nc.disposition == 'scrap' else 0.0

    @api.depends('qty_scrapped', 'product_id')
    def _compute_cost_scrap(self):
        for nc in self:
            nc.cost_scrap = nc.qty_scrapped * (nc.product_id.standard_price or 0.0)

    @api.constrains('qty_defective', 'qty_scrapped')
    def _check_quantities(self):
        for nc in self:
            if nc.qty_defective <= 0:
                raise ValidationError(_("La quantité défectueuse doit être strictement positive."))
            if nc.qty_scrapped < 0 or nc.qty_scrapped > nc.qty_defective:
                raise ValidationError(
                    _("La quantité mise au rebut doit être comprise entre 0 et la quantité défectueuse."))

    # ------------------------------------------------------------------ ORM
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals['name'] == _('Nouveau'):
                vals['name'] = (self.env['ir.sequence'].next_by_code('quality.nonconformity')
                                or _('Nouveau'))
        return super().create(vals_list)

    # ------------------------------------------------------------------ actions
    def action_confirm(self):
        for nc in self:
            if nc.state != 'draft':
                continue
            if nc.production_id.state in ('draft', 'cancel'):
                raise UserError(_("Confirmez d'abord l'ordre de fabrication %s.",
                                  nc.production_id.name))
        self.filtered(lambda n: n.state == 'draft').write({'state': 'confirmed'})
        self._check_threshold_alert()

    def action_close(self):
        self.filtered(lambda n: n.state == 'confirmed').write({'state': 'closed'})

    def action_cancel(self):
        self.filtered(lambda n: n.state != 'closed').write({'state': 'cancel'})

    def action_draft(self):
        self.filtered(lambda n: n.state == 'cancel').write({'state': 'draft'})

    def action_create_scrap(self):
        """Crée (en brouillon) le rebut de stock Odoo lié à l'OF."""
        self.ensure_one()
        if self.scrap_id:
            raise UserError(_("Un rebut de stock existe déjà pour cette non-conformité."))
        if self.qty_scrapped <= 0:
            raise UserError(_("Aucune quantité à mettre au rebut."))
        scrap = self.env['stock.scrap'].create({
            'product_id': self.product_id.id,
            'scrap_qty': self.qty_scrapped,
            'product_uom_id': self.product_uom_id.id,
            'production_id': self.production_id.id,
            'origin': self.name,
            'company_id': self.company_id.id,
        })
        self.scrap_id = scrap
        self.message_post(body=_("Rebut de stock %s créé (brouillon) : à valider.", scrap.name))
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'stock.scrap',
            'res_id': scrap.id,
            'view_mode': 'form',
            'target': 'current',
        }

    # ------------------------------------------------------------------ alert logic
    def _check_threshold_alert(self):
        """Décision automatique : si le taux de défauts de l'OF dépasse le seuil,
        poster une note sur l'OF et planifier une activité d'analyse des causes."""
        threshold = self._get_threshold()
        for mo in self.mapped('production_id'):
            if mo.defect_rate <= threshold:
                continue
            nc = self.filtered(lambda n: n.production_id == mo)[:1]
            summary = _("Alerte qualité : taux de défauts élevé")
            body = _("Le taux de défauts de l'OF %(mo)s est de %(rate).2f %% (seuil : %(thr).2f %%). "
                     "Une analyse des causes est requise.",
                     mo=mo.name, rate=mo.defect_rate, thr=threshold)
            mo.message_post(body=body)
            if not mo.activity_ids.filtered(lambda a: a.summary == summary):
                mo.activity_schedule(
                    'mail.mail_activity_data_todo',
                    summary=summary, note=body,
                    user_id=(nc.responsible_id or self.env.user).id)
