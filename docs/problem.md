# Problema, decisión y métricas en euros

Paso 0.1 del playbook. Versión 1, 4 de diciembre de 2026. Las decisiones citadas (D-xxx) están en [decisions.md](decisions.md).

## 1. El problema en una frase

Cada día, antes de la subasta del mercado diario español, el sistema prevé los precios de cada cuarto de hora del día siguiente con su incertidumbre y, con esa previsión, decide cuándo carga y cuándo descarga una batería. El valor se mide en euros, frente a estrategias sencillas y frente al máximo posible conociendo el futuro.

```
 día D, 10:00 (Madrid)                                día D, ~13:00            día D+1
 +------------------------+    +-------------------+   +-----------------+    +-------------------+
 | datos publicados antes |--->| previsión de los  |-->| plan de la      |--> | se liquida con    |
 | de las 10:00           |    | 96 precios de D+1 |   | batería para D+1|    | los precios reales|
 +------------------------+    | con incertidumbre |   | (96 periodos)   |    | -> euros del día  |
                               +-------------------+   +-----------------+    +-------------------+
```

## 2. Quién decide qué, y cuándo

| Elemento | Definición | Decisión |
|---|---|---|
| Quién decide | El operador de una batería conectada a la red, que compra y vende en el mercado diario (arbitraje) | Documento 01 |
| Qué decide | El plan de carga y descarga de D+1, con una potencia por periodo | |
| Mercado | Mercado diario de OMIE, zona española. Fuera de alcance: intradiarios, servicios de ajuste, contratos | Documento 03 |
| Granularidad | 96 periodos de 15 minutos (92 o 100 en los cambios de hora). La previsión y el plan van por cuartos de hora | D-003 |
| Hora de decisión | 10:00 de Madrid del día D, solo con datos publicados antes de esa hora. Previsión en la sombra a las 11:30 desde que el sistema funcione en vivo | D-004 |
| Cierre de la subasta | 12:00 de Madrid; resultados hacia las 13:00 (se confirma con OMIE en el paso 0.2) | |
| La batería | Parámetros (potencia, capacidad, eficiencia, desgaste, ciclos) por decidir en el paso 0.3 (C-06). Mientras tanto, la batería de ejemplo es de 1 MW, 2 MWh y 88 % de eficiencia de ida y vuelta | C-06 |

## 3. Supuestos

| Supuesto | Qué significa | Decisión |
|---|---|---|
| Precio aceptante | La batería es pequeña y no mueve el precio de la subasta: compra y vende al precio que sale | D-006 |
| Liquidación | Cada periodo se paga al precio real de ese cuarto de hora: euros = suma de precio x (energía vendida menos energía comprada) | D-003 |
| Desgaste | Coste por MWh descargado, siempre mayor que 0, derivado de la ficha técnica (ciclos de vida) y del coste de reponer la capacidad | D-006, valor en 0.3 |
| Peajes e impuestos | Fuera del cálculo principal. Escenario adicional con el 7 % sobre las ventas (IVPEE) en el backtest de euros | D-006 |
| Euros simulados | No se opera en el mercado. Precios reales, batería y euros simulados | Documento 03 |
| Cada día empieza y acaba igual | Mismo estado de carga al inicio y al final del día, para que los días sean comparables (valor en 0.3) | C-06 |

## 4. Métricas

La métrica que manda es la de la decisión: euros (D-005). Las demás se miden y se publican siempre y son requisitos: una novedad no entra si las empeora más allá de un umbral (paso 4.5).

| Nivel | Métrica | Qué responde | Papel |
|---|---|---|---|
| Decisión | Euros por día | ¿Cuánto gana el plan? | **Principal** |
| Decisión | Tasa de captura = euros obtenidos / euros con el futuro conocido | ¿Qué parte del máximo posible se lleva? | **Principal** |
| Decisión | Valor de la previsión = euros con la previsión del modelo menos euros con la previsión ingenua, con la misma estrategia | ¿Cuánto aporta el modelo? | Informe |
| Riesgo | Peor día, número de días con pérdidas, CVaR de los euros diarios | ¿Cuánto puede salir mal? | Informe |
| Previsión puntual | MAE y rMAE (MAE relativo a la previsión ingenua) por cuarto de hora | ¿Cuánto se equivoca? | Requisito |
| Previsión probabilística | Pérdida pinball por cuantil, cobertura y anchura de los intervalos | ¿La incertidumbre es honesta? | Requisito |
| Orden | Acierto de los periodos más baratos y más caros; correlación de rangos dentro del día | ¿Sabe cuándo cargar y cuándo descargar? | Informe |

