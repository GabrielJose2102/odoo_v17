# -*- coding: utf-8 -*-
# pyrefly: ignore [missing-import]
from odoo import models, fields, api

# ==========================================
# MODELO DE PLAN DE VISITAS (RUTA SEMANAL)
# ==========================================
class HelpigoVisitPlan(models.Model):
    _name = 'helpigo.visit.plan'
    _description = 'Plan de Visitas Helpigo (Ruta Semanal)'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'day_of_week, sequence, partner_id'

    DAYS = [
        ('1', 'Lunes'),
        ('2', 'Martes'),
        ('3', 'Miercoles'),
        ('4', 'Jueves'),
        ('5', 'Viernes'),
        ('6', 'Sabado'),
        ('7', 'Domingo'),
    ]

    user_id = fields.Many2one(
        'res.users', string='Vendedor / Promotor',
        required=True, default=lambda self: self.env.user,
        index=True,
    )
    partner_id = fields.Many2one(
        'res.partner', string='Cliente',
        required=True, index=True,
    )
    day_of_week = fields.Selection(
        DAYS, string='Dia de Visita', required=True,
    )
    day_of_week_name = fields.Char(
        string='Dia', compute='_compute_day_name', store=True,
    )
    sequence = fields.Integer('Orden en la Ruta', default=10)
    company_id = fields.Many2one(
        'res.company', string='Compania',
        default=lambda self: self.env.company,
    )
    active = fields.Boolean('Activo', default=True)

    visit_count = fields.Integer(
        string='Visitas Realizadas',
        compute='_compute_visit_stats', store=False,
    )
    last_visit_date = fields.Datetime(
        string='Ultima Visita',
        compute='_compute_visit_stats', store=False,
    )
    last_visit_state = fields.Char(
        string='Estado Ultima Visita',
        compute='_compute_visit_stats', store=False,
    )

    @api.onchange('user_id')
    def _onchange_user_id(self):
        """Al cambiar el vendedor, limpiar el cliente para forzar nueva seleccion."""
        self.partner_id = False

    @api.depends('day_of_week')
    def _compute_day_name(self):
        day_map = dict(self.DAYS)
        for rec in self:
            rec.day_of_week_name = day_map.get(rec.day_of_week, '')

    def _compute_visit_stats(self):
        for rec in self:
            visits = self.env['helpigo.visit'].search([
                ('partner_id', '=', rec.partner_id.id),
                ('user_id', '=', rec.user_id.id),
            ], order='start_time desc')
            rec.visit_count = len(visits)
            if visits:
                rec.last_visit_date = visits[0].start_time
                rec.last_visit_state = visits[0].state
            else:
                rec.last_visit_date = False
                rec.last_visit_state = False

    def action_view_visits(self):
        self.ensure_one()
        return {
            'name': f'Visitas - {self.partner_id.name}',
            'type': 'ir.actions.act_window',
            'res_model': 'helpigo.visit',
            'view_mode': 'tree,form',
            'domain': [
                ('partner_id', '=', self.partner_id.id),
                ('user_id', '=', self.user_id.id),
            ],
            'context': {
                'default_partner_id': self.partner_id.id,
                'default_user_id': self.user_id.id,
            },
        }
