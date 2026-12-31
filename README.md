# fotomarc

Turn a folder of photos into print-ready PDFs: posters, calendars, cards, team
photos and plain prints. Made for whoever photographs a sports club, a school or
a dance show and has two hundred portraits to deliver.

![Poster and calendar made from drawn sample photos](docs/example.png)

*[En español](README.es.md)*

- **You draw the template in any image editor.** Paint the photo area in pure
  green (`#00ff00`), with any shape; the photo goes there.
- **The face stays in the frame.** Each photo is cropped around the main face,
  at the shape the template needs.
- **You know what to look at.** Photos with no face found, or too small to print
  well, are listed on screen and in `report.csv`. One bad photo does not stop
  the rest.
- **Calendar dates are computed**, not drawn, in English, Spanish or Catalan.
- **It works on your computer.** Photos are not sent anywhere.

## Install

Python 3.10 or newer:

    pip install git+https://github.com/ChufyAG/fotomarc

Try it with drawn sample photos:

    fotomarc demo

## Use

    fotomarc make photos/ -t poster -t calendar --team "Lions" --category "Under 12" --year 2027

That gives one PDF per template, with a page per photo. Add `--split` for one PDF
per photo, and `--print "Printer name"` to print them too. Nothing is printed
unless you ask.

| Command | What it does |
| --- | --- |
| `fotomarc make FOLDER -t TEMPLATE` | Turns a folder of photos into PDFs |
| `fotomarc watch INBOX -t TEMPLATE` | Does it as the photos arrive |
| `fotomarc check TEMPLATE` | Says the page size and how many pixels a photo needs |
| `fotomarc templates` | Lists the built-in templates |

With `watch`, put the photos in a subfolder called `Lions - Under 12`. If the
camera or a script can only copy to one folder, drop a `batch.json` first:
`{"team": "Lions", "category": "Under 12"}`. Originals are moved to the output
folder, and what fails goes to `failed/` with the reason.

## Your own template

A PNG with a green area is enough: `fotomarc make photos/ -t my-poster.png`. The
page is A3. For anything else, put a `my-poster.json` beside it:

```json
{
  "image": "my-poster.png",
  "page_mm": [300, 450],
  "texts": [
    {"text": "{team}", "y": 0.92, "size": 64, "color": "#ffffff", "outline": "#000000"}
  ]
}
```

| Key | Meaning |
| --- | --- |
| `page_mm` | Page width and height in millimetres |
| `image`, `image_fit` | The background; `contain` (default), `cover` or `stretch` |
| `slot` | Photo area as `[x, y, width, height]`, in fractions of the page, when there is no green |
| `fit` | `face` (default), `cover`, or `contain` to show the whole photo |
| `face_above`, `face_below` | Space around the face, in face heights (0.5 and 2) |
| `cutout` | `true` removes the background of the photo |
| `background` | Page colour, also behind a cut-out person |
| `texts` | `text`, `x`, `y`, `size`, `color`, `align`, `max_width`, `outline`, `font` (a .ttf file) |
| `calendar` | `box`, `language` (`en`, `es`, `ca`), `columns`, `holidays` (`["12-25", "2027-03-26"]`) |

Texts can use `{team}`, `{category}`, `{year}` and `{name}` (the file name of the
photo). A text that does not fit is made smaller.

## Good to know

- Removing the background needs an extra: `pip install "fotomarc[cutout] @ git+https://github.com/ChufyAG/fotomarc"`.
  It uses [rembg](https://github.com/danielgatis/rembg) with the ISNet model
  (Apache 2.0 licence), which it downloads the first time.
- Faces are found with [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet)
  (MIT licence, included). With several people in a photo, the largest face wins.
- Printing uses CUPS on Linux and macOS, and
  [SumatraPDF](https://www.sumatrapdfreader.org) on Windows. It has not been tried
  on a real printer yet: reports are welcome.
- Get permission before publishing photos of children, and do not attach them to issues.

## Develop

    pip install -e ".[dev]"
    pytest
    ruff check .

The people in the tests and the pictures are drawn by `fotomarc/demo.py`.

MIT licence.
