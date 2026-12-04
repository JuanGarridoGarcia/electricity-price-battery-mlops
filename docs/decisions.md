# Registro de decisiones

Cada decisión con su fecha, lo decidido, las alternativas y el porqué. Las decisiones abiertas (C-xx) están en el documento 07 del paquete de contexto; al decidirse pasan aquí como D-xxx.

| Nº | Decisión | Paso |
|---|---|---|
| [D-001](#d-001-nombre-del-repositorio-c-01) | Nombre del repositorio (C-01) | Antes de F0 |
| [D-002](#d-002-licencia-y-gitignore-al-crear-el-repo) | Licencia y .gitignore al crear el repo | Antes de F0 |
| [D-003](#d-003-granularidad-prever-y-decidir-los-96-cuartos-de-hora-c-02) | Granularidad: prever y decidir los 96 cuartos de hora (C-02) | 0.1 |
| [D-004](#d-004-hora-de-decisión-1000-de-madrid-con-previsión-en-la-sombra-a-las-1130-c-05) | Hora de decisión: 10:00 de Madrid, con previsión en la sombra a las 11:30 (C-05) | 0.1 |
| [D-005](#d-005-métrica-principal-mandan-los-euros-c-09) | Métrica principal: mandan los euros (C-09) | 0.1 |
| [D-006](#d-006-supuestos-económicos-mercado-y-desgaste-más-un-escenario-con-el-impuesto-del-7-) | Supuestos económicos: mercado y desgaste, más un escenario con el impuesto del 7 % | 0.1 |

## D-001. Nombre del repositorio (C-01)

- Fecha: 3 de diciembre de 2026.
- Decisión: `electricity-price-battery-mlops`, público.
- Alternativas: `electricity-price-battery`, `spain-power-forecast-to-decision`, `epf-battery-mlops`.
- Por qué: hace serie con `credit-risk-mlops` y un reclutador lo entiende sin siglas. Se acepta que es largo.

## D-002. Licencia y .gitignore al crear el repo

- Fecha: 4 de diciembre de 2026.
- Decisión: licencia MIT marcada al crear el repo; sin .gitignore de plantilla (se escribe a medida en F1 y se revisa en el PR).
- Alternativas: Apache 2.0; sin licencia (nadie puede reutilizar el código legalmente).
- Por qué: MIT es la estándar en portafolios, y el primer commit con la licencia crea la rama `main`, necesaria para abrir el primer PR sin subir nada directamente a `main`. La licencia cubre solo el código; los datos de las fuentes tienen sus propias condiciones.

## D-003. Granularidad: prever y decidir los 96 cuartos de hora (C-02)

- Fecha: 4 de diciembre de 2026.
- Decisión: el sistema prevé los 96 precios cuartohorarios del mercado diario de D+1 (92 o 100 en los cambios de hora) y la batería decide por cuartos de hora. La liquidación en euros se hace siempre con los precios reales de 15 minutos.
- Alternativas: B, por horas (24 precios y plan horario); C, mixto (modelo horario más un perfil dentro de la hora); D, esperar a la auditoría de datos (0.2).
- Por qué: es el mercado actual desde el 1 oct. 2025. Con precios reales de OMIE (430 días, 1 oct. 2025 a 4 dic. 2026) y una batería de ejemplo de 1 MW, 2 MWh y 88 % de eficiencia con el futuro conocido, decidir por cuartos gana un 5,3 % más que por horas (103.967 € frente a 98.725 €); el plan mixto recupera solo el 46 % de esa diferencia. Dentro de una misma hora, la diferencia mediana entre el cuarto más caro y el más barato es de 7,5 €/MWh, y en el 6 % de las horas supera 50 €/MWh (rampas de la solar).
- Consecuencias: solo hay unos 14 meses de historia cuartohoraria. Si la historia horaria anterior se usa para entrenar (cada hora repetida en sus cuatro cuartos, con una marca de época) se decide en C-04 (ventana de historia), midiéndolo en el backtest. El plan horario (B) se usará como estrategia de referencia en F4 para medir en euros el valor de decidir por cuartos con previsiones reales.
- Evidencia: [analysis/f0/](../analysis/f0/) (`c02_analysis.py` y `c02_results.txt`).

## D-004. Hora de decisión: 10:00 de Madrid, con previsión en la sombra a las 11:30 (C-05)

- Fecha: 4 de diciembre de 2026.
- Decisión: el plan oficial de D+1 se calcula a las 10:00 (hora peninsular, Europe/Madrid) del día D, solo con datos publicados antes de esa hora. La hora es una constante del código que usan igual el backtest y el flujo en vivo, con un test anti fuga. Desde que el flujo funcione en vivo, se calcula además una previsión y un plan "en la sombra" a las 11:30, que se guardan sin usarse.
- Alternativas: 11:00; 11:30; fijarla después de la auditoría de datos (0.2).
- Por qué: la subasta cierra a las 12:00 y dos horas de margen permiten reintentar si una fuente falla o la ejecución programada se retrasa; un día sin plan cuesta más que hora y media de información fresca. La previsión de demanda de D+1 de REE debe publicarse como tarde dos horas antes del cierre (Reglamento (UE) 543/2013, art. 6).
- Revisión prevista (idea de Juan): (1) en 0.2, comprobar qué datos cambian entre las 10:00 y las 11:30; si una previsión importante de REE sale entre las 10:00 y las 11:00, se revisa la hora una sola vez antes de F2; (2) si existe historia de versiones de los datos, comparar en el backtest las dos horas; (3) en vivo, comparar euros pareados por día del plan de las 10:00 y el de la sombra. Si las 11:30 ganan por encima del ruido, se pasa a un esquema de dos pasos: 10:00 como respaldo y 11:30 como plan oficial, con registro de qué plan se usó cada día.
- Cuidado: los horarios de GitHub Actions van en UTC (10:00 de Madrid son las 09:00 UTC en invierno y las 08:00 UTC en verano).

## D-005. Métrica principal: mandan los euros (C-09)

- Fecha: 4 de diciembre de 2026.
- Decisión: para elegir modelo de previsión y estrategia de la batería mandan los euros por día y la tasa de captura (euros obtenidos / euros con el futuro conocido). El error de previsión (MAE, rMAE, pérdida pinball) y la calidad de la incertidumbre (cobertura de intervalos, calibración) se miden y se publican siempre, y son requisitos: una novedad no entra si los empeora más allá de un umbral que se fija en el paso 4.5. Las comparaciones de euros son pareadas por día, sobre los mismos días, con intervalo de confianza por bootstrap. La regla queda escrita como código.
- Alternativas: B, manda el error de previsión; C, dos reglas separadas (previsión por error, estrategia por euros).
- Por qué: con precios reales de OMIE (399 días desde oct. 2025) y la batería de ejemplo, la previsión ingenua con menor error ("ayer", MAE 22,6 €/MWh) ganó 205,6 €/día, y otra con más error ("media de 7 días", MAE 25,9 €/MWh) ganó 219,1 €/día; la diferencia, 13,5 €/día, tiene un intervalo del 95 % de [10,4; 17,0]. Además, "ayer" se equivoca 10 €/MWh menos que "semana pasada" y gana lo mismo. Es lo que el proyecto quiere demostrar: menos error no siempre es más dinero.
- Consecuencias: los euros son ruidosos (la diferencia diaria entre dos previsiones varía unos 35 €), así que los periodos de prueba deben ser largos (C-12). La previsión "media de 7 días" se añade como línea base de euros: ya captura el 91 % del máximo.
- Evidencia: [analysis/f0/](../analysis/f0/) (`c09_example.py` y `c09_results.txt`).

## D-006. Supuestos económicos: mercado y desgaste, más un escenario con el impuesto del 7 %

- Fecha: 4 de diciembre de 2026.
- Decisión: los euros de un día se calculan como ingresos por ventas menos coste de compras en el mercado diario, menos un coste de desgaste por MWh descargado (siempre mayor que 0; valor en el paso 0.3, C-06). Sin peajes ni impuestos en el cálculo principal, anotado como límite del proyecto. En el backtest de euros (F4) se añade un escenario con el impuesto del 7 % sobre las ventas (IVPEE) para comprobar que la conclusión (qué modelo y estrategia gana) no cambia. Se supone precio aceptante: la batería no mueve el precio de la subasta.
- Alternativas: A, solo mercado y desgaste; B, incluir peajes e impuestos vigentes como parámetros.
- Por qué: la normativa está cambiando (Real Decreto 1063/2026, de 26 de noviembre, exime de peajes y cargos la energía consumida por el almacenamiento pendiente de reglamento; la CNMC revisa los peajes de 2026-2031; el IVPEE del 7 % pasa a 0 % en 2028 y no está claro si se aplica a baterías). Con precios reales y la batería de ejemplo, el 7 % baja los euros netos un 13 % y un desgaste de 10 €/MWh los baja un 14 % y reduce los ciclos de 2,46 a 1,47 al día. El desgaste no puede faltar: sin él los euros salen inflados.
- Evidencia: [analysis/f0/](../analysis/f0/) (`assumptions_example.py` y `assumptions_results.txt`).
