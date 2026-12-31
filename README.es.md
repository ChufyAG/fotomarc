# fotomarc

Convierte una carpeta de fotos en PDF listos para imprimir: pósters, calendarios,
cartas, collages, fotos de equipo y copias normales. Pensado para quien fotografía
un club, un colegio o un festival y tiene doscientos retratos que entregar.

![Póster y calendario hechos con fotos dibujadas](docs/example.png)

Se usa desde una ventana del navegador, en español, catalán o inglés, o escribiendo
comandos.

![La ventana, con las fotos, las plantillas y la vista previa](docs/window.png)

- **La plantilla la dibujas donde quieras.** Pinta de verde puro (`#00ff00`) el
  hueco de la foto, con la forma que sea.
- **La cara siempre queda dentro.** Cada foto se recorta alrededor de la cara
  principal, con la proporción que pide la plantilla.
- **Sabes qué revisar.** Las fotos sin cara encontrada o con poca resolución salen
  en pantalla y en `report.csv`. Una foto mala no para las demás.
- **Los días del calendario se calculan**, no se dibujan: en catalán, español o inglés.
- **Las plantillas de Photoshop sirven**, y no hace falta tener Photoshop.
- **Todo pasa en tu ordenador.** Las fotos no se envían a ningún sitio.

## Instalar y abrir

Con Python 3.10 o más nuevo:

    pip install "fotomarc[all] @ git+https://github.com/ChufyAG/fotomarc"
    fotomarc app

Arrastra las fotos, elige las plantillas, mira la vista previa y crea los PDF. La
ventana también hace collages, revisa las fotos, trabaja en directo según llegan,
imprime y tiene un editor para los textos de las plantillas. Todo se guarda en la
carpeta `fotomarc` de tu carpeta personal; con `--folder` puedes usar otra.

## Con comandos

    fotomarc make fotos/ -t poster -t calendar --team "Leones" --category "Alevín" --year 2027 --language es

Sale un PDF por plantilla, con una página por foto. Si no lo pides, no imprime nada.

| Opción | Qué hace |
| --- | --- |
| `--look auto` | Corrige luz y color; también `sport`, `soft`, `bw` y `warm` |
| `--every-face` | Una página por cada persona de la foto |
| `--sheet a3` | Varias copias en cada hoja, con marcas de corte |
| `--names lista.csv` | Nombres y dorsales de una hoja de cálculo, con la columna `foto` |
| `--split` | Un PDF por foto |
| `--images jpg` | Guarda además cada página como imagen |
| `--print "Impresora"` | Además lo imprime |

Otros comandos: `fotomarc collage`, `fotomarc review` (busca fotos borrosas, oscuras
o pequeñas), `fotomarc import archivo.psd` y `fotomarc watch ENTRADA`, que va
haciendo los PDF según llegan las fotos, en subcarpetas llamadas `Leones - Alevín` o
después de un `instrucciones.json`: `{"equipo": "Leones", "categoria": "Alevín"}`.

En un PSD, llama `foto` a la capa que marca el hueco. Las capas de texto llamadas
`nombre`, `equipo`, `categoria`, `año`, `dorsal`, `posicion` o `extra` se rellenan
solas; conservan sitio, tamaño y color, pero no la letra.

El resto de opciones de las plantillas está en el
[README en inglés](README.md#your-own-template).

Pide permiso antes de publicar fotos de menores, y no las adjuntes en los avisos de fallos.
