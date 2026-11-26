# -*- coding: utf-8 -*-
# pyrefly: ignore [missing-import]
from odoo import models, fields, api
# pyrefly: ignore [missing-import]
from odoo.exceptions import UserError
import json
import math

def _format_money(amount, currency=None):
    if not amount:
        return ""
    symbol = getattr(currency, 'symbol', '') or '$'
    position = getattr(currency, 'position', 'before') or 'before'
    formatted = f"{amount:,.2f}"
    if position == 'after':
        return f"{formatted} {symbol}".strip()
    return f"{symbol} {formatted}".strip()

# Evitar que PIL rechace imágenes grandes ya almacenadas en DB
# al actualizar el módulo (DecompressionBombWarning → Signal 9).
# El límite de 200M px es seguro para fotos de cámara real;
# el default de Pillow (89M) es demasiado conservador para Odoo.
try:
    from PIL import Image as _PILImage
    _PILImage.MAX_IMAGE_PIXELS = 200_000_000
except ImportError:
    pass


# ==========================================
# 1. MODELO PRINCIPAL DE VISITA
# ==========================================
class HelpigoVisit(models.Model):
    _name = 'helpigo.visit'
    _description = 'Ejecución de Visita Helpigo'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'start_time desc'

    _sql_constraints = [
        ('app_visit_id_unique', 'unique(app_visit_id)', 'El ID de la app ya existe (Visita duplicada).')
    ]


    name = fields.Char('Referencia', default='Nueva Visita', copy=False, readonly=True)
    app_visit_id = fields.Char('ID Visita App', index=True, copy=False)
    partner_id = fields.Many2one('res.partner', string='Cliente', required=True)
    user_id = fields.Many2one('res.users', string='Vendedor / Promotor', default=lambda self: self.env.user)
    
    start_time = fields.Datetime('Inicio de Visita', required=True)
    end_time = fields.Datetime('Fin de Visita')
    state = fields.Selection([
        ('pending', 'Pendiente'),
        ('in_progress', 'En Curso'),
        ('completed', 'Completada'),
        ('cancelled', 'Cancelada')
    ], string='Estado', default='pending')
    
    latitude = fields.Float('Latitud Fin', digits=(10, 7))
    longitude = fields.Float('Longitud Fin', digits=(10, 7))

    start_latitude = fields.Float('Latitud Inicio', digits=(10, 7))
    start_longitude = fields.Float('Longitud Inicio', digits=(10, 7))
    start_distance_meters = fields.Float('Distancia al Inicio (m)', help="Distancia en metros entre la ubicación de inicio de la visita y las coordenadas configuradas para el cliente.")

    # Relaciones con los sub-módulos
    survey_answer_ids = fields.One2many('helpigo.visit.survey.answer', 'visit_id', string='Respuestas a Encuestas')
    inventory_count_ids = fields.One2many('helpigo.visit.inventory.count', 'visit_id', string='Conteo de Inventario')
    competitor_price_ids = fields.One2many('helpigo.visit.competitor.price', 'visit_id', string='Precios Competencia')
    sale_order_ids = fields.One2many('sale.order', 'helpigo_visit_id', string='Pedidos Relacionados')
    account_payment_ids = fields.One2many('account.payment', 'helpigo_visit_id', string='Cobros Relacionados')
    shelf_arrangement_ids = fields.One2many('helpigo.shelf.arrangement', 'visit_id', string='Acomodos de Anaquel')
    shelf_arrangement_count = fields.Integer('Cantidad de Acomodos', compute='_compute_shelf_arrangement_count')

    # Motivo de No Venta (solo cuando no se generó pedido)
    no_sale_reason_id = fields.Many2one(
        'helpigo.no.sale.reason',
        string='Motivo de No Venta',
        ondelete='set null',
        index=True,
    )
    no_sale_reason_name = fields.Char(
        string='Motivo (texto)',
        help='Copia del nombre del motivo al momento de la visita, para historial.',
    )

    is_this_week = fields.Boolean(
        string='Es de esta semana',
        compute='_compute_is_this_week',
        search='_search_is_this_week'
    )

    # ── Validación de ubicación vs Cliente (Geocerca) ────────────────────────
    distance_meters = fields.Float(
        string='Distancia al Cliente (m)',
        compute='_compute_partner_distance',
        store=True,
        help='Distancia calculada en metros entre la ubicación de la visita y las coordenadas del cliente.'
    )
    distance_text = fields.Char(
        string='Ubicación vs Cliente',
        compute='_compute_partner_distance',
        store=True,
        help='Etiqueta descriptiva para visualización en tarjetas: "En el cliente", "A 1.8 km del cliente", etc.'
    )
    is_at_partner = fields.Boolean(
        string='¿En el Cliente?',
        compute='_compute_partner_distance',
        store=True,
        help='Verdadero si la distancia es menor o igual al rango de tolerancia (200 metros).'
    )

    company_id = fields.Many2one(
        'res.company',
        string='Compañía',
        default=lambda self: self.env.company,
    )
    currency_id = fields.Many2one(
        'res.currency',
        string='Moneda',
        related='company_id.currency_id',
        depends=['company_id.currency_id'],
        store=True,
    )
    total_sale_amount = fields.Monetary(
        string='Monto Total Pedidos',
        compute='_compute_visit_financials',
        currency_field='currency_id',
        store=True,
        help='Suma total de los pedidos de venta vinculados a esta visita.'
    )
    total_payment_amount = fields.Monetary(
        string='Monto Total Cobrado',
        compute='_compute_visit_financials',
        currency_field='currency_id',
        store=True,
        help='Suma total de los pagos o cobros vinculados a esta visita.'
    )
    sale_amount_str = fields.Char(
        string='Monto Pedido (Texto)',
        compute='_compute_visit_financials',
        store=True,
    )
    payment_amount_str = fields.Char(
        string='Monto Cobranza (Texto)',
        compute='_compute_visit_financials',
        store=True,
    )
    has_sale = fields.Boolean(
        string='Hubo Venta',
        compute='_compute_visit_financials',
        store=True,
    )
    has_payment = fields.Boolean(
        string='Hubo Cobranza',
        compute='_compute_visit_financials',
        store=True,
    )

    @api.depends(
        'start_distance_meters',
        'start_latitude',
        'start_longitude',
        'latitude',
        'longitude',
        'partner_id.partner_latitude',
        'partner_id.partner_longitude',
        'partner_id.helpigo_geo_lat',
        'partner_id.helpigo_geo_lng'
    )
    def _compute_partner_distance(self):
        for rec in self:
            dist = None
            # 1. Si la app móvil ya registró y envió la distancia calculada (> 0)
            if rec.start_distance_meters and rec.start_distance_meters > 0:
                dist = rec.start_distance_meters
            else:
                # 2. Coordenadas de la visita (prioridad a inicio de visita, fallback a fin)
                v_lat = rec.start_latitude or rec.latitude
                v_lng = rec.start_longitude or rec.longitude
                
                # 3. Coordenadas configuradas en el cliente
                p = rec.partner_id
                p_lat = (p.helpigo_geo_lat if p.helpigo_geo_lat else None) or (p.partner_latitude if p.partner_latitude else None)
                p_lng = (p.helpigo_geo_lng if p.helpigo_geo_lng else None) or (p.partner_longitude if p.partner_longitude else None)

                if (v_lat and v_lng and p_lat and p_lng and
                    (abs(v_lat) > 0.0001 or abs(v_lng) > 0.0001) and
                    (abs(p_lat) > 0.0001 or abs(p_lng) > 0.0001)):
                    try:
                        R = 6371000.0  # Radio terrestre en metros
                        dlat = math.radians(p_lat - v_lat)
                        dlon = math.radians(p_lng - v_lng)
                        a = (math.sin(dlat / 2.0) ** 2 +
                             math.cos(math.radians(v_lat)) * math.cos(math.radians(p_lat)) *
                             math.sin(dlon / 2.0) ** 2)
                        c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
                        dist = round(R * c, 1)
                    except Exception:
                        dist = None

            if dist is not None:
                rec.distance_meters = dist
                if dist <= 200:
                    rec.is_at_partner = True
                    rec.distance_text = "En el cliente"
                elif dist < 1000:
                    rec.is_at_partner = False
                    rec.distance_text = f"A {int(round(dist))} m del cliente"
                else:
                    km = round(dist / 1000.0, 1)
                    rec.is_at_partner = False
                    rec.distance_text = f"A {km:g} km del cliente"
            else:
                rec.distance_meters = 0.0
                rec.is_at_partner = False
                rec.distance_text = False

    @api.depends(
        'sale_order_ids.amount_total',
        'sale_order_ids.state',
        'account_payment_ids.amount',
        'account_payment_ids.state',
        'currency_id'
    )
    def _compute_visit_financials(self):
        company_curr = self.env.company.currency_id
        for rec in self:
            curr = rec.currency_id or company_curr

            # Pedidos activos (no cancelados)
            valid_orders = rec.sale_order_ids.filtered(lambda o: o.state != 'cancel')
            total_sale = sum(valid_orders.mapped('amount_total')) if valid_orders else 0.0
            rec.total_sale_amount = total_sale
            rec.has_sale = total_sale > 0
            rec.sale_amount_str = _format_money(total_sale, curr)

            # Cobros activos (no cancelados)
            valid_payments = rec.account_payment_ids.filtered(lambda p: p.state != 'cancel')
            total_pay = sum(valid_payments.mapped('amount')) if valid_payments else 0.0
            rec.total_payment_amount = total_pay
            rec.has_payment = total_pay > 0
            rec.payment_amount_str = _format_money(total_pay, curr)

    def _compute_is_this_week(self):
        for rec in self:
            rec.is_this_week = False

    def _search_is_this_week(self, operator, value):
        from datetime import datetime, timedelta
        today = datetime.now()
        start = today - timedelta(days=today.weekday())
        start = start.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=7)
        if (operator == '=' and value) or (operator == '!=' and not value):
            return [('start_time', '>=', start), ('start_time', '<', end)]
        else:
            return ['|', ('start_time', '<', start), ('start_time', '>=', end)]

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals.get('name') == 'Nueva Visita':
                vals['name'] = self.env['ir.sequence'].next_by_code('helpigo.visit') or 'Visita'
            # Auto-llenar no_sale_reason_name desde el motivo si solo llega el ID
            if vals.get('no_sale_reason_id') and not vals.get('no_sale_reason_name'):
                reason = self.env['helpigo.no.sale.reason'].browse(vals['no_sale_reason_id'])
                if reason.exists():
                    vals['no_sale_reason_name'] = reason.name
        
        records = super().create(vals_list)
        
        for record in records:
            if record.app_visit_id:
                # Relacionar Pedidos subidos previamente
                orders = self.env['sale.order'].search([('helpigo_app_visit_id', '=', record.app_visit_id), ('helpigo_visit_id', '=', False)])
                if orders:
                    orders.write({
                        'helpigo_visit_id': record.id,
                        'helpigo_latitude': record.latitude,
                        'helpigo_longitude': record.longitude
                    })
                
                # Relacionar Cobros subidos previamente
                payments = self.env['account.payment'].search([('helpigo_app_visit_id', '=', record.app_visit_id), ('helpigo_visit_id', '=', False)])
                if payments:
                    payments.write({
                        'helpigo_visit_id': record.id,
                        'helpigo_latitude': record.latitude,
                        'helpigo_longitude': record.longitude
                    })
                
                # Relacionar Acomodos subidos previamente
                arrangements = self.env['helpigo.shelf.arrangement'].search([('app_visit_id', '=', record.app_visit_id), ('visit_id', '=', False)])
                if arrangements:
                    arrangements.write({'visit_id': record.id})
        return records

    def write(self, vals):
        for visit in self:
            # Bloquear la escritura si ya está completada
            if visit.state == 'completed' and not self.env.context.get('allow_completed_edit'):
                # Solo permitir si lo que se intenta es cambiar el estado explícitamente (ej. revertir a pendiente)
                if 'state' not in vals or vals.get('state') == 'completed':
                    raise UserError('No se puede editar una visita que ya está completada.')
        # Auto-llenar no_sale_reason_name si llega el ID pero no el nombre
        if vals.get('no_sale_reason_id') and not vals.get('no_sale_reason_name'):
            reason = self.env['helpigo.no.sale.reason'].browse(vals['no_sale_reason_id'])
            if reason.exists():
                vals['no_sale_reason_name'] = reason.name
        return super().write(vals)

    def unlink(self):
        for visit in self:
            if visit.state == 'completed' and not self.env.context.get('allow_completed_edit'):
                raise UserError('No se puede eliminar una visita que ya está completada.')
        return super().unlink()

    def _compute_shelf_arrangement_count(self):
        for visit in self:
            visit.shelf_arrangement_count = len(visit.shelf_arrangement_ids)

    def action_revert_to_in_progress(self):
        for visit in self:
            if visit.state == 'completed':
                visit.with_context(allow_completed_edit=True).state = 'in_progress'

    def action_complete_visit(self):
        """Marca la visita como completada desde Odoo (tras revertirla para corregir datos)."""
        for visit in self:
            if visit.state == 'in_progress':
                vals = {'state': 'completed'}
                # Asegurar que end_time esté definido
                if not visit.end_time:
                    vals['end_time'] = fields.Datetime.now()
                # Auto-llenar no_sale_reason_name si solo hay ID
                if visit.no_sale_reason_id and not visit.no_sale_reason_name:
                    vals['no_sale_reason_name'] = visit.no_sale_reason_id.name
                visit.with_context(allow_completed_edit=True).write(vals)

    def action_open_map(self):
        self.ensure_one()
        url = f"https://www.google.com/maps/search/?api=1&query={self.latitude},{self.longitude}"
        return {
            'type': 'ir.actions.act_url',
            'url': url,
            'target': 'new',
        }

    def action_view_shelf_arrangements(self):
        self.ensure_one()
        return {
            'name': 'Acomodos de Anaquel',
            'type': 'ir.actions.act_window',
            'res_model': 'helpigo.shelf.arrangement',
            'view_mode': 'tree,form',
            'domain': [('visit_id', '=', self.id)],
            'context': {'default_visit_id': self.id},
        }

