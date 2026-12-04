# Exploración de la fase F0

Scripts que respaldan las decisiones D-003, D-005 y D-006 con precios reales del mercado diario de OMIE (zona española, periodos de 15 minutos desde el 1 de octubre de 2025). Son exploración: no forman parte del sistema. El código del proyecto, con sus tests y su control de calidad, empieza en la fase F1.

Fuente de los datos: OMIE, ficheros públicos `marginalpdbc` (precio marginal del mercado diario). Los datos no se suben al repositorio.

| Script | Para qué | Resultado guardado |
|---|---|---|
| `download_omie.py` | Descarga los ficheros diarios de un rango de fechas; prueba versiones .1 a .5 porque OMIE republica algunos días (E-003) | |
| `c02_analysis.py` | Movimiento del precio dentro de la hora y euros con el futuro conocido decidiendo por cuartos o por horas (D-003) | `c02_results.txt` |
| `c09_example.py` | Error de previsión frente a euros para tres previsiones ingenuas (D-005) | `c09_results.txt` |
| `assumptions_example.py` | Efecto del coste de desgaste y de un impuesto del 7 % sobre los euros; comprobación de D-003 con desgaste (D-006) | `assumptions_results.txt` |

Batería de ejemplo en todos los cálculos: 1 MW, 2 MWh, 88 % de eficiencia de ida y vuelta, estado de carga del 50 % al inicio y al final de cada día. La batería de referencia se decide en el paso 0.3.

## Cómo reproducirlo

Con Python 3.12 o posterior, `numpy`, `pandas` y `scipy`:

```
python download_omie.py /tmp/omie 2025-10-01 2026-12-04
python c02_analysis.py /tmp/omie
python c09_example.py /tmp/omie
python assumptions_example.py /tmp/omie
```

La descarga tarda unos 10 minutos (una petición cada medio segundo). Comprobado el 4 de diciembre de 2026: una descarga desde cero reproduce los tres ficheros de resultados.
