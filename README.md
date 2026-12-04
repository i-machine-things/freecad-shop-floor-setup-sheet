# Shop Floor Setup Sheet

A printable setup sheet for the machine operator, made from a FreeCAD 26.3 CAM job: the work
offsets and rotary positions, the stock, the tools, each operation, the cycle time, your own job
fields and notes, and boxes to sign. What it shows, in what order, under what names, and the
layout itself are all yours to set.

![A shop floor setup sheet](docs/images/sheet.png)

FreeCAD's own *Setup Sheet* is something else: the defaults a job gives its new operations. And
its *Sanity Check* report is a checker first. This is the sheet that goes to the machine with
the program.

## Using it

1. Select a CAM job (or one of its operations) and click **Shop Floor Setup Sheet**, after
   **Sanity Check** in the CAM toolbar, the CAM menu and the job's context menu.
2. Fill in the job's own fields: part number, revision, material, notes… They are saved with the
   job, so next time they are filled in already. Choose where the sheet goes.
3. **Make sheet**. It opens in your web browser, ready to print. It is one file, pictures
   included, so it can be mailed or put on the shop's drive as it is.

![The Make dialog](docs/images/make-dialog.png)

## What is on it

The sheet is made from the job's program as the job's own post-processor writes it, read just
before the post writes it out. So it says what the program does, whatever the post and whatever
add-ons change the posting:

- **Job**: the program number as the post writes it (O0100; Haas O00100). It is FreeCAD's own:
  set for the machine in the Machine Editor, or for the job in the Post dialog's Options tab.
  Then the job, the document's file with its folder, the G-code file the post writes to (named
  as FreeCAD's Post command names it, from the job's output file setting, before the job is
  even posted; one per section when the job splits its output), machine, units, date, and your
  own fields.
