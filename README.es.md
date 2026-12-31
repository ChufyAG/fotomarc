# fotomarc

Convierte una carpeta de fotos en PDF listos para imprimir: pósters, calendarios,
cartas, fotos de equipo y copias normales. Pensado para quien fotografía un club,
un colegio o un festival y tiene doscientos retratos que entregar.

![Póster y calendario hechos con fotos dibujadas](docs/example.png)

- **La plantilla la dibujas donde quieras.** Pinta de verde puro (`#00ff00`) el
  hueco de la foto, con la forma que sea.
- **La cara siempre queda dentro.** Cada foto se recorta alrededor de la cara
  principal, con la proporción que pide la plantilla.
- **Sabes qué revisar.** Las fotos sin cara encontrada o con poca resolución salen
  en pantalla y en `report.csv`. Una foto mala no para las demás.
- **Los días del calendario se calculan**, no se dibujan: en catalán, español o inglés.
- **Todo pasa en tu ordenador.** Las fotos no se envían a ningún sitio.

## Instalar y usar

    pip install git+https://github.com/ChufyAG/fotomarc
    fotomarc demo
    fotomarc make fotos/ -t poster -t calendar --team "Leones" --category "Alevín" --year 2027

Sale un PDF por plantilla, con una página por foto. Con `--split`, uno por foto; con
`--print "Nombre de la impresora"`, además se imprime. Si no lo pides, no imprime nada.

`fotomarc watch ENTRADA -t poster` va haciendo los PDF según llegan las fotos, en
subcarpetas llamadas `Leones - Alevín` o después de un `instrucciones.json`:
`{"equipo": "Leones", "categoria": "Alevín"}`.

Las opciones de las plantillas están en el [README en inglés](README.md#your-own-template).

Pide permiso antes de publicar fotos de menores, y no las adjuntes en los avisos de fallos.
