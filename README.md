# electricity-price-battery-mlops

Prever el precio del mercado eléctrico español y decidir con una batería, midiendo el resultado en euros.

Cada día, antes de la subasta del mercado diario, el sistema prevé los 96 precios de 15 minutos del día siguiente con su incertidumbre y, con esa previsión, decide cuándo carga y cuándo descarga una batería. El valor no se mide por el error de la previsión, sino por los euros que gana la batería frente a estrategias sencillas y frente al máximo posible conociendo el futuro.

```
 datos públicos  --->  previsión de los 96 precios  --->  plan de la batería  --->  euros con los
 (antes de las         de mañana, con incertidumbre       para mañana              precios reales
  10:00)
```

## Estado

En construcción. Fase F0 (encuadre): problema, decisiones y métricas definidos.

| Documento | Contenido |
|---|---|
| [docs/problem.md](docs/problem.md) | El problema, los supuestos, las métricas y las líneas base |
| [docs/decisions.md](docs/decisions.md) | Cada decisión de diseño con su porqué |
| [docs/errors.md](docs/errors.md) | Cada error encontrado y cómo se resolvió |
| [docs/tests.md](docs/tests.md) | Catálogo de tests |
| [analysis/f0/](analysis/f0/) | Exploración con precios reales que respalda las primeras decisiones |

## Autoría

El diseño y las decisiones son de Juan Garrido García. La implementación se hace con agentes de IA.

## Datos

Precios del mercado diario: OMIE (Operador del Mercado Ibérico de Energía), ficheros públicos. Los datos no se incluyen en el repositorio.

## Licencia

Código bajo licencia MIT. Los datos de cada fuente tienen sus propias condiciones de uso.