- **Setup**: the WCS (with [CAM WCS](https://github.com/i-machine-things/freecad-cam-wcs), the
  job's WCS; else the document's origin), the work offsets, the stock's size and corners from
  program zero, and a picture of the part on its stock, as it sits on the machine: FreeCAD's
  isometric view of the work plane the program starts on, that plane's Z up. In the picture,
  each work offset's axes (X red, Y green, Z blue) at its X0 Y0 Z0, labelled with its number at
  the tip of its Z. Where
  each zero is and which way its axes point are worked out from the program: the moves of the
  operations cut under that work offset, matched to the same moves on the part.
- **Work offsets**: each work offset and rotary position the program cuts at, its work plane,
  and the operations cut there. This is what the operator sets up.
- **Totals**: operations, tools, Z range, fastest feed, top spindle speed, cutting and rapid
  distance, estimated cycle time.
- **Tools**: each tool with its H and D offsets, its tool library picture, type, sizes, flutes,
  material, spindle speed, feeds and the operations it cuts.
- **Operations**: in program order, with tool, work offset, rotary position, coolant, spindle,
  feed, Z range and time.
- **Notes**: your paragraph fields (Notes, Workholding…).
- **Checks**: what the sheet found wrong: a feed of 0, rapids with no rate to time them by, a tool
  number given twice, a dwell it could not time, a job it could not post.
- **Sign-off**: boxes with a name and a date line (Programmed by, Set up by, First part
  checked by).

Lengths and feeds are in the program's units (inch for G20, millimetre for G21) unless you choose
otherwise.

## Settings

**Edit > Preferences > CAM > Shop Floor Setup Sheet** (or **Settings…** in the Make dialog, which
opens it there). The page is added the first time the CAM workbench is opened, after CAM's own
pages.

![The settings](docs/images/settings.png)

- **Sheet**: the title, your shop's name, logo and footer; units and decimal places; whether
  empty fields and columns are left out; whether to list only the tools the program uses; a tool
  change time to add to the cycle time; and the pictures:
  - **Setup picture** and **Tool pictures**: shown or not, and their width and height on the
    sheet. The setup picture is made at twice that size, so it prints sharp.
  - **Show each work offset's axes, labelled with its number** (on unless you untick it): the
    work offsets in the setup picture, in place of the work planes' own axes.
  - **Lock aspect ratio**: while it is ticked, changing the width changes the height with it,
    and the other way round. A tool picture then keeps its own proportions inside its box;
    unticked, it is stretched to the box.
- **Sections**: tick the sections to show, put them in order with Up and Down, double-click
  to rename. For each section, the same for its fields. In Tools and Operations, **Add
  property…** puts any property of the operation (StepDown, StepOver, Comment…) or of the tool
  bit (CornerRadius, Chipload…) on the sheet, by the name the property editor shows.
- **Job fields**: your own fields. A *Line* is listed in the Job section, a *Paragraph* gets a
  place of its own in Notes. Each has a default.
- **Sign-off**: the boxes.
- **Output**: next to the job's last posted G-code, next to the document, or in a folder of its
  own; the file name, from `{program}`, `{job}`, `{document}` and `{date}`; whether to open it.
- **Template**: the built-in layout, or your own (below).

**Export…** and **Import…** take the settings to another computer; **Restore defaults** starts
again. A file with a setting the page could not hold (a size or time out of its range, a field
without a label) is refused with a warning, and the settings stay as they were.

## Your own layout

**Template > Save a copy of the built-in template…** writes the built-in layout to a file of your
own and picks it. Edit it in any text editor: it is a web page with names in double braces.

| Form | Gives |
|---|---|
| `{{name}}` | the value (made safe for a web page) |
| `{{{name}}}` | the value as it is: for pictures, which are `data:` URIs |
| `{{#list}}…{{/list}}` | the block once per item of a list, with the item's names |
| `{{#name}}…{{/name}}` | the block if name is set (not empty) |
| `{{^name}}…{{/name}}` | the block if name is not set, or an empty list |
| `{{a.b}}` | b inside a |
| `{{! … }}` | a comment |

The names:

| Name | What it is |
|---|---|
| `title`, `program`, `generated`, `generator`, `units` | the sheet's title, the program number, the date it was made, the add-on and its version, `inch` or `mm` |
| `shop.name`, `shop.logo`, `shop.footer` | from the settings (the logo as a picture) |
| `pictures.setup_width`, `pictures.setup_height`, `pictures.tool_width`, `pictures.tool_height`, `pictures.tool_lock`, `pictures.setup_style`, `pictures.tool_style` | the pictures' sizes from the settings, in px, and as a `style` for an `img` |
| `job.program`, `job.job`, `job.description`, `job.document`, `job.machine`, `job.post`, `job.gcode_file`, `job.units`, `job.date` | the job |
| `job.jf:<key>` | a job field of your own: `job.jf:part_number`, `job.jf:revision`… (the key is the label in lower case, with `_` for spaces) |
| `setup.wcs`, `setup.work_offsets`, `setup.stock_size`, `setup.stock_min`, `setup.stock_max`, `setup.part_size`, `setup.picture` | the setup |
| `totals.operations`, `totals.tools`, `totals.tool_changes`, `totals.z_max`, `totals.z_min`, `totals.feed_max`, `totals.spindle_max`, `totals.cutting_distance`, `totals.rapid_distance`, `totals.cycle_time` | the totals |
| `work_offsets` (list): `offset`, `rotary`, `plane`, `origin`, `operations` | each work offset and rotary position |
| `tools` (list): `number`, `offsets`, `description`, `type`, `diameter`, `corner_radius`, `angle`, `flutes`, `flute_length`, `length`, `shank`, `material`, `spindle`, `feed`, `plunge`, `coolant`, `operations`, `z_min`, `cutting_distance`, `cycle_time`, `controller`, `picture`, `picture_style`, and `prop:<Name>` for an added property | each tool |
| `operations` (list): `number`, `name`, `type`, `comment`, `tool`, `tool_number`, `work_offset`, `rotary`, `plane`, `coolant`, `spindle`, `feed`, `z_min`, `z_max`, `cutting_distance`, `rapid_distance`, `cycle_time`, `section`, and `prop:<Name>` | each operation |
| `notes` (list): `label`, `text`; `checks` (list): `text`; `signoff` (list): `label` | |
| `sections` (list) | the sections as the settings show them, in their order: `key`, `title`, `is_<key>` (`is_job`, `is_tools`…), and for a list of fields `fields` (`label`, `value`), `picture` and `picture_style`; for a table `is_table`, `columns` (`label`, `key`) and `rows` (`cells`: `value`, `image`, `image_style`, `key`); `notes`, `items` (the checks) or `boxes` (the sign-off) |

The built-in template draws `sections`, so the Sections tab decides what it shows; a template of
your own can do the same, or use any value by its name. A template whose blocks do not pair up is
refused when you click OK, with the line it goes wrong on.

The picture sizes reach a template through `{{picture_style}}` on the setup picture's `img` and
`{{image_style}}` on a table cell's `img`. A template without them sizes its pictures itself, and
the sizes in the preferences do nothing: a copy of an older built-in template, say. The Template tab
then says so under it, and so does FreeCAD's report view when a sheet is made: save a new copy of
the built-in template, or add them to yours.

## Limits

- Cycle times are estimates: the feeds as programmed, rapids at the tool controller's rapid rates
  or, if those are 0, the machine definition's axis speeds; no acceleration; each peck of a G83
  cycle out to R and back (not the control's own small back-off); and the time you set for each
  tool change the program makes (T1, T2, T1 is three; one the machine leaves out is not
  counted). A dwell (G4) in a block the post writes as it stands is not timed, as its P may be
  seconds or milliseconds. A time the sheet could not work out in full is marked `*`, with the
  reason under Checks.
- A job with no machine is read from the toolpaths of the older posting (no index positions).
  A job that cannot be posted (its post missing, or stopped by its own dialog) is read from its
  toolpaths in the document, its tool changes counted from the operations' order; the sheet
  says so.
- The setup picture is made in FreeCAD's 3D view: the view is turned and put back as it was. It
  is FreeCAD's isometric view of the work plane the program starts on (the first operation's),
  that plane's Z up, so a part flipped or clamped at an angle is seen as it sits on the machine;
  an operation on no work plane is seen in the document's own axes.

## Development

Each script runs the add-on from this checkout in a throwaway FreeCAD profile, so your own
settings and add-ons are left alone.

- `tests/run_tests.sh [FreeCADCmd]` runs the headless tests: the template language, the moves'
  distances and times (lines, arcs, helices, canned cycles), the settings, and sheets of a test
  job posted by FreeCAD's Fanuc post for a mill with a B axis.
- `tests/run_gui_test.sh [FreeCAD]` tests the buttons, the Make dialog, the setup picture and
  the settings dialog. FreeCAD's window opens on your screen; the test answers its own dialogs.

## License

LGPL-2.1-or-later.
