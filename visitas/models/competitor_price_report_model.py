from odoo import models, fields, tools
from odoo.exceptions import UserError


class HelpigoCompetitorPriceWeekly(models.Model):
    """
    Vista SQL semanal de precios de competencia.
    Regla Odoo 18: en Kanban de _auto=False NO declarar Many2one.
    Se usa product_name (Char) para el Kanban; product_id para Lista/búsqueda.
    """
    _name        = 'helpigo.competitor.price.weekly'
    _description = 'Reporte Semanal de Precios de Competencia'
    _auto        = False
    _rec_name    = 'product_name'
    _order       = 'start_time desc, product_name'

    # Many2one — solo para lista/búsqueda, NO en kanban
    product_id      = fields.Many2one('product.product', string='Producto', readonly=True)
    product_int_id  = fields.Integer('ID Producto (Kanban)', readonly=True, store=True)
    # Char — para Kanban (nombre limpio sin jsonb)
    product_name    = fields.Char('Producto', readonly=True, store=True)

    start_time      = fields.Datetime('Semana (Lunes)', readonly=True, store=True)
    min_price       = fields.Float('Precio Mínimo',    readonly=True, store=True)
    max_price       = fields.Float('Precio Máximo',    readonly=True, store=True)

    is_this_week = fields.Boolean(
        string='Es de esta semana',
        compute='_compute_is_this_week',
        search='_search_is_this_week'
    )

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
    avg_price       = fields.Float('Precio Promedio',  readonly=True, store=True)
    our_price       = fields.Float('Nuestro Precio',   readonly=True, store=True)
    price_count     = fields.Integer('Muestras',       readonly=True, store=True)
    # Diferencia porcentual: positivo = estamos más caro, negativo = más barato
    price_diff_pct  = fields.Float('% vs Promedio',    readonly=True, store=True)
    # Precio por pieza individual (list_price / x_unidades_x_empaque)
    our_price_unit  = fields.Float('Nuestro PVP/Und',  readonly=True, store=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW %s AS (
                SELECT
                    (ROW_NUMBER() OVER (
                        ORDER BY DATE_TRUNC('week', v.start_time) DESC,
                                 cp.product_id
                    ))::integer                          AS id,
                    cp.product_id                        AS product_id,
                    cp.product_id                        AS product_int_id,
                    -- Extraer nombre limpio del campo JSONB de Odoo 18
                    CASE
                        WHEN pt.name::text LIKE '{%%'
                        THEN COALESCE(
                            pt.name::jsonb->>'es_ES',
                            pt.name::jsonb->>'en_US',
                            (SELECT v2 FROM jsonb_each_text(pt.name::jsonb) AS j(k,v2) LIMIT 1)
                        )
                        ELSE pt.name::text
                    END                                  AS product_name,
                    DATE_TRUNC('week', v.start_time)     AS start_time,
                    MIN(cp.price)                        AS min_price,
                    MAX(cp.price)                        AS max_price,
                    AVG(cp.price)                        AS avg_price,
                    COUNT(cp.id)::integer                AS price_count,
                    COALESCE(pt.list_price, 0.0)         AS our_price,
                    -- Precio por pieza: list_price / unidades_x_empaque (mín. 1)
                    CASE
                        WHEN COALESCE(pt.x_unidades_x_empaque, 0) <= 1
                        THEN COALESCE(pt.list_price, 0.0)
                        ELSE ROUND(
                            (pt.list_price / pt.x_unidades_x_empaque)::numeric, 4
                        )::float
                    END                                  AS our_price_unit,
                    -- %% diferencia: (nuestro_PVP_unidad - promedio_competencia) / promedio * 100
                    CASE
                        WHEN AVG(cp.price) = 0 THEN 0.0
                        ELSE ROUND(
                            ((
                                CASE WHEN COALESCE(pt.x_unidades_x_empaque, 0) <= 1
                                     THEN pt.list_price
                                     ELSE pt.list_price / pt.x_unidades_x_empaque
                                END
                                - AVG(cp.price)
                            ) / AVG(cp.price) * 100)::numeric, 1
                        )::float
                    END                                  AS price_diff_pct
                FROM helpigo_visit_competitor_price cp
                JOIN helpigo_visit v     ON v.id  = cp.visit_id
                JOIN product_product pp  ON pp.id = cp.product_id
                JOIN product_template pt ON pt.id = pp.product_tmpl_id
                WHERE v.state = 'completed'
                GROUP BY
                    cp.product_id,
                    pt.name,
                    DATE_TRUNC('week', v.start_time),
                    pt.list_price,
                    pt.x_unidades_x_empaque
            )
        """ % self._table)

    def action_open_details(self):
        """Abre la lista de precios individuales para este producto/semana."""
        self.ensure_one()
        from datetime import timedelta
        week_start = self.start_time
        week_end   = week_start + timedelta(days=7) if week_start else False
        product = self.product_id
        if not product and self.product_int_id:
            product = self.env['product.product'].browse(self.product_int_id)
        product_id_val = product.id if product else self.product_int_id

        domain = [('product_id', '=', product_id_val)]
        if week_start and week_end:
            domain += [
                ('visit_id.start_time', '>=', fields.Datetime.to_string(week_start)),
                ('visit_id.start_time', '<',  fields.Datetime.to_string(week_end)),
            ]

        view_id = self.env.ref('visitas.view_helpigo_visit_competitor_price_detail_list').id
        form_id = self.env.ref('visitas.view_helpigo_visit_competitor_price_detail_form').id
        return {
            'type'      : 'ir.actions.act_window',
            'name'      : f'Muestras de Competencia: {self.product_name}',
            'res_model' : 'helpigo.visit.competitor.price',
            'view_mode' : 'tree,form',
            'domain'    : domain,
            'context'   : {
                'create': False,
                'edit': False,
                'delete': False,
                'dialog_size': 'extra-large',
            },
            'views'     : [(view_id, 'tree'), (form_id, 'form')],
            'target'    : 'new',
        }

    def action_open_pricelists(self):
        """Abre la comparativa de todas las listas de precios vs el precio promedio de competencia."""
        self.ensure_one()
        product = self.product_id
        if not product and self.product_int_id:
            product = self.env['product.product'].browse(self.product_int_id)
        if not product or not product.exists():
            raise UserError("No se pudo identificar el producto seleccionado.")

        pricelists = self.env['product.pricelist'].search([
            ('active', '=', True),
            '|', ('company_id', '=', False), ('company_id', 'in', self.env.companies.ids)
        ], order='sequence, id')
        if not pricelists:
            pricelists = self.env['product.pricelist'].search([('active', '=', True)], order='sequence, id')

        unidades = product.x_unidades_x_empaque or 1
        avg_comp = self.avg_price or 0.0
        taxes = product.taxes_id
        company_curr = self.env.company.currency_id

        if taxes:
            res_base = taxes.compute_all(product.list_price, currency=company_curr, quantity=1.0, product=product)
            base_sin_iva = res_base.get('total_excluded', product.list_price)
            base_con_iva = res_base.get('total_included', product.list_price)
        else:
            base_sin_iva = product.list_price
            base_con_iva = product.list_price

        lines_vals = []
        for pl in pricelists:
            price_bulto = False
            try:
                price_bulto = pl._get_product_price(product, 1.0)
            except Exception:
                pass

            if price_bulto is False or price_bulto is None:
                try:
                    price_bulto = product.with_context(pricelist=pl.id, quantity=1.0).price
                except Exception:
                    price_bulto = product.list_price

            price_bulto = price_bulto or 0.0
            price_unit = round(price_bulto / unidades, 4) if unidades > 1 else price_bulto
            curr = pl.currency_id or company_curr

            if taxes:
                res_bulto = taxes.compute_all(price_bulto, currency=curr, quantity=1.0, product=product)
                price_bulto_sin_iva = res_bulto.get('total_excluded', price_bulto)
                price_bulto_con_iva = res_bulto.get('total_included', price_bulto)

                res_unit = taxes.compute_all(price_unit, currency=curr, quantity=1.0, product=product)
                price_unit_sin_iva = res_unit.get('total_excluded', price_unit)
                price_unit_con_iva = res_unit.get('total_included', price_unit)
            else:
                price_bulto_sin_iva = price_bulto
                price_bulto_con_iva = price_bulto
                price_unit_sin_iva = price_unit
                price_unit_con_iva = price_unit

            if avg_comp > 0:
                diff_amount = round(price_unit_con_iva - avg_comp, 2)
                diff_pct = round(((price_unit_con_iva - avg_comp) / avg_comp) * 100, 1)
                diff_pct_str = f"+{diff_pct}%" if diff_pct > 0 else f"{diff_pct}%"
            else:
                diff_amount = 0.0
                diff_pct = 0.0
                diff_pct_str = "N/D"

            lines_vals.append((0, 0, {
                'pricelist_id': pl.id,
                'price_bulto_sin_iva': price_bulto_sin_iva,
                'price_bulto_con_iva': price_bulto_con_iva,
                'price_unit_sin_iva': price_unit_sin_iva,
                'price_unit_con_iva': price_unit_con_iva,
                'diff_amount': diff_amount,
                'diff_pct': diff_pct,
                'diff_pct_str': diff_pct_str,
            }))

        wizard = self.env['helpigo.competitor.pricelist.wizard'].create({
            'product_id': product.id,
            'product_name': self.product_name or product.display_name,
            'product_list_price_sin_iva': base_sin_iva,
            'product_list_price_con_iva': base_con_iva,
            'start_time': self.start_time,
            'min_price': self.min_price,
            'avg_price': self.avg_price,
            'max_price': self.max_price,
            'line_ids': lines_vals,
        })

        view_id = self.env.ref('visitas.view_helpigo_competitor_pricelist_wizard_form').id
        return {
            'type': 'ir.actions.act_window',
            'name': f'Tarifas vs Competencia: {product.display_name}',
            'res_model': 'helpigo.competitor.pricelist.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'views': [(view_id, 'form')],
            'target': 'new',
            'context': {'create': False, 'edit': False, 'delete': False},
        }


# =====================================================================
# WIZARD: COMPARATIVA DE LISTAS DE PRECIOS VS COMPETENCIA
# =====================================================================
class HelpigoCompetitorPricelistWizard(models.TransientModel):
    _name = 'helpigo.competitor.pricelist.wizard'
    _description = 'Comparativa de Listas de Precios vs Competencia'

    product_id = fields.Many2one('product.product', string='Producto', required=True, readonly=True)
    product_name = fields.Char('Producto', readonly=True)
    product_image = fields.Image('Foto', related='product_id.image_128', readonly=True)
    product_list_price_sin_iva = fields.Float('Base Sin IVA', readonly=True)
    product_list_price_con_iva = fields.Float('Base Con IVA', readonly=True)
    x_unidades_x_empaque = fields.Integer('Unidades x Empaque', related='product_id.x_unidades_x_empaque', readonly=True)
    currency_id = fields.Many2one('res.currency', string='Moneda', default=lambda self: self.env.company.currency_id, readonly=True)

    taxes_id = fields.Many2many('account.tax', string='Impuestos', related='product_id.taxes_id', readonly=True)
    tax_names = fields.Char('Impuesto', compute='_compute_tax_names', readonly=True)

    start_time = fields.Datetime('Semana', readonly=True)
    min_price = fields.Float('Mínimo Competencia (Anaquel)', readonly=True)
    avg_price = fields.Float('Promedio Competencia (Anaquel)', readonly=True)
    max_price = fields.Float('Máximo Competencia (Anaquel)', readonly=True)

    line_ids = fields.One2many(
        'helpigo.competitor.pricelist.wizard.line',
        'wizard_id',
        string='Listas de Precios',
        readonly=True
    )

    def _compute_tax_names(self):
        for rec in self:
            if rec.taxes_id:
                rec.tax_names = ", ".join(rec.taxes_id.mapped('name'))
            else:
                rec.tax_names = "Exento / Sin Impuesto"


class HelpigoCompetitorPricelistWizardLine(models.TransientModel):
    _name = 'helpigo.competitor.pricelist.wizard.line'
    _description = 'Línea de Comparativa de Lista de Precios'
    _order = 'pricelist_sequence, price_unit_con_iva asc'

    wizard_id = fields.Many2one('helpigo.competitor.pricelist.wizard', ondelete='cascade')
    pricelist_id = fields.Many2one('product.pricelist', string='Lista de Precios', required=True, readonly=True)
    pricelist_sequence = fields.Integer(related='pricelist_id.sequence', store=False)
    currency_id = fields.Many2one('res.currency', string='Moneda', related='pricelist_id.currency_id', readonly=True)

    price_bulto_sin_iva = fields.Float('Bulto (Sin IVA)', digits='Product Price', readonly=True)
    price_bulto_con_iva = fields.Float('Bulto (Con IVA)', digits='Product Price', readonly=True)

    price_unit_sin_iva = fields.Float('PVP/Und (Sin IVA)', digits='Product Price', readonly=True)
    price_unit_con_iva = fields.Float('PVP/Und (Con IVA)', digits='Product Price', readonly=True)

    diff_amount = fields.Float('Diferencia ($)', digits='Product Price', readonly=True)
    diff_pct = fields.Float('Dif % Numérico', readonly=True)
    diff_pct_str = fields.Char('% vs Promedio', readonly=True)

    def action_open_pricelist_rules(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': f'Tarifa: {self.pricelist_id.name}',
            'res_model': 'product.pricelist',
            'res_id': self.pricelist_id.id,
            'view_mode': 'form',
            'target': 'current',
        }