# ==========================================
# 2. MODELOS DE ENCUESTAS (PREGUNTAS Y RESPUESTAS)
# ==========================================
class HelpigoVisitSurveyQuestion(models.Model):
    _name = 'helpigo.visit.survey.question'
    _description = 'Pregunta de Encuesta Helpigo'

    name = fields.Char('Pregunta', required=True)
    question_type = fields.Selection([
        ('text', 'Texto Libre'),
        ('single_choice', 'Opción Única'),
        ('multiple_choice', 'Opción Múltiple')
    ], string='Tipo de Pregunta', required=True, default='text')
    options = fields.Text('Opciones (Formato JSON)')
    is_required = fields.Boolean('Obligatoria', default=False)
    allow_photo = fields.Boolean('Permitir/Requerir Foto', default=False)
    allow_quantity = fields.Boolean('Permitir Cantidad por Opción', default=False)
    allow_extra_field = fields.Boolean('Permitir Campo Adicional', default=False)
    active = fields.Boolean('Activa', default=True)

class HelpigoVisitSurveyAnswer(models.Model):
    _name = 'helpigo.visit.survey.answer'
    _description = 'Respuesta de Encuesta Helpigo'

    visit_id = fields.Many2one('helpigo.visit', string='Visita', required=True, ondelete='cascade')
    question_id = fields.Many2one('helpigo.visit.survey.question', string='Pregunta', required=True)
    answer_text = fields.Text('Respuesta Cruda')
    extra_answer = fields.Text('Campo Adicional / Comentario')
    photo = fields.Image('Fotografía Principal', max_width=1024, max_height=1024)
    
    option_photos_json = fields.Text('Fotos Adicionales JSON')
    formatted_answer = fields.Html('Respuesta Detallada', compute='_compute_formatted_answer')
    short_answer = fields.Html('Respuesta Resumida', compute='_compute_short_answer')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            photo_data = vals.get('photo')
            if photo_data and isinstance(photo_data, str) and photo_data.startswith('{'):
                try:
                    photos = json.loads(photo_data)
                    if 'main' in photos:
                        vals['photo'] = photos.pop('main')
                    else:
                        vals['photo'] = False
                    
                    if photos:
                        vals['option_photos_json'] = json.dumps(photos)
                except Exception:
                    pass
        return super().create(vals_list)

    def write(self, vals):
        photo_data = vals.get('photo')
        if photo_data and isinstance(photo_data, str) and photo_data.startswith('{'):
            try:
                photos = json.loads(photo_data)
                if 'main' in photos:
                    vals['photo'] = photos.pop('main')
                else:
                    vals['photo'] = False
                
                if photos:
                    vals['option_photos_json'] = json.dumps(photos)
            except Exception:
                pass
        return super().write(vals)

    @api.depends('answer_text')
    def _compute_short_answer(self):
        """
        Calcula una versión ligera de la respuesta (solo texto) para mostrar en las listas,
        evitando la carga masiva de imágenes base64 que ralentizan el sistema.
        """
        for record in self:
            html = "<div style='font-family: Arial, sans-serif;'>"
            text_data = record.answer_text
            if text_data:
                if text_data.startswith('[') or text_data.startswith('{'):
                    try:
                        parsed_text = json.loads(text_data)
                        if isinstance(parsed_text, list):
                            html += "<ul style='margin-bottom: 0; padding-left: 20px;'>"
                            for item in parsed_text:
                                html += f"<li style='margin-bottom: 2px;'>{item}</li>"
                            html += "</ul>"
                        elif isinstance(parsed_text, dict):
                            if 'selecciones' in parsed_text:
                                html += "<ul style='margin-bottom: 0; padding-left: 20px;'>"
                                for item in parsed_text.get('selecciones', []):
                                    html += f"<li style='margin-bottom: 2px;'>{item}</li>"
                                html += "</ul>"
                            else:
                                html += "<ul style='margin-bottom: 0; padding-left: 20px;'>"
                                for k, v in parsed_text.items():
                                    html += f"<li style='margin-bottom: 2px;'><b>{k}:</b> {v}</li>"
                                html += "</ul>"
                    except Exception:
                        html += f"<p>{text_data}</p>"
                else:
                    html += f"<p>{text_data}</p>"
            html += "</div>"
            record.short_answer = html

    @api.depends('answer_text', 'option_photos_json', 'photo')
    def _compute_formatted_answer(self):
        for record in self:
            html = "<div style='font-family: Arial, sans-serif;'>"
            
            # 1. Formatear la lista de respuestas (Cantidades u Opciones)
            text_data = record.answer_text
            if text_data:
                if text_data.startswith('[') or text_data.startswith('{'):
                    try:
                        parsed_text = json.loads(text_data)
                        if isinstance(parsed_text, list):
                            html += "<ul style='margin-bottom: 10px; padding-left: 20px;'>"
                            for item in parsed_text:
                                html += f"<li style='margin-bottom: 4px;'>{item}</li>"
                            html += "</ul>"
                        elif isinstance(parsed_text, dict):
                                # NUEVA LÓGICA: Si viene desde la nueva estructura de Flutter
                                if 'selecciones' in parsed_text:
                                    html += "<ul style='margin-bottom: 10px; padding-left: 20px;'>"
                                    for item in parsed_text.get('selecciones', []):
                                        html += f"<li style='margin-bottom: 4px;'>{item}</li>"
                                    html += "</ul>"
                                    
                                    # Renderizar la galería de fotos por opción si existe
                                    fotos_opciones = parsed_text.get('fotos_opciones', {})
                                    if fotos_opciones:
                                        html += "<div style='display: flex; flex-wrap: wrap; gap: 15px; margin-top: 15px;'>"
                                        for opt_name, b64 in fotos_opciones.items():
                                            if b64:
                                                html += (
                                                    "<div style='border: 1px solid #e0e0e0; padding: 8px; border-radius: 8px; "
                                                    "background-color: #f9f9f9; text-align: center; width: max-content;'>"
                                                    f"<div style='font-size: 13px; font-weight: bold; margin-bottom: 8px; "
                                                    f"color: #333;'>{opt_name}</div>"
                                                    f"<img src='data:image/jpeg;base64,{b64}' "
                                                    "style='max-width: 200px; max-height: 200px; object-fit: contain; border-radius: 4px;'/>"
                                                    "</div>"
                                                )
                                        html += "</div>"
                                else:
                                    # ESTRUCTURA ANTIGUA
                                    html += "<ul style='margin-bottom: 10px; padding-left: 20px;'>"
                                    for k, v in parsed_text.items():
                                        html += f"<li style='margin-bottom: 4px;'><b>{k}:</b> {v}</li>"
                                    html += "</ul>"
                    except Exception:
                        html += f"<p>{text_data}</p>"
                else:
                    html += f"<p>{text_data}</p>"
            
            # 2. Formatear la galería por vía antigua (Retrocompatibilidad)
            if record.option_photos_json:
                try:
                    photos = json.loads(record.option_photos_json)
                    html += "<div style='display: flex; flex-wrap: wrap; gap: 15px; margin-top: 15px;'>"
                    for opt_name, b64 in photos.items():
                        if b64:
                            html += (
                                "<div style='border: 1px solid #e0e0e0; padding: 8px; border-radius: 8px; "
                                "background-color: #f9f9f9; text-align: center; width: max-content;'>"
                                f"<div style='font-size: 13px; font-weight: bold; margin-bottom: 8px; "
                                f"color: #333;'>{opt_name}</div>"
                                f"<img src='data:image/jpeg;base64,{b64}' "
                                "style='max-width: 200px; max-height: 200px; object-fit: contain; border-radius: 4px;'/>"
                                "</div>"
                            )
                    html += "</div>"
                except Exception:
                    pass
            
            html += "</div>"
            record.formatted_answer = html

