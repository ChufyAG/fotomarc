# fotomarc

Turn a folder of photos into print-ready PDFs: posters, calendars, cards,
collages, team photos and plain prints. Made for whoever photographs a sports club, a school or
a dance show and has two hundred portraits to deliver.

![Poster and calendar made from drawn sample photos](docs/example.png)

*[En español](README.es.md)*

Use it from a window in your browser, in English, Spanish or Catalan, or from the
command line.

![The window, with the photos, the templates and a preview](docs/window.png)

- **You draw the template in any image editor.** Paint the photo area in pure
  green (`#00ff00`), with any shape; the photo goes there.
- **The face stays in the frame.** Each photo is cropped around the main face,
  at the shape the template needs.
- **You know what to look at.** Photos with no face found, or too small to print
  well, are listed on screen and in `report.csv`. One bad photo does not stop
  the rest.
- **Calendar dates are computed**, not drawn, in English, Spanish or Catalan.
- **Photoshop files work as templates**, and Photoshop is not needed.
- **It works on your computer.** Photos are not sent anywhere.

## Install

Python 3.10 or newer:

    pip install git+https://github.com/ChufyAG/fotomarc

With everything (cut-outs, Photoshop files and iPhone photos):

    pip install "fotomarc[all] @ git+https://github.com/ChufyAG/fotomarc"

Open the window, or try it with drawn sample photos:

    fotomarc app
    fotomarc demo

## The window

`fotomarc app` opens it. Drop the photos, choose the templates, look at the
preview and make the PDFs. It also makes collages, checks the photos, handles
photos as they arrive, prints, and has an editor for the texts of a template.
Everything is kept in the folder `fotomarc` of your home (`--folder` changes it).

Only your computer can open that page, and only with the address it prints.

## The command line

    fotomarc make photos/ -t poster -t calendar --team "Lions" --category "Under 12" --year 2027

That gives one PDF per template, with a page per photo. Add `--split` for one PDF
per photo, and `--print "Printer name"` to print them too. Nothing is printed
unless you ask.

| Command | What it does |
| --- | --- |
| `fotomarc make FOLDER -t TEMPLATE` | Turns a folder of photos into PDFs |
| `fotomarc watch INBOX -t TEMPLATE` | Does it as the photos arrive |
| `fotomarc collage FOLDER` | Puts all the photos on one page, with `--title` and `--names` |
| `fotomarc review FOLDER` | Lists the photos that are blurred, dark, small or without a face |
| `fotomarc import FILE.psd` | Turns a Photoshop file into a template |
| `fotomarc app` | Opens the window |
| `fotomarc check TEMPLATE` | Says the page size and how many pixels a photo needs |
| `fotomarc templates` | Lists the built-in templates |

These work with `make` and `watch`:

| Option | What it does |
| --- | --- |
| `--look auto` | Corrects light and colour; also `sport`, `soft`, `bw` and `warm` |
| `--every-face` | One page for each person in a photo |
| `--sheet a3` | Several prints on each sheet, with cut marks; also `a4`, `sra3` and `a3+` |
| `--names list.csv` | Names, numbers and positions from a spreadsheet (below) |
| `--language es` | Language of the calendar |

`--images jpg` also saves each page as an image (only with `make`).

The spreadsheet needs a `photo` column with the file names, and any of `name`,
`number`, `position`, `team`, `category` and `extra`:

    photo,name,number
    IMG_0412.jpg,Ona,7

With `watch`, `--team-template team` uses another template for the photos whose
name starts with `team`, `equipo` or `group`. Put the photos in a subfolder called `Lions - Under 12`. If the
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
| `mask` | An image, white where the photo is seen, when there is no green |
| `overlay` | A transparent PNG drawn over the photo: a frame, a logo |
| `fit` | `face` (default), `cover`, or `contain` to show the whole photo |
| `face_above`, `face_below` | Space around the face, in face heights (0.5 and 2) |
| `cutout` | `true` removes the background of the photo |
| `background` | Page colour, also behind a cut-out person |
| `texts` | `text`, `x`, `y`, `size`, `color`, `align`, `max_width`, `outline`, `font` (a .ttf file) |
| `calendar` | `box`, `language` (`en`, `es`, `ca`), `columns`, `holidays` (`["12-25", "2027-03-26"]`) |

Texts can use `{team}`, `{category}`, `{year}`, `{name}` (the file name of the
photo, or the one in the spreadsheet), `{number}`, `{position}` and `{extra}`. A text that does not fit is made smaller.

### From Photoshop

Call `photo` the layer that marks the place of the photo. What is above it is
drawn over the photo. Text layers called `name`, `team`, `category`, `year`,
`number`, `position` or `extra` are filled in for each photo; they keep the place,
size and colour, but not the font: set `font` to a .ttf file. The result is a
normal template that you can correct.

## Good to know

- Removing the background needs an extra: `pip install "fotomarc[cutout] @ git+https://github.com/ChufyAG/fotomarc"`.
  It uses [rembg](https://github.com/danielgatis/rembg) with the ISNet model
  (Apache 2.0 licence), which it downloads the first time.
- Faces are found with [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet)
  (MIT licence, included). With several people in a photo, the largest face wins, unless you
  ask for `--every-face`.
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
