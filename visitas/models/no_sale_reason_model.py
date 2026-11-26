# -*- coding: utf-8 -*-
# pyrefly: ignore [missing-import]
from odoo import models, fields, api


class HelpigoNoSaleReason(models.Model):
    """
    Motivos configurables por los que un vendedor no realizó un pedido
    durante una visita. Se sincronizan con la app Helpigo.
    """
    _name = 'helpigo.no.sale.reason'
    _description = 'Motivo de No Venta (Helpigo)'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'sequence, name'

    name = fields.Char(
        string='Motivo',
        required=True,
        translate=False,
    )
    sequence = fields.Integer(
        string='Secuencia',
        default=10,
        help='Orden en el que aparece en la aplicación móvil.',
    )
    active = fields.Boolean(
        string='Activo',
        default=True,
        help='Los motivos inactivos no se sincronizan con la app.',
    )
    company_id = fields.Many2one(
        'res.company',
        string='Empresa',
        default=lambda self: self.env.company,
        help='Deja vacío para que aplique a todas las empresas.',
    )

    visit_count = fields.Integer(
        string='# Visitas',
        compute='_compute_visit_count',
    )

    def _compute_visit_count(self):
        data = self.env['helpigo.visit'].read_group(
            [('no_sale_reason_id', 'in', self.ids)],
            ['no_sale_reason_id'],
            ['no_sale_reason_id'],
        )
        mapped = {d['no_sale_reason_id'][0]: d['no_sale_reason_id_count'] for d in data}
        for rec in self:
            rec.visit_count = mapped.get(rec.id, 0)

    def action_view_visits(self):
        """Abre las visitas asociadas a este motivo de no venta."""
        self.ensure_one()
        return {
            'name': f'Visitas — {self.name}',
            'type': 'ir.actions.act_window',
            'res_model': 'helpigo.visit',
            'view_mode': 'tree,form',
            'domain': [('no_sale_reason_id', '=', self.id)],
            'context': {'default_no_sale_reason_id': self.id},
        }