# ==========================================
# 3. MODELO DE CONTEO DE INVENTARIO (RELEVAMIENTO)
# ==========================================
class HelpigoVisitInventoryCount(models.Model):
    _name = 'helpigo.visit.inventory.count'
    _description = 'Conteo de Inventario Helpigo'

    visit_id = fields.Many2one('helpigo.visit', string='Visita', required=True, ondelete='cascade')
    product_id = fields.Many2one('product.product', string='Producto', required=True)
    stock_count = fields.Float('Stock Contado', required=True)
    expiration_date = fields.Date('Fecha de Vencimiento')
    photo = fields.Image('Fotografía', max_width=1024, max_height=1024)

# ==========================================
# 4. MODELOS DE PRECIOS DE LA COMPETENCIA
# ==========================================
class HelpigoCompetitorBrand(models.Model):
    _name = 'helpigo.competitor.brand'
    _description = 'Marca de la Competencia'

    name = fields.Char('Nombre de la Marca', required=True)
    active = fields.Boolean('Activa', default=True)

class HelpigoVisitCompetitorPrice(models.Model):
    _name = 'helpigo.visit.competitor.price'
    _description = 'Precio de la Competencia en Visita'

    visit_id       = fields.Many2one('helpigo.visit', string='Visita', required=True, ondelete='cascade')
    product_id     = fields.Many2one('product.product', string='Producto de Referencia (Nuestro)', required=True)
    competitor_id  = fields.Many2one('helpigo.competitor.brand', string='Marca de Competencia', required=True)
    price          = fields.Float('Precio Encontrado', required=True)
    photo          = fields.Image('Fotografía', max_width=1024, max_height=1024)
    # Related fields para la vista de detalle del reporte de precios
    partner_id     = fields.Many2one('res.partner', string='Cliente',
                                     related='visit_id.partner_id', store=False, readonly=True)
    user_id        = fields.Many2one('res.users', string='Promotor',
                                     related='visit_id.user_id', store=False, readonly=True)
    visit_start_time = fields.Datetime('Fecha/Hora',
                                       related='visit_id.start_time', store=False, readonly=True)
    currency_id    = fields.Many2one('res.currency', string='Moneda',
                                     default=lambda self: self.env.company.currency_id, readonly=True)

