# -*- coding: utf-8 -*-
"""
Migracion 18.0.2.2.0 - Poblar campos helpigo_geo_lat / helpigo_geo_lng
-----------------------------------------------------------------------
Se ejecuta automaticamente al hacer: ./odoo-bin -u visitas

Copia los valores existentes de partner_latitude / partner_longitude
hacia los nuevos campos helpigo_geo_lat / helpigo_geo_lng en todos los
clientes (res.partner) que ya tenian coordenadas GPS guardadas.

Esto garantiza que la proteccion anti-reset de web_map funcione de
inmediato para los registros ya existentes, sin necesidad de que el
usuario edite y guarde cada cliente manualmente.
"""
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """
    Copia coordenadas nativas -> campos Helpigo para registros existentes.

    Solo afecta registros donde:
    - partner_latitude o partner_longitude son distintos de 0  (tienen coords)
    - helpigo_geo_lat Y helpigo_geo_lng son 0                  (campos nuevos vacios)
    """
    cr.execute("""
        UPDATE res_partner
        SET
            helpigo_geo_lat = partner_latitude,
            helpigo_geo_lng = partner_longitude
        WHERE
            (partner_latitude <> 0.0 OR partner_longitude <> 0.0)
            AND helpigo_geo_lat = 0.0
            AND helpigo_geo_lng = 0.0
    """)

    count = cr.rowcount
    _logger.info(
        "Migracion helpigo visitas 18.0.2.2.0: "
        "%d cliente(s) con coordenadas GPS migrados a helpigo_geo_lat/lng.",
        count,
    )
