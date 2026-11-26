# -*- coding: utf-8 -*-
{
    "name": "Helpigo",
    "version": "17.0.1.0.0",
    "category": "Sales/CRM",
    "author": "Help-Des, C.A.",
    "summary": "Modulo receptor de visitas de la aplicacion movil Helpigo.. ",
    "description": """
        Permite registrar la ejecucion en el punto de venta:
        - Geolocalizacion y tiempos de visita.
        - Cuestionarios dinamicos (texto, opciones, fotografias).
        - Relevamiento de inventarios y vencimientos.
        - Auditoria de precios de la competencia.
        - Acomodo de anaqueles (Antes y Despues).
        - Plan de rutas semanal por vendedor / promotor. HD
    """,
    "depends": ["base", "sale", "account", "product", "contacts", "web_map", "mail"],
    "application": True,
    "data": [
        "security/ir.model.access.csv",
        "data/ir_sequence_data.xml",
        "views/visit_views.xml",
        "views/no_sale_reason_views.xml",
        "views/visit_plan_views.xml",
        "views/competitor_price_report_views.xml",
        "views/res_partner_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "visitas/static/src/css/helpigo_visitas.css",
            "visitas/static/src/js/week_navigator.js",
            "visitas/static/src/xml/week_navigator.xml",
        ],
    },
    "installable": True,
    "application": True,
    "license": "LGPL-3",
}