# ==========================================
# 5. MODELO DE ACOMODO DE ANAQUELES
# ==========================================
class HelpigoShelfArrangement(models.Model):
    _name = 'helpigo.shelf.arrangement'
    _description = 'Acomodo de Anaquel Helpigo'

    visit_id = fields.Many2one('helpigo.visit', string='Visita', ondelete='cascade')
    app_visit_id = fields.Char('ID Visita App', index=True, copy=False)
    partner_id = fields.Many2one('res.partner', string='Cliente', required=True)
    user_id = fields.Many2one('res.users', string='Promotor', default=lambda self: self.env.user)
    start_time = fields.Datetime('Hora Inicio')
    end_time = fields.Datetime('Hora Fin')
    duration = fields.Integer('Duración (Segundos)')
    before_photo = fields.Image('Foto Antes', required=True, max_width=1024, max_height=1024)
    after_photo = fields.Image('Foto Después', required=True, max_width=1024, max_height=1024)
    latitude = fields.Float('Latitud', digits=(10, 7))
    longitude = fields.Float('Longitud', digits=(10, 7))
    visit_state = fields.Selection(related='visit_id.state', string='Estado de Visita', store=True)
    
    def write(self, vals):
        for record in self:
            if record.visit_state == 'completed' and not self.env.context.get('allow_completed_edit'):
                raise UserError('No se puede editar un acomodo de anaquel si la visita asociada está completada.')
        return super().write(vals)

    def unlink(self):
        for record in self:
            if record.visit_state == 'completed' and not self.env.context.get('allow_completed_edit'):
                raise UserError('No se puede eliminar un acomodo de anaquel si la visita asociada está completada.')
        return super().unlink()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('app_visit_id') and not vals.get('visit_id'):
                visit = self.env['helpigo.visit'].search([('app_visit_id', '=', vals['app_visit_id'])], limit=1)
                if visit:
                    vals['visit_id'] = visit.id
            
            if vals.get('visit_id'):
                visit = self.env['helpigo.visit'].browse(vals['visit_id'])
                if visit.state == 'completed' and not self.env.context.get('allow_completed_edit'):
                    raise UserError('No se puede agregar un acomodo a una visita que ya está completada.')
        return super().create(vals_list)

    @api.onchange('visit_id')
    def _onchange_visit_id(self):
        if self.visit_id:
            self.partner_id = self.visit_id.partner_id
            self.user_id = self.visit_id.user_id

