# Registro de errores

Cada error con su síntoma, causa, solución y cómo evitarlo. Los errores relacionados con dinero también van aquí.

| Nº | Error | Estado |
|---|---|---|
| [E-001](#e-001-open-meteo-responde-429-desde-la-máquina-en-la-nube) | Open-Meteo responde 429 desde la máquina en la nube | Abierto |
| [E-002](#e-002-esios-devuelve-403-de-imperva-sin-token) | ESIOS devuelve 403 de Imperva sin token | Abierto |
| [E-003](#e-003-algunos-ficheros-diarios-de-omie-solo-existen-en-versión-2-o-3) | Algunos ficheros diarios de OMIE solo existen en versión .2 o .3 | Resuelto en la exploración; la ingesta de F2 lo aplica |

## E-001. Open-Meteo responde 429 desde la máquina en la nube

- Fecha: 3 de diciembre de 2026 (23:07 UTC).
- Síntoma: `api.open-meteo.com` devuelve `429 Too Many Requests`, "Daily API request limit exceeded", con `X-RateLimit-Limit: 10000` y ventana de 86.400 s.
- Causa: el límite gratuito de Open-Meteo es por IP, y la IP de salida de la máquina en la nube es compartida con otros usuarios, que agotan el cupo. `archive-api` e `historical-forecast-api` sí respondieron.
- Solución: pendiente. Se estudia en la auditoría de datos (0.2) y en C-03 y C-15 (dónde corre el flujo diario).
- Cómo evitarlo: no depender de `api.open-meteo.com` desde IPs compartidas sin reintentos y sin plan alternativo.

## E-002. ESIOS devuelve 403 de Imperva sin token

- Fecha: 3 de diciembre de 2026 (23:07 UTC).
- Síntoma: `https://api.esios.ree.es/` responde 200, pero `/indicators/600` responde 403 con la página de Imperva (Incapsula), la protección anti bots de REE.
- Causa: por confirmar. Puede ser la falta de token o un bloqueo a IPs de centros de datos. No se ha intentado esquivar la protección.
- Actualización 4 dic. 2026 (15:20 UTC): REData (`apidatos.ree.es`), que no necesita token y respondía bien la víspera, también devolvió la página de Imperva a una consulta de demanda prevista para el día siguiente, después de unas pocas consultas espaciadas. Apunta a que la protección de REE vigila las IPs de la nube, no solo la falta de token.
- Solución: pendiente. Repetir la prueba cuando `ESIOS_API_TOKEN` esté en el entorno; en 0.2 medir si el bloqueo es permanente o por ráfagas, y si afecta a GitHub Actions.

## E-003. Algunos ficheros diarios de OMIE solo existen en versión .2 o .3

- Fecha: 3 de diciembre de 2026.
- Síntoma: `marginalpdbc_20251030.1` y `marginalpdbc_20251127.1` devuelven "Página no encontrada".
- Causa: OMIE republica algunos días con un número de versión mayor y la versión .1 deja de estar disponible (30 oct. 2025 existe como .3; 27 nov. 2025 como .2).
- Solución: en la descarga exploratoria se probaron las versiones siguientes. La ingesta de F2 debe buscar la versión más alta disponible y guardar cuál usó.
