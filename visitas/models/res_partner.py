# -*- coding: utf-8 -*-
from odoo import models, fields, api

class HelpigoPartnerBuyer(models.Model):
    _name = 'helpigo.partner.buyer'
    _description = 'Contacto del Cliente'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'name asc'

    name = fields.Char(
        string='Nombre y Apellido',
        required=True,
        tracking=True
    )
    contact_type = fields.Selection([
        ('buyer', 'Comprador'),
        ('owner', 'Dueño / Propietario'),
        ('boss', 'Jefe / Encargado'),
        ('manager', 'Gerente / Administrador'),
        ('finance', 'Administración / Finanzas'),
        ('sales', 'Ventas / Comercial'),
        ('other', 'Otro'),
    ], string='Tipo de Contacto', default='buyer', required=True, tracking=True)

    phone = fields.Char(string='Teléfono 1', tracking=True)
    phone2 = fields.Char(string='Teléfono 2 / Móvil', tracking=True)
    email = fields.Char(string='Correo Electrónico', tracking=True)
    job_position = fields.Char(string='Cargo / Puesto', tracking=True)
    notes = fields.Text(string='Notas / Observaciones', tracking=True)
    active = fields.Boolean(string='Activo', default=True, tracking=True)

    partner_id = fields.Many2one(
        'res.partner',
        string='Cliente',
        ondelete='cascade',
        required=True,
        tracking=True
    )

    def action_open_contact_form(self):
        """Abre la ficha completa del contacto en modal para editar y consultar sus pistas de seguimiento."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': f'Contacto: {self.name}',
            'res_model': 'helpigo.partner.buyer',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_partner_id': self.partner_id.id},
        }

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for record in records:
            if record.partner_id:
                type_label = dict(record._fields['contact_type'].selection).get(record.contact_type, record.contact_type)
                detalles = []
                if record.phone:
                    detalles.append(f"Tel 1: {record.phone}")
                if record.phone2:
                    detalles.append(f"Tel 2: {record.phone2}")
                if record.email:
                    detalles.append(f"Email: {record.email}")
                det_str = f" ({', '.join(detalles)})" if detalles else ""

                record.partner_id.message_post(
                    body=f"<b>Nuevo contacto registrado:</b> {record.name} - <i>{type_label}</i>{det_str}",
                    message_type='comment',
                    subtype_xmlid='mail.mt_note'
                )
        return records


class ResPartnerInherit(models.Model):
    _inherit = 'res.partner'

    buyer_ids = fields.One2many(
        'helpigo.partner.buyer',
        'partner_id',
        string='Contactos'
    )