# ==========================================
# 6. EXTENSIÓN A PEDIDOS Y COBROS
# ==========================================
class SaleOrder(models.Model):
    _inherit = 'sale.order'

    helpigo_visit_id = fields.Many2one('helpigo.visit', string='Visita (Helpigo)', copy=False)
    helpigo_app_visit_id = fields.Char('ID Visita App', index=True, copy=False)
    helpigo_latitude = fields.Float('Latitud (Visita)', digits=(10, 7), copy=False)
    helpigo_longitude = fields.Float('Longitud (Visita)', digits=(10, 7), copy=False)

    # Fecha y hora en que el pedido fue confirmado (state -> 'sale').
    # Se ACTUALIZA cada vez que se re-confirma (si cancelan y vuelven a confirmar,
    # quedará la fecha de la última confirmación vigente).
    helpigo_confirmed_at = fields.Datetime(
        string='Fecha de Confirmación',
        readonly=True,
        copy=False,
        help='Fecha y hora en que el pedido fue confirmado por última vez.',
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('helpigo_app_visit_id') and not vals.get('helpigo_visit_id'):
                visit = self.env['helpigo.visit'].search([('app_visit_id', '=', vals['helpigo_app_visit_id'])], limit=1)
                if visit:
                    vals['helpigo_visit_id'] = visit.id
                    vals.setdefault('helpigo_latitude', visit.latitude)
                    vals.setdefault('helpigo_longitude', visit.longitude)
            # Si se crea directamente en estado 'sale', registrar la confirmación
            if vals.get('state') == 'sale' and not vals.get('helpigo_confirmed_at'):
                vals['helpigo_confirmed_at'] = fields.Datetime.now()
        return super().create(vals_list)

    def action_confirm(self):
        """Sobrescribe la confirmación para registrar la fecha/hora."""
        result = super().action_confirm()
        # Registrar timestamp de confirmación (última vez, no la primera)
        confirmed = self.filtered(lambda o: o.state == 'sale')
        if confirmed:
            confirmed.write({'helpigo_confirmed_at': fields.Datetime.now()})
        return result

    @api.onchange('helpigo_visit_id')
    def _onchange_helpigo_visit_id(self):
        for order in self:
            if order.helpigo_visit_id:
                order.helpigo_latitude = order.helpigo_visit_id.latitude
                order.helpigo_longitude = order.helpigo_visit_id.longitude


# ==========================================
# 5b. EXTENSIÓN A FACTURAS (ACCOUNT.MOVE)
# ==========================================
class AccountMove(models.Model):
    _inherit = 'account.move'

    # Fecha y hora en que el saldo de la factura llegó a cero (payment_state = 'paid').
    # Se ACTUALIZA si la factura se revierte y se vuelve a pagar (última vez pagada).
    helpigo_paid_at = fields.Datetime(
        string='Fecha de Saldo Cero',
        readonly=True,
        copy=False,
        help='Fecha y hora en que el saldo de la factura llegó a cero por última vez.',
    )

    def write(self, vals):
        result = super().write(vals)
        # Detectar cuando payment_state cambia a 'paid' (saldo = 0)
        if 'payment_state' in vals or 'amount_residual' in vals:
            now = fields.Datetime.now()
            for move in self:
                if move.move_type in ('out_invoice', 'out_refund') and move.payment_state == 'paid':
                    if not move.helpigo_paid_at:
                        move.helpigo_paid_at = now
                    # Si ya tenía fecha pero volvió a pagarse (después de una reversión),
                    # actualizar a la fecha más reciente
                    # (descomenta la siguiente línea si prefieres actualizar siempre)
                    # else:
                    #     move.helpigo_paid_at = now
        return result


class AccountPayment(models.Model):
    _inherit = 'account.payment'

    helpigo_visit_id = fields.Many2one('helpigo.visit', string='Visita (Helpigo)', copy=False)
    helpigo_app_visit_id = fields.Char('ID Visita App', index=True, copy=False)
    helpigo_latitude = fields.Float('Latitud (Visita)', digits=(10, 7), copy=False)
    helpigo_longitude = fields.Float('Longitud (Visita)', digits=(10, 7), copy=False)
    
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('helpigo_app_visit_id') and not vals.get('helpigo_visit_id'):
                visit = self.env['helpigo.visit'].search([('app_visit_id', '=', vals['helpigo_app_visit_id'])], limit=1)
                if visit:
                    vals['helpigo_visit_id'] = visit.id
                    vals.setdefault('helpigo_latitude', visit.latitude)
                    vals.setdefault('helpigo_longitude', visit.longitude)
        return super().create(vals_list)

    @api.onchange('helpigo_visit_id')
    def _onchange_helpigo_visit_id(self):
        for payment in self:
            if payment.helpigo_visit_id:
                payment.helpigo_latitude = payment.helpigo_visit_id.latitude
                payment.helpigo_longitude = payment.helpigo_visit_id.longitude

# ==========================================
# 7. EXTENSIÓN A CLIENTES (RES.PARTNER)
# ==========================================
class ResPartner(models.Model):
    _inherit = 'res.partner'

    # Re-declarar con tracking para historial en chatter
    partner_latitude = fields.Float(
        string='Geo Latitud',
        digits=(10, 7),
        tracking=True,
    )
    partner_longitude = fields.Float(
        string='Geo Longitud',
        digits=(10, 7),
        tracking=True,
    )

    # ── Campos propios de Helpigo: FUENTE DE VERDAD para coordenadas ─────────
    # Odoo / web_map NUNCA toca estos campos automáticamente.
    # Son el respaldo permanente. Mientras tengan valor, partner_latitude y
    # partner_longitude se mantienen sincronizados con ellos, incluso si
    # web_map los resetea al cambiar la dirección del cliente.
    helpigo_geo_lat = fields.Float(
        string='Latitud GPS (Helpigo)',
        digits=(10, 7),
        tracking=True,
        help='Fuente de verdad para la latitud del cliente en Helpigo. '
             'Mientras este campo tenga valor, partner_latitude se restaura '
             'automáticamente si web_map lo resetea al cambiar la dirección.',
    )
    helpigo_geo_lng = fields.Float(
        string='Longitud GPS (Helpigo)',
        digits=(10, 7),
        tracking=True,
        help='Fuente de verdad para la longitud del cliente en Helpigo. '
             'Mientras este campo tenga valor, partner_longitude se restaura '
             'automáticamente si web_map lo resetea al cambiar la dirección.',
    )

    helpigo_promotor_ids = fields.Many2many(
        'res.users',
        relation='helpigo_partner_promotor_rel',
        column1='partner_id',
        column2='user_id',
        string='Promotores (Helpigo)',
        help='Promotores asignados a este cliente para la aplicación Helpigo.'
    )

    # ── Contador de visitas (para el botón inteligente) ──────────────────────
    helpigo_visit_count = fields.Integer(
        string='Visitas',
        compute='_compute_helpigo_visit_count',
    )

    def _compute_helpigo_visit_count(self):
        Visit = self.env['helpigo.visit']
        # Diccionario: partner_id -> conteo de visitas
        counts = {}
        if self.ids:
            grouped = Visit._read_group(
                [('partner_id', 'in', self.ids)],
                groupby=['partner_id'],
                aggregates=['__count'],
            )
            for partner, count in grouped:
                counts[partner.id] = count
        for rec in self:
            rec.helpigo_visit_count = counts.get(rec.id, 0)

    def action_view_visits(self):
        """Abre la lista de visitas filtradas por este cliente."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': f'Visitas — {self.name}',
            'res_model': 'helpigo.visit',
            'view_mode': 'kanban,tree,form',
            'domain': [('partner_id', '=', self.id)],
            'context': {'default_partner_id': self.id},
        }

    def action_clear_geolocation(self):
        """Borra TODA la geolocalización del cliente (campos nativos + respaldo Helpigo)."""
        for rec in self:
            # Escribir directamente con bypass del write() de sync, luego
            # invalidar para que no reintente restaurar desde el respaldo.
            rec.write({
                'partner_latitude': 0.0,
                'partner_longitude': 0.0,
                'helpigo_geo_lat': 0.0,
                'helpigo_geo_lng': 0.0,
            })
            # Registrar en el chatter del cliente
            rec.message_post(
                body='<b>Geolocalización limpiada:</b> se borraron las coordenadas GPS (nat y respaldo Helpigo).',
                message_type='comment',
                subtype_xmlid='mail.mt_note',
            )
        return True

    def geo_localize(self):
        """
        Solo geocodifica partners que no tienen coordenadas en ninguno
        de los dos sistemas (Helpigo ni native). Si hay backup en helpigo_geo_*,
        no hay nada que geocodificar.
        """
        sin_coords = self.filtered(
            lambda r: not r.helpigo_geo_lat and not r.helpigo_geo_lng
                      and not r.partner_latitude and not r.partner_longitude
        )
        if not sin_coords:
            return True
        return super(ResPartner, sin_coords).geo_localize()

    def write(self, vals):
        """
        Mantiene sincronizados helpigo_geo_lat/lng ↔ partner_latitude/longitude.

        Flujo:
        ① Si el usuario guarda coordenadas reales (non-zero) en partner_latitude
          (ej: desde el widget de mapa), se copian automáticamente a helpigo_geo_lat
          para crear / actualizar el respaldo.

        ② Si el usuario edita helpigo_geo_lat directamente (ej: desde un formulario
          o via RPC), se propagan a partner_latitude en el mismo write.

        ③ Después de super().write() —donde web_map puede haber reseteado
          partner_latitude a 0— se comparan los valores actuales en BD contra
          helpigo_geo_*. Si no coinciden, se restauran via SQL directo para
          saltar completamente la cadena ORM de web_map y evitar bucles.
        """
        # ① Sincronización partner_* → helpigo_geo_* (backup automático)
        new_lat = vals.get('partner_latitude')
        new_lng = vals.get('partner_longitude')
        if new_lat:   # valor real, no 0
            vals.setdefault('helpigo_geo_lat', new_lat)
        if new_lng:
            vals.setdefault('helpigo_geo_lng', new_lng)

        # ② Sincronización helpigo_geo_* → partner_* (aplica al guardar manualmente)
        if vals.get('helpigo_geo_lat'):
            vals['partner_latitude'] = vals['helpigo_geo_lat']
        if vals.get('helpigo_geo_lng'):
            vals['partner_longitude'] = vals['helpigo_geo_lng']

        result = super().write(vals)

        # ③ Restauración post-write: detectar si web_map reseteó los campos nativos
        # Invalidar caché para leer los valores reales que están ahora en BD.
        self.invalidate_recordset([
            'partner_latitude', 'partner_longitude',
            'helpigo_geo_lat', 'helpigo_geo_lng',
        ])

        restaurar = [
            (r.id, r.helpigo_geo_lat, r.helpigo_geo_lng)
            for r in self
            if (r.helpigo_geo_lat or r.helpigo_geo_lng)        # tiene respaldo
            and (
                r.partner_latitude != r.helpigo_geo_lat        # nativo difiere
                or r.partner_longitude != r.helpigo_geo_lng
            )
        ]

        if restaurar:
            for rec_id, lat, lng in restaurar:
                self.env.cr.execute(
                    "UPDATE res_partner "
                    "SET partner_latitude = %s, partner_longitude = %s "
                    "WHERE id = %s",
                    (lat, lng, rec_id),
                )
            self.invalidate_recordset(['partner_latitude', 'partner_longitude'])

        return result


# ==========================================
# 8. EXTENSIÓN A PRODUCTO (PRODUCT.TEMPLATE)
# ==========================================
class ProductTemplateHelpigo(models.Model):
    """Extiende product.template para agregar el campo Unidades x Empaque.
    
    Este campo indica cuántas piezas individuales (unidades de detalle)
    trae un empaque/bulto del producto. Es utilizado por la app Helpigo
    para calcular el PVP por pieza en el simulador de ventas.
    
    Ejemplo: si un bulto de Mayonesa trae 12 unidades, x_unidades_x_empaque = 12.
    """
    _inherit = 'product.template'

    x_unidades_x_empaque = fields.Integer(
        string='Unidades x Empaque',
        default=1,
        help='Cantidad de piezas individuales que contiene un empaque/bulto de este producto. '
             'Usado por la app Helpigo para el simulador de ventas (PVP por pieza vs. precio de competencia).',
    )


class ProductProductHelpigo(models.Model):
    """Proxy en product.product para exponer x_unidades_x_empaque vía RPC."""
    _inherit = 'product.product'

    x_unidades_x_empaque = fields.Integer(
        related='product_tmpl_id.x_unidades_x_empaque',
        string='Unidades x Empaque',
        readonly=False,
        store=True,
    )