# -*- coding: utf-8 -*-
"""
Script de migracion de coordenadas GPS para Helpigo.
Copiar y pegar en la consola de Odoo:

    ./odoo-bin shell -d <nombre_base_de_datos> -c /ruta/odoo.conf

Luego ejecutar:

    exec(open('/ruta/a/este/script.py').read())

O simplemente pegar el contenido directamente en la consola interactiva.
"""

# Contar cuantos partners tienen coords nativas pero NO tienen coords Helpigo
env.cr.execute("""
    SELECT COUNT(*) FROM res_partner
    WHERE (partner_latitude <> 0.0 OR partner_longitude <> 0.0)
      AND COALESCE(helpigo_geo_lat, 0.0) = 0.0
      AND COALESCE(helpigo_geo_lng, 0.0) = 0.0
""")
total = env.cr.fetchone()[0]
print(f"\n>>> {total} cliente(s) necesitan migrar sus coordenadas GPS.\n")

if total > 0:
    # Ejecutar la migracion
    env.cr.execute("""
        UPDATE res_partner
        SET
            helpigo_geo_lat = partner_latitude,
            helpigo_geo_lng = partner_longitude
        WHERE
            (partner_latitude <> 0.0 OR partner_longitude <> 0.0)
            AND COALESCE(helpigo_geo_lat, 0.0) = 0.0
            AND COALESCE(helpigo_geo_lng, 0.0) = 0.0
    """)
    migrados = env.cr.rowcount
    env.cr.execute("COMMIT")
    print(f">>> Migracion completada: {migrados} cliente(s) actualizados.")
    print(">>> helpigo_geo_lat y helpigo_geo_lng ahora tienen las coordenadas.")
else:
    print(">>> No hay registros que migrar. Todo esta al dia.")