Cómo se comparan dos modelos o estrategias: sobre los mismos días, diferencia de euros día a día, con intervalo de confianza por bootstrap; para el error de previsión, contraste de Diebold-Mariano. La regla de promoción se escribe como código (paso 4.5).

Todas las métricas son calculables con los datos previstos: los precios reales llegan cada día desde OMIE, y la previsión y el plan los guarda el propio sistema.

## 5. Líneas base

| Para | Línea base | Qué hace |
|---|---|---|
| Previsión | "Ayer" | Precio de cada cuarto de hora de D+1 = el del mismo cuarto de D |
| Previsión | "Semana" | = el del mismo cuarto del mismo día de la semana anterior |
| Previsión | "Media 7" | = media de los últimos 7 días en ese cuarto. Más dura de batir en euros que "ayer" (D-005) |
| Previsión | Clásicas fuertes | Regresión con LASSO (tipo LEAR) y LightGBM (fase F3) |
| Decisión | Futuro conocido | El optimizador con los precios reales: cota superior, el 100 % |
| Decisión | Regla fija | Cargar en los periodos más baratos de un perfil típico y descargar en los más caros, sin previsión |
| Decisión | Ingenua + optimizador | El optimizador con la previsión "media 7" |
| Decisión | Plan por horas | Misma potencia en los cuatro cuartos de cada hora; mide el valor de decidir por cuartos (D-003) |

Referencia de lo que dan las bases ingenuas, medida en F0 con 399 días de precios reales y la batería de ejemplo sin desgaste: "ayer" 205,6 €/día (85 % del máximo), "semana" 207,0 €/día (86 %), "media 7" 219,1 €/día (91 %). Con el futuro conocido, 241,6 €/día.

## 6. Restricciones

| Restricción | Consecuencia |
|---|---|
| Coste cero | Fuentes de datos gratuitas respetando sus condiciones; cómputo en la máquina del hilo y en GitHub Actions; AWS mínimo (fase F7) |
| CPU, sin GPU | Modelos que entrenan en minutos; el optimizador de un día tarda milisegundos |
| Condiciones de uso | Citar a OMIE y REE; Open-Meteo con atribución CC BY 4.0 y uso no comercial; límites de llamadas de cada fuente |
| Sin fuga temporal | Cada dato guarda cuándo se supo; test anti fuga sobre la hora de decisión (D-004) |

## 7. Riesgos

| Riesgo | Efecto | Qué se hace |
|---|---|---|
| Solo unos 14 meses de historia cuartohoraria | Pocos inviernos para entrenar y evaluar | Decidir en C-04 si se usa la historia horaria, midiéndolo en el backtest |
| Acceso a datos desde IPs compartidas (E-001, E-002) | Open-Meteo agotado por otros usuarios; protección anti bots de REE | Auditoría de datos (0.2) y elección de fuentes (C-03) y de dónde corre el flujo (C-15) |
| Ficheros de OMIE republicados (E-003) | Un día puede no estar en la versión esperada | La ingesta busca la versión más alta y la guarda |
| Euros ruidosos | La diferencia diaria entre dos previsiones varía unos 35 €; hacen falta muchos días | Periodos de prueba largos (C-12) y comparación pareada |
| Cambios de régimen | Crisis del gas, tope ibérico, precios negativos, paso a 15 minutos | C-04 y evaluación por segmentos |
| Normativa cambiante | Peajes e impuestos del almacenamiento en revisión | D-006: cálculo principal sin ellos y escenario con el 7 % |
| Ejecuciones programadas de GitHub | Retrasos y desactivación tras 60 días sin actividad en el repo | Margen de dos horas (D-004), vigilancia diaria (F6) y C-15 |
| Batería precio aceptante | En la realidad una batería grande mueve el precio | Se documenta como límite en la ficha del modelo |
